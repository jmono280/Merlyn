"""Las semillas: con que arranca un turno.

Los cuatro modos no son cuatro funciones, son cuatro formas de abrir el
mismo turno. La correccion, el perfil y la adaptacion del tutor son
identicos en todos.

De la Fase 2 solo sale el modo escenario; los otros tres llegan en la 3.
"""
from src.services.ingles.semillas import (
    ESCENARIO_DE_RESERVA,
    PROMPT_ESCENARIO_A_MEDIDA,
    PROMPT_ESCENARIO_ALEATORIO,
    semilla_escenario,
)

ESCENARIO = (
    "At JFK's hectic security line, I'm a first-time flyer whose bag keeps "
    "triggering alarms. You are the TSA agent holding my laptop."
)


def test_la_semilla_de_escenario_lleva_el_texto_generado():
    semilla = semilla_escenario(llamar=lambda _p: ESCENARIO)

    assert semilla.modo == "escenario"
    assert semilla.material == ESCENARIO
    assert semilla.instruccion


def test_sin_situacion_se_pide_una_aleatoria():
    prompts = []

    semilla_escenario(llamar=lambda p: prompts.append(p) or ESCENARIO)

    assert prompts[0] == PROMPT_ESCENARIO_ALEATORIO


def test_con_situacion_se_pide_a_medida_y_se_incorpora():
    prompts = []

    semilla_escenario("pedir cita en el medico",
                      llamar=lambda p: prompts.append(p) or ESCENARIO)

    assert "pedir cita en el medico" in prompts[0]
    assert prompts[0] != PROMPT_ESCENARIO_ALEATORIO


def test_una_situacion_con_llaves_no_rompe_la_plantilla():
    """El usuario escribe en un text_input; puede teclear cualquier cosa."""
    prompts = []

    semilla_escenario("hablar de {variables} en programacion",
                      llamar=lambda p: prompts.append(p) or ESCENARIO)

    assert "{variables}" in prompts[0]


def test_los_prompts_piden_el_formato_que_funciona():
    """60-80 palabras y los dos papeles explicitos. Sin el reparto de
    papeles, el modelo genera una descripcion de escena y el tutor no sabe
    a quien tiene que interpretar."""
    for prompt in (PROMPT_ESCENARIO_ALEATORIO, PROMPT_ESCENARIO_A_MEDIDA):
        assert "60-80" in prompt
        assert "You are" in prompt
        assert "I am" in prompt


def test_los_prompts_prohiben_los_ejemplos_de_dialogo():
    """Es por donde se va el modelo: si le dejas escribir dialogo, escribe la
    conversacion entera en vez de plantear la situacion."""
    for prompt in (PROMPT_ESCENARIO_ALEATORIO, PROMPT_ESCENARIO_A_MEDIDA):
        assert "No dialogue" in prompt


# ─── Que nunca te deje sin empezar ────────────────────────────────────────────


def test_si_el_generador_falla_hay_un_escenario_de_reserva():
    """Quedarse sin poder empezar a practicar porque falle la generacion
    seria absurdo: el escenario es el envoltorio, no la funcion."""
    def revienta(_p):
        raise ConnectionError("sin red")

    semilla = semilla_escenario(llamar=revienta)

    assert semilla.material == ESCENARIO_DE_RESERVA
    assert semilla.modo == "escenario"


def test_si_el_generador_devuelve_vacio_tambien_hay_reserva():
    for vacio in ("", "   ", None):
        assert semilla_escenario(llamar=lambda _p: vacio).material == ESCENARIO_DE_RESERVA


def test_el_escenario_de_reserva_reparte_los_papeles():
    assert "You are" in ESCENARIO_DE_RESERVA
    assert "I am" in ESCENARIO_DE_RESERVA
