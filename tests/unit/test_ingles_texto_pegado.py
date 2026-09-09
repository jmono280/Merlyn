"""Modo texto pegado: corregir sin conversar.

No es una semilla como las otras. Los otros tres modos abren una charla;
este solo corrige. Traes un correo o un README escrito por ti y recibes la
correccion, sin que el tutor se ponga a hablar contigo del asunto.

Como efecto secundario cuesta la mitad: una llamada en vez de dos. En textos
largos eso importa.
"""
import json

import pytest

from src.services.ingles.modelos import Semilla
from src.services.ingles.progreso import ProgresoDB
from src.services.ingles.sesion import procesar_turno
from src.services.ingles.texto_pegado import (
    MAX_CARACTERES_POR_DEFECTO,
    validar_texto,
)

SEMILLA = Semilla(modo="texto_pegado", instruccion="")


def respuesta_corrector():
    return json.dumps({
        "texto_corregido": "I went to the store yesterday.",
        "errores": [{
            "regla": "verbo_pasado_simple", "tipo": "gramatica",
            "original": "I go", "correccion": "I went",
            "explicacion": "Pasado.", "confianza": 0.9,
        }],
        "nivel_estimado": "B1", "fortalezas": ["a", "b"], "mejora": "c",
    })


@pytest.fixture
def db(tmp_path):
    return ProgresoDB(tmp_path / "p.db")


# ─── No conversa ──────────────────────────────────────────────────────────────


def test_con_tutor_false_no_llama_a_la_conversacion(db):
    """La comprobacion que de verdad importa: que no se pague la segunda
    llamada ni se genere charla que nadie ha pedido."""
    llamadas = []

    resultado = procesar_turno(
        texto="I go to the store yesterday.",
        semilla=SEMILLA,
        progreso=db,
        con_tutor=False,
        llamar_corrector=lambda _p: respuesta_corrector(),
        llamar_conversacion=lambda p: llamadas.append(p) or "no deberia salir",
    )

    assert llamadas == []
    assert resultado.respuesta == ""
    assert resultado.correccion.errores[0].regla == "verbo_pasado_simple"


def test_los_errores_del_texto_pegado_cuentan_igual(db):
    """Es practica de verdad: lo que falles aqui tiene que salir en el panel."""
    procesar_turno(
        texto="x", semilla=SEMILLA, progreso=db, con_tutor=False,
        llamar_corrector=lambda _p: respuesta_corrector(),
    )

    assert db.perfil().peores == (("verbo_pasado_simple", 1),)


def test_por_defecto_si_conversa(db):
    """con_tutor=True es el comportamiento normal: no se cambia a los otros
    tres modos por añadir este."""
    resultado = procesar_turno(
        texto="x", semilla=SEMILLA, progreso=db,
        llamar_corrector=lambda _p: respuesta_corrector(),
        llamar_conversacion=lambda _p: "Nice!",
    )

    assert resultado.respuesta == "Nice!"


def test_sin_conversacion_un_fallo_del_corrector_sigue_avisando(db):
    resultado = procesar_turno(
        texto="x", semilla=SEMILLA, progreso=db, con_tutor=False,
        llamar_corrector=lambda _p: "prosa, no JSON",
    )

    assert resultado.correccion is None
    assert resultado.aviso


# ─── Validacion antes de gastar una llamada ───────────────────────────────────


def test_un_texto_vacio_se_rechaza_sin_llamar_a_nadie():
    """Cobrar por corregir la nada seria absurdo."""
    for vacio in ("", "   ", "\n\t\n", None):
        assert validar_texto(vacio)


def test_un_texto_normal_pasa():
    assert validar_texto("This is a perfectly reasonable paragraph.") == ""


def test_un_texto_demasiado_largo_dice_cuanto_sobra():
    """Truncar en silencio corregiria medio texto y el alumno creeria que la
    otra mitad estaba bien."""
    texto = "x" * (MAX_CARACTERES_POR_DEFECTO + 250)

    aviso = validar_texto(texto)

    assert aviso
    assert "250" in aviso


def test_el_limite_es_ajustable():
    assert validar_texto("x" * 50, max_caracteres=40)
    assert validar_texto("x" * 30, max_caracteres=40) == ""


def test_justo_en_el_limite_pasa():
    assert validar_texto("x" * 100, max_caracteres=100) == ""
