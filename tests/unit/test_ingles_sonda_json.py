"""La sonda de JSON: comprobar antes de empezar, no a mitad de sesion.

Mismo espiritu que sonda.py con el tool-calling del agente. La leccion que
viene de alli y que aqui se repite: distinguir "este modelo no sirve" de "no
se pudo comprobar". Son cosas distintas y presentar la segunda como la
primera es acusar a un modelo de algo que no se ha medido.
"""
import json

import pytest

from src.services.ingles.sonda_json import probar_json

CORRECCION_VALIDA = json.dumps({
    "texto_corregido": "I went to the store yesterday.",
    "errores": [{
        "regla": "past_simple_irregular", "tipo": "gramatica",
        "original": "I go", "correccion": "I went",
        "explicacion": "Pasado irregular.", "confianza": 0.9,
    }],
    "nivel_estimado": "B1",
    "fortalezas": ["a", "b"],
    "mejora": "c",
})


def test_un_modelo_que_devuelve_el_esquema_pasa_la_sonda():
    resultado = probar_json("modelo-x", llamar=lambda _p: CORRECCION_VALIDA)

    assert resultado.soporta is True
    assert resultado.se_ejecuto is True
    assert resultado.segundos >= 0


def test_tambien_pasa_si_lo_envuelve_en_un_bloque_de_codigo():
    """Es como responden muchos modelos, y el corrector ya lo sabe extraer:
    rechazarlo aqui descartaria modelos perfectamente utiles."""
    envuelto = "```json\n" + CORRECCION_VALIDA + "\n```"

    assert probar_json("modelo-x", llamar=lambda _p: envuelto).soporta is True


def test_un_modelo_que_contesta_en_prosa_no_pasa():
    resultado = probar_json("modelo-x", llamar=lambda _p: "Your sentence is almost correct!")

    assert resultado.soporta is False
    assert resultado.se_ejecuto is True      # respondio; simplemente no sirve
    assert resultado.detalle


def test_un_json_sin_la_lista_de_errores_no_pasa():
    """Devolver JSON no basta: tiene que ser el esquema que se necesita."""
    resultado = probar_json("modelo-x", llamar=lambda _p: '{"nivel_estimado": "B1"}')

    assert resultado.soporta is False
    assert resultado.se_ejecuto is True


def test_si_no_se_pudo_llamar_no_se_acusa_al_modelo():
    """La distincion que importa: se_ejecuto=False significa que no se ha
    medido nada sobre el modelo. Un fallo de red no es un veredicto."""
    def revienta(_prompt):
        raise ConnectionError("sin red")

    resultado = probar_json("modelo-x", llamar=revienta)

    assert resultado.soporta is False
    assert resultado.se_ejecuto is False
    assert "sin red" in resultado.detalle


def test_si_se_agota_el_plazo_tampoco_se_acusa_al_modelo():
    import time as _t

    def lentisimo(_prompt):
        _t.sleep(5)
        return CORRECCION_VALIDA

    resultado = probar_json("modelo-x", llamar=lentisimo, timeout=0.2)

    assert resultado.soporta is False
    assert resultado.se_ejecuto is False
    assert "plazo" in resultado.detalle.lower()
    assert resultado.segundos < 2       # devuelve pronto, no espera los 5s


def test_la_sonda_dice_cuantos_errores_encontro():
    """Para poder enseñarselo al usuario: una sonda que solo dice "ok" no
    permite ver si el modelo entendio el encargo o devolvio un cascaron."""
    resultado = probar_json("modelo-x", llamar=lambda _p: CORRECCION_VALIDA)

    assert "1" in resultado.detalle


@pytest.mark.openrouter
def test_un_modelo_real_de_openrouter_pasa_la_sonda():
    """Gasta dinero, asi que exige opt-in explicito.

    No basta con saltarla si falta la clave: en cuanto haya una configurada,
    una prueba que cobra se ejecutaria sola en cada `pytest tests/`. Se pide
    MERLYN_TEST_OPENROUTER=1 para que correrla sea siempre una decision.
    """
    import os

    import src.config as cfg

    if os.getenv("MERLYN_TEST_OPENROUTER") != "1":
        pytest.skip("pon MERLYN_TEST_OPENROUTER=1 para correrla (gasta dinero)")
    if not cfg.OPENROUTER_API_KEY or not cfg.INGLES_MODELO_CORRECTOR:
        pytest.skip("sin OPENROUTER_API_KEY o INGLES_MODELO_CORRECTOR")

    resultado = probar_json(cfg.INGLES_MODELO_CORRECTOR)

    assert resultado.se_ejecuto, resultado.detalle
    assert resultado.soporta, resultado.detalle
