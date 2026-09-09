"""Las semillas: con que arranca un turno.

Los cuatro modos de practica no son cuatro funciones, son cuatro formas de
abrir el mismo turno. La correccion, el perfil y la adaptacion del tutor son
identicos en todos; lo unico que cambia es esto.

De la Fase 2 sale solo el modo escenario. Los otros tres (documento, texto
pegado, ejercicio) llegan en la Fase 3 y solo añaden funciones aqui.

El planteamiento del escenario de rol viene de 5uru/Discute (Apache 2.0):
en vez de "practiquemos ingles", una situacion con papeles repartidos que da
un objetivo comunicativo y una razon para producir lenguaje concreto.

Sin Streamlit: lo vigila tests/unit/test_capas.py.
"""
from typing import Callable

import src.config as cfg
from src.services.ingles.modelos import Semilla

_FORMATO = """Write ONE paragraph of 60-80 words, maximum 4 sentences, setting up an
English conversation practice scenario.

Requirements:
- Start with a vivid place and situation.
- State the two roles explicitly: "I am [English learner role]" and
  "You are [native English speaker role]".
- Embed one language challenge implicitly, through the situation.
- Include one culturally specific detail (a custom, an item, a piece of etiquette).

Do not write any of this:
- No dialogue examples. No lists. No bullet points. No explanations.
Return only the paragraph."""

PROMPT_ESCENARIO_ALEATORIO = (
    "You generate English practice scenarios set in everyday places: airports, "
    "supermarkets, parks, restaurants, shops, clinics.\n\n" + _FORMATO
)

PROMPT_ESCENARIO_A_MEDIDA = (
    "You generate English practice scenarios.\n\n"
    "Situation requested by the learner: {situacion}\n\n" + _FORMATO
)

# Si la generacion falla, esto permite empezar igual. Quedarse sin practicar
# porque no se pudo inventar un decorado seria absurdo: el escenario es el
# envoltorio, no la funcion.
ESCENARIO_DE_RESERVA = (
    "At a small neighbourhood cafe on a rainy afternoon, I am an English "
    "learner who has just moved to the city. You are the barista, unhurried "
    "and curious, wiping down the counter between orders. I want to order "
    "something warm and ask what people around here usually get."
)

INSTRUCCION_ESCENARIO = (
    "Play the character described in the scenario below. Stay in character "
    "the whole time and never mention that you are an AI.\n\nScenario:"
)


def _generar_por_defecto(prompt: str) -> str:
    from src.services.llm_service import build_chat_model

    # Temperatura alta: inventar decorados variados es justo lo que se le pide.
    modelo = build_chat_model("openrouter", cfg.INGLES_MODELO_CONVERSACION, temperature=0.9)
    return modelo.invoke(prompt).content


def semilla_escenario(
    situacion: str = "", llamar: Callable[[str], str] | None = None
) -> Semilla:
    """Un escenario de rol, a medida o aleatorio.

    Nunca lanza ni devuelve vacio: si el generador falla, se usa el escenario
    de reserva para que siempre se pueda empezar a practicar.
    """
    situacion = (situacion or "").strip()
    prompt = (
        PROMPT_ESCENARIO_A_MEDIDA.format(situacion=situacion)
        if situacion else PROMPT_ESCENARIO_ALEATORIO
    )
    llamar = llamar or _generar_por_defecto
    try:
        escenario = (llamar(prompt) or "").strip()
    except Exception:  # noqa: BLE001 -- ver docstring
        escenario = ""
    return Semilla(
        modo="escenario",
        instruccion=INSTRUCCION_ESCENARIO,
        material=escenario or ESCENARIO_DE_RESERVA,
    )
