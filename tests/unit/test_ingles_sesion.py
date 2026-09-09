"""Un turno completo: corregir, registrar y responder.

Dos llamadas al modelo, no una: corregir quiere temperatura 0 y formato
rigido, conversar quiere temperatura alta y naturalidad. Aqui se comprueba
que ninguna de las dos puede tumbar a la otra.
"""
import json

import pytest

from src.services.ingles.modelos import Semilla
from src.services.ingles.progreso import ProgresoDB
from src.services.ingles.sesion import procesar_turno, recortar_historial

SEMILLA = Semilla(modo="escenario", instruccion="Eres un agente de aduanas.")


def respuesta_corrector(errores=None, nivel="B1"):
    return json.dumps({
        "texto_corregido": "I went to the store yesterday.",
        "errores": errores if errores is not None else [{
            "regla": "verbo_pasado_irregular", "tipo": "gramatica",
            "original": "I go", "correccion": "I went",
            "explicacion": "Pasado irregular.", "confianza": 0.9,
        }],
        "nivel_estimado": nivel,
        "fortalezas": ["a", "b"],
        "mejora": "c",
    })


@pytest.fixture
def db(tmp_path):
    return ProgresoDB(tmp_path / "p.db")


def turno(db, **kwargs):
    kwargs.setdefault("texto", "I go to the store yesterday.")
    kwargs.setdefault("semilla", SEMILLA)
    kwargs.setdefault("llamar_corrector", lambda _p: respuesta_corrector())
    kwargs.setdefault("llamar_conversacion", lambda _p: "Nice! What did you buy?")
    return procesar_turno(progreso=db, **kwargs)


# ─── El camino normal ─────────────────────────────────────────────────────────


def test_un_turno_devuelve_respuesta_y_correccion(db):
    resultado = turno(db)

    assert resultado.respuesta == "Nice! What did you buy?"
    assert resultado.correccion.errores[0].regla == "verbo_pasado_irregular"
    assert resultado.aviso == ""


def test_los_errores_del_turno_quedan_registrados(db):
    turno(db)

    assert db.perfil().peores == (("verbo_pasado_irregular", 1),)


def test_el_tutor_ve_el_error_que_el_alumno_acaba_de_cometer(db):
    """Corregir va antes que responder a proposito: asi el tutor puede
    reaccionar al fallo del turno en curso y no al del turno anterior."""
    prompts = []

    turno(db, llamar_conversacion=lambda p: prompts.append(p) or "ok")

    assert "verbo_pasado_irregular" in prompts[0]


def test_el_turno_cuenta_en_la_sesion(db):
    sesion = db.abrir_sesion("escenario")

    turno(db, sesion_id=sesion)
    turno(db, sesion_id=sesion)

    assert db.turnos_de(sesion) == 2


def test_el_origen_llega_hasta_la_base(db):
    """Previsto para la Fase 5: los errores al hablar no son los mismos que
    al escribir y hay que poder separarlos."""
    turno(db, origen="voz")

    with db._conectar() as conn:
        assert conn.execute("SELECT origen FROM errores").fetchone()[0] == "voz"


# ─── Que un fallo no arrastre al otro ─────────────────────────────────────────


def test_si_el_corrector_falla_la_conversacion_continua(db):
    """Un turno sin correccion es una molestia; perder la sesion, no."""
    resultado = turno(db, llamar_corrector=lambda _p: "no pienso darte JSON")

    assert resultado.respuesta == "Nice! What did you buy?"
    assert resultado.correccion is None
    assert resultado.aviso


def test_si_el_corrector_revienta_la_conversacion_continua(db):
    def revienta(_p):
        raise ConnectionError("sin red")

    resultado = turno(db, llamar_corrector=revienta)

    assert resultado.respuesta
    assert "sin red" in resultado.aviso


def test_si_el_tutor_revienta_la_correccion_no_se_pierde(db):
    """Ya se ha pagado la llamada al corrector y el alumno ya ha aprendido
    algo: tirarlo porque falle la charla seria absurdo."""
    def revienta(_p):
        raise ConnectionError("sin red")

    resultado = turno(db, llamar_conversacion=revienta)

    assert resultado.correccion is not None
    assert resultado.respuesta == ""
    assert "sin red" in resultado.aviso
    assert db.perfil().total_errores == 1     # se registro igual


def test_los_dos_avisos_se_acumulan(db):
    def revienta(_p):
        raise ConnectionError("caido")

    resultado = turno(db, llamar_corrector=revienta, llamar_conversacion=revienta)

    assert resultado.aviso.count("caido") == 2


# ─── El historial que se reinyecta ────────────────────────────────────────────


def test_el_historial_se_recorta_a_los_ultimos_turnos():
    """Discute lo aplana sin limite y acaba reventando la ventana de
    contexto. Un turno son dos mensajes: el del alumno y el del tutor."""
    historial = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"}
                 for i in range(40)]

    recortado = recortar_historial(historial, max_turnos=3)

    assert len(recortado) == 6
    assert recortado[0]["content"] == "m34"
    assert recortado[-1]["content"] == "m39"


def test_un_historial_corto_no_se_toca():
    historial = [{"role": "user", "content": "hola"}]

    assert recortar_historial(historial, max_turnos=12) == historial


def test_el_historial_recortado_llega_al_prompt_de_conversacion(db):
    prompts = []
    historial = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"m{i}"}
                 for i in range(40)]

    turno(db, historial=historial, max_turnos=2,
          llamar_conversacion=lambda p: prompts.append(p) or "ok")

    assert "m39" in prompts[0]
    assert "m0" not in prompts[0]
