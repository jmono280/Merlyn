"""Ningun control de la UI debe prometer algo que el codigo no hace.

Estos tres tests son comprobaciones ESTRUCTURALES: buscan la AUSENCIA de
ciertas cadenas en el codigo fuente, no ejercitan comportamiento. Son
fragiles por naturaleza -- pueden fallar por razones ajenas al
comportamiento real, y podrian pasar aunque el comportamiento subyacente
estuviera roto. Se aceptan aqui porque el requisito ES estructural: estos
tres controles no deben existir en absoluto. Nadie debe confundirlos con
cobertura de comportamiento (la Task 5 de este mismo plan ya escarmento con
un test que parecia verificar comportamiento y solo verificaba texto)."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
MAIN = (RAIZ / "main.py").read_text(encoding="utf-8")
VIEW = (RAIZ / "src" / "ui" / "view.py").read_text(encoding="utf-8")
CONFIG = (RAIZ / "src" / "config.py").read_text(encoding="utf-8")


def test_no_se_ofrece_tavily_sin_implementacion():
    """Solo hay implementacion de ddgs; ofrecer tavily es mentir al usuario."""
    assert "tavily" not in MAIN.lower()
    assert "tavily" not in CONFIG.lower()


def test_no_se_ofrece_un_interruptor_de_confirmacion_que_no_se_consulta():
    """La confirmacion manual es siempre obligatoria: no es configurable."""
    assert "AGENT_CODE_REQUIRE_CONFIRM" not in MAIN
    assert "AGENT_CODE_REQUIRE_CONFIRM" not in CONFIG


def test_no_se_ofrece_context_size_que_no_llega_al_modelo():
    """Context Size se guardaba en View._context_size y nunca llegaba al
    modelo (no hay num_ctx en ningun lado); conectarlo seria funcionalidad
    nueva fuera de alcance (spec S7.4), asi que se retira en vez de arreglarse."""
    assert "Context Size" not in VIEW
    assert "_context_size" not in VIEW
    assert "DEFAULT_CONTEXT_SIZE" not in CONFIG


def test_no_sobrevive_web_search_provider_sin_lector():
    """src.tools.web_tools usa `ddgs` fijo; el control de la UI para elegir
    proveedor de busqueda ya se retiro, pero la variable de config
    sobrevivio sin que nadie la leyera. Debe desaparecer del todo, no solo
    de la UI."""
    assert "WEB_SEARCH_PROVIDER" not in CONFIG
    assert "WEB_SEARCH_PROVIDER" not in MAIN
