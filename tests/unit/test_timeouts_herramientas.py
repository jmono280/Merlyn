"""Toda herramienta que salga a la red debe llevar timeout. No hace red aqui."""
import src.config as cfg
from src.utils import web_extractor


def test_el_extractor_pasa_timeout_a_la_peticion(monkeypatch):
    capturado = {}

    class LoaderFalso:
        def __init__(self, **kwargs):
            capturado.update(kwargs)
        def load(self):
            return []

    monkeypatch.setattr(web_extractor, "WebBaseLoader", LoaderFalso)
    web_extractor.extrac_from_website("http://ejemplo.test")
    assert capturado["requests_kwargs"]["timeout"] == cfg.AGENT_TOOL_TIMEOUT


def test_el_timeout_explicito_gana(monkeypatch):
    capturado = {}

    class LoaderFalso:
        def __init__(self, **kwargs):
            capturado.update(kwargs)
        def load(self):
            return []

    monkeypatch.setattr(web_extractor, "WebBaseLoader", LoaderFalso)
    web_extractor.extrac_from_website("http://ejemplo.test", timeout=3)
    assert capturado["requests_kwargs"]["timeout"] == 3


def test_fetch_webpage_devuelve_un_error_legible_si_expira(monkeypatch):
    """Un timeout no debe propagarse: la herramienta devuelve texto al LLM."""
    from src.tools import web_tools

    def revienta(*a, **k):
        raise TimeoutError("se agoto el tiempo")

    monkeypatch.setattr(web_tools, "extrac_from_website", revienta)
    herramienta = web_tools.build_web_fetch_tool()
    salida = herramienta.invoke({"url": "http://lenta.test"})
    assert isinstance(salida, str)
    assert "http://lenta.test" in salida
