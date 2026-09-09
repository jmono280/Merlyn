"""La memoria del aprendizaje.

Es la pieza que distingue a un tutor de un chatbot simpatico: sin esto no
hay nada que contar y por tanto nada que evolucionar. Todas las pruebas van
contra una base en tmp_path; ninguna toca ~/.merlyn.
"""
import time
from datetime import date, timedelta

import pytest

from src.services.ingles.modelos import Correccion, Error
from src.services.ingles.progreso import ProgresoDB, mediana_de_niveles

DIA = 86400.0


def error(regla, confianza=0.95, tipo="gramatica"):
    return Error(
        regla=regla,
        tipo=tipo,
        original="I go",
        correccion="I went",
        explicacion="Pasado irregular.",
        confianza=confianza,
    )


def correccion(*errores, nivel="B1"):
    return Correccion(
        texto_corregido="I went.",
        errores=tuple(errores),
        nivel_estimado=nivel,
        fortalezas=("a", "b"),
        mejora="c",
    )


@pytest.fixture
def db(tmp_path):
    return ProgresoDB(tmp_path / "progreso.db")


# ─── Esquema ──────────────────────────────────────────────────────────────────


def test_crear_la_base_dos_veces_no_rompe(tmp_path):
    """Se abre en cada arranque de la app: tiene que ser idempotente."""
    ruta = tmp_path / "progreso.db"
    ProgresoDB(ruta)
    segunda = ProgresoDB(ruta)

    assert ruta.exists()
    assert segunda.perfil().total_errores == 0


def test_la_base_se_crea_aunque_no_exista_la_carpeta(tmp_path):
    """~/.merlyn/ingles/ no existe la primera vez."""
    ruta = tmp_path / "sin" / "crear" / "progreso.db"

    ProgresoDB(ruta)

    assert ruta.exists()


# ─── Agregacion: N errores de la misma regla, una fila ────────────────────────


def test_el_mismo_fallo_repetido_es_una_fila_con_su_contador(db):
    """Lo que hace posible el panel: agrupar por regla, no listar errores."""
    for _ in range(3):
        db.registrar(correccion(error("verbo_pasado_irregular")))

    perfil = db.perfil()

    assert perfil.peores == (("verbo_pasado_irregular", 3),)
    assert perfil.total_errores == 3


def test_las_peores_reglas_vienen_de_mas_fallos_a_menos(db):
    """prompt_de_conversacion toma peores[:3] sin volver a ordenar: si el orden se
    perdiera, el tutor dirigiria la practica al fallo equivocado."""
    for _ in range(5):
        db.registrar(correccion(error("preposicion_tiempo", tipo="preposicion")))
    for _ in range(2):
        db.registrar(correccion(error("verbo_pasado_irregular")))
    db.registrar(correccion(error("orden_adjetivos", tipo="orden")))

    reglas = [regla for regla, _ in db.perfil().peores]

    assert reglas == ["preposicion_tiempo", "verbo_pasado_irregular", "orden_adjetivos"]


# ─── El umbral de confianza ───────────────────────────────────────────────────


def test_lo_dudoso_se_guarda_pero_no_cuenta_en_el_dominio(db):
    """Una correccion de baja confianza puede ser un matiz de estilo, no un
    error. Se guarda para poder ensenarla, pero no contamina las estadisticas:
    un dato falso acumulado durante meses es peor que no tener la funcion."""
    db.registrar(correccion(error("registro_formalidad", confianza=0.4, tipo="registro")))
    db.registrar(correccion(error("verbo_pasado_irregular", confianza=0.9)))

    perfil = db.perfil()

    assert [regla for regla, _ in perfil.peores] == ["verbo_pasado_irregular"]
    assert db.contar_errores_guardados() == 2   # los dos estan en la tabla
    assert perfil.total_errores == 1            # solo uno cuenta


def test_el_umbral_se_puede_ajustar(db):
    db.registrar(correccion(error("x", confianza=0.5)), umbral=0.4)

    assert db.perfil().total_errores == 1


# ─── Nivel: mediana, no ultimo valor ──────────────────────────────────────────


def test_la_mediana_de_niveles_resiste_una_muestra_atipica():
    """Copiar una frase de un README no puede subirte a C1."""
    assert mediana_de_niveles(["B1", "B1", "C1", "B1", "B1"]) == "B1"


def test_la_mediana_con_numero_par_toma_el_menor_de_los_dos_centrales():
    """Deliberadamente conservador: mas vale quedarse corto en el nivel que
    hablarle al alumno por encima de lo que entiende."""
    assert mediana_de_niveles(["A2", "B1"]) == "A2"


def test_la_mediana_ignora_niveles_que_no_existen():
    assert mediana_de_niveles(["B1", "Z9", "B1"]) == "B1"


def test_sin_ninguna_muestra_valida_la_mediana_no_inventa():
    assert mediana_de_niveles([]) is None
    assert mediana_de_niveles(["Z9"]) is None


def test_el_nivel_del_perfil_sale_de_las_sesiones_cerradas(db):
    for niveles in (["A2", "A2"], ["B1", "B1"], ["B1", "B2"]):
        sesion = db.abrir_sesion("escenario")
        db.cerrar_sesion(sesion, niveles)

    assert db.perfil().nivel == "B1"


def test_sin_sesiones_cerradas_el_nivel_cae_en_el_de_partida(db):
    assert db.perfil().nivel == "A2"


# ─── Racha de dias ────────────────────────────────────────────────────────────


def test_dos_sesiones_el_mismo_dia_cuentan_como_un_dia(db):
    hoy = date(2026, 9, 9)
    ahora = time.mktime(hoy.timetuple())
    for _ in range(2):
        db.cerrar_sesion(db.abrir_sesion("escenario"), ["B1"], fin=ahora)

    assert db.dias_racha(hoy=hoy) == 1


def test_la_racha_cuenta_dias_consecutivos_hacia_atras(db):
    hoy = date(2026, 9, 9)
    base = time.mktime(hoy.timetuple())
    for atras in (0, 1, 2):
        db.cerrar_sesion(db.abrir_sesion("escenario"), ["B1"], fin=base - atras * DIA)

    assert db.dias_racha(hoy=hoy) == 3


def test_un_hueco_corta_la_racha(db):
    hoy = date(2026, 9, 9)
    base = time.mktime(hoy.timetuple())
    for atras in (0, 1, 3, 4):        # falta el dia 2
        db.cerrar_sesion(db.abrir_sesion("escenario"), ["B1"], fin=base - atras * DIA)

    assert db.dias_racha(hoy=hoy) == 2


def test_practicar_ayer_y_no_hoy_todavia_mantiene_la_racha(db):
    """Si la racha se rompiera a las 00:00 antes de haber practicado, el
    contador desanimaria justo el dia que hay que volver."""
    hoy = date(2026, 9, 9)
    base = time.mktime(hoy.timetuple())
    db.cerrar_sesion(db.abrir_sesion("escenario"), ["B1"], fin=base - DIA)

    assert db.dias_racha(hoy=hoy) == 1


def test_la_ultima_sesion_hace_una_semana_deja_la_racha_a_cero(db):
    hoy = date(2026, 9, 9)
    base = time.mktime(hoy.timetuple())
    db.cerrar_sesion(db.abrir_sesion("escenario"), ["B1"], fin=base - 7 * DIA)

    assert db.dias_racha(hoy=hoy) == 0


def test_sin_sesiones_no_hay_racha(db):
    assert db.dias_racha(hoy=date(2026, 9, 9)) == 0


# ─── Sesiones ─────────────────────────────────────────────────────────────────


def test_registrar_cuenta_los_turnos_de_la_sesion_abierta(db):
    sesion = db.abrir_sesion("escenario")
    db.registrar(correccion(error("x")), sesion_id=sesion)
    db.registrar(correccion(), sesion_id=sesion)   # turno sin errores

    assert db.turnos_de(sesion) == 2


def test_un_turno_sin_errores_no_ensucia_el_dominio(db):
    db.registrar(correccion())

    assert db.perfil().peores == ()
