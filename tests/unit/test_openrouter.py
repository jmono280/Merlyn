"""Catalogo en vivo de OpenRouter (src/models/openrouter.py). Hermano de
test_capacidades.py: alli se falsea ollama.show, aqui se falsea
requests.get. Ninguna prueba de este fichero toca la red real."""
import pytest

from src.models import openrouter


@pytest.fixture(autouse=True)
def _cache_limpio():
    """El cache es un diccionario a nivel de modulo: sin esto, una prueba
    dejaria su catalogo cacheado y contaminaria la siguiente."""
    openrouter.limpiar_cache()
    yield
    openrouter.limpiar_cache()


class _RespuestaFalsa:
    def __init__(self, cuerpo, status_ok=True):
        self._cuerpo = cuerpo
        self._status_ok = status_ok

    def raise_for_status(self):
        if not self._status_ok:
            raise RuntimeError("HTTP error")

    def json(self):
        return self._cuerpo


def _catalogo_de_ejemplo():
    return {
        "data": [
            {"id": "a/con-tools", "supported_parameters": ["tools", "temperature"]},
            {"id": "b/sin-tools", "supported_parameters": ["temperature"]},
            {"id": "c/con-tools-otra-vez", "supported_parameters": ["tools"]},
        ]
    }


def test_lista_completa_se_devuelve_parseada(monkeypatch):
    monkeypatch.setattr(
        openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa(_catalogo_de_ejemplo())
    )
    resultado = openrouter.obtener_modelos()
    assert resultado.en_vivo is True
    assert resultado.modelos == ["a/con-tools", "b/sin-tools", "c/con-tools-otra-vez"]


def test_filtro_tools_conserva_solo_los_que_lo_declaran(monkeypatch):
    monkeypatch.setattr(
        openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa(_catalogo_de_ejemplo())
    )
    resultado = openrouter.obtener_modelos(solo_con_tools=True)
    assert resultado.en_vivo is True
    assert resultado.modelos == ["a/con-tools", "c/con-tools-otra-vez"]


def test_cache_evita_una_segunda_llamada_de_red(monkeypatch):
    llamadas = []

    def get_falso(*a, **k):
        llamadas.append(1)
        return _RespuestaFalsa(_catalogo_de_ejemplo())

    monkeypatch.setattr(openrouter.requests, "get", get_falso)
    openrouter.obtener_modelos()
    openrouter.obtener_modelos(solo_con_tools=True)
    assert len(llamadas) == 1


def test_cache_expira_pasado_el_ttl(monkeypatch):
    llamadas = []

    def get_falso(*a, **k):
        llamadas.append(1)
        return _RespuestaFalsa(_catalogo_de_ejemplo())

    monkeypatch.setattr(openrouter.requests, "get", get_falso)
    reloj = {"ahora": 1000.0}
    monkeypatch.setattr(openrouter.time, "monotonic", lambda: reloj["ahora"])

    openrouter.obtener_modelos()
    reloj["ahora"] += openrouter._CACHE_TTL_SEGUNDOS + 1
    openrouter.obtener_modelos()

    assert len(llamadas) == 2


def test_fallo_de_red_degrada_a_senal_no_en_vivo_sin_lanzar(monkeypatch):
    def get_que_falla(*a, **k):
        raise ConnectionError("sin red")

    monkeypatch.setattr(openrouter.requests, "get", get_que_falla)
    resultado = openrouter.obtener_modelos()
    assert resultado.en_vivo is False
    assert resultado.modelos == []


def test_timeout_degrada_a_senal_no_en_vivo_sin_lanzar(monkeypatch):
    import requests as requests_real

    def get_que_expira(*a, **k):
        raise requests_real.exceptions.Timeout("tardo demasiado")

    monkeypatch.setattr(openrouter.requests, "get", get_que_expira)
    resultado = openrouter.obtener_modelos()
    assert resultado.en_vivo is False
    assert resultado.modelos == []


def test_http_error_degrada_a_senal_no_en_vivo(monkeypatch):
    monkeypatch.setattr(
        openrouter.requests,
        "get",
        lambda *a, **k: _RespuestaFalsa({"data": []}, status_ok=False),
    )
    resultado = openrouter.obtener_modelos()
    assert resultado.en_vivo is False


def test_respuesta_sin_data_degrada_a_senal_no_en_vivo(monkeypatch):
    monkeypatch.setattr(
        openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa({"otracosa": []})
    )
    resultado = openrouter.obtener_modelos()
    assert resultado.en_vivo is False
    assert resultado.modelos == []


def test_data_no_es_una_lista_degrada_a_senal_no_en_vivo(monkeypatch):
    monkeypatch.setattr(
        openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa({"data": {"raro": True}})
    )
    resultado = openrouter.obtener_modelos()
    assert resultado.en_vivo is False


def test_entrada_sin_id_se_descarta_sin_romper_el_resto(monkeypatch):
    cuerpo = {
        "data": [
            {"supported_parameters": ["tools"]},
            {"id": "ok/modelo", "supported_parameters": ["tools"]},
        ]
    }
    monkeypatch.setattr(openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa(cuerpo))
    resultado = openrouter.obtener_modelos()
    assert resultado.modelos == ["ok/modelo"]


def test_supported_parameters_ausente_no_pasa_el_filtro_tools(monkeypatch):
    """Sin supported_parameters no hay como saber si declara 'tools':
    fallar cerrado, igual que capacidades.declara_tools con capabilities
    ausente."""
    cuerpo = {"data": [{"id": "sin/parametros"}]}
    monkeypatch.setattr(openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa(cuerpo))
    resultado = openrouter.obtener_modelos(solo_con_tools=True)
    assert resultado.modelos == []
    resultado_sin_filtro = openrouter.obtener_modelos(solo_con_tools=False)
    assert resultado_sin_filtro.modelos == ["sin/parametros"]


def test_supported_parameters_como_cadena_no_pasa_el_filtro(monkeypatch):
    """Igual que test_declara_tools_false_si_capabilities_es_la_cadena_tools
    en test_capacidades.py: 'tools' (str) no es ['tools'] (list). 'in'
    sobre un str busca subcadena, no elemento."""
    cuerpo = {"data": [{"id": "raro/modelo", "supported_parameters": "tools"}]}
    monkeypatch.setattr(openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa(cuerpo))
    resultado = openrouter.obtener_modelos(solo_con_tools=True)
    assert resultado.modelos == []


def test_entrada_no_es_un_diccionario_se_descarta(monkeypatch):
    cuerpo = {"data": ["esto-no-es-un-dict", {"id": "ok/modelo"}]}
    monkeypatch.setattr(openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa(cuerpo))
    resultado = openrouter.obtener_modelos()
    assert resultado.modelos == ["ok/modelo"]


# ── Integracion con ModelManager ────────────────────────────────────────────
# _get_openrouter_models consulta este modulo y cae al fallback fijo de
# cfg.OPENROUTER_MODELS cuando en_vivo es False.


def test_model_manager_usa_catalogo_en_vivo_y_lo_marca(monkeypatch):
    from src.models.model import ModelManager

    monkeypatch.setattr(
        openrouter,
        "obtener_modelos",
        lambda solo_con_tools=False: openrouter.ResultadoCatalogo(["a/b"], True),
    )
    mm = ModelManager()
    assert mm.get_available_models("openrouter") == ["a/b"]
    assert mm.openrouter_en_vivo is True


def test_model_manager_cae_al_fallback_si_no_esta_en_vivo(monkeypatch):
    import src.config as cfg
    from src.models.model import ModelManager

    monkeypatch.setattr(
        openrouter,
        "obtener_modelos",
        lambda solo_con_tools=False: openrouter.ResultadoCatalogo([], False),
    )
    mm = ModelManager()
    assert mm.get_available_models("openrouter") == cfg.OPENROUTER_MODELS
    assert mm.openrouter_en_vivo is False


def test_model_manager_reenvia_solo_con_tools_a_openrouter(monkeypatch):
    from src.models.model import ModelManager

    recibido = {}

    def fake_obtener(solo_con_tools=False):
        recibido["valor"] = solo_con_tools
        return openrouter.ResultadoCatalogo(["a/b"], True)

    monkeypatch.setattr(openrouter, "obtener_modelos", fake_obtener)
    mm = ModelManager()
    mm.get_available_models("openrouter", solo_con_tools=True)
    assert recibido["valor"] is True
