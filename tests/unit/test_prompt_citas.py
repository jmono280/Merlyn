"""El prompt debe pedir citas y manejar el caso sin contexto."""
from src.services.llm_service import PROMPT_CITAS


def test_el_prompt_pide_citar_por_numero():
    texto = PROMPT_CITAS.lower()
    assert "[1]" in PROMPT_CITAS
    assert "cita" in texto or "citar" in texto


def test_el_prompt_prohibe_inventar_cuando_no_hay_contexto():
    texto = PROMPT_CITAS.lower()
    assert "no se encontro" in texto or "sin contexto" in texto
