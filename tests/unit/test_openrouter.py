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


# ── Filtro solo_gratis ───────────────────────────────────────────────────────
# La medicion contra el catalogo real (431 modelos) encontro que el sufijo
# ":free" en el id no es fiable: 19 modelos lo llevan, pero hay 22 con
# precio realmente cero -- 3 gratuitos no llevan el sufijo (por ejemplo
# "openrouter/free"). El filtro tiene que mirar el campo 'pricing', no el
# nombre.


def _catalogo_gratis_de_ejemplo():
    return {
        "data": [
            # Gratis de verdad, sin el sufijo ":free" en el id.
            {"id": "openrouter/free", "pricing": {"prompt": "0", "completion": "0"}},
            # Lleva el sufijo pero no es gratis de verdad: el sufijo miente.
            {
                "id": "google/gemma-4-31b-it:free",
                "pricing": {"prompt": "0.0000002", "completion": "0.0000002"},
            },
            # De pago, sin ambiguedad.
            {"id": "openai/gpt-4o-mini", "pricing": {"prompt": "0.00015", "completion": "0.0006"}},
            # Gratis y ademas declara 'tools' -- para el test de combinacion.
            {
                "id": "gratis/con-tools",
                "pricing": {"prompt": "0", "completion": "0"},
                "supported_parameters": ["tools"],
            },
            # Gratis pero sin 'tools' -- tambien para el test de combinacion.
            {
                "id": "gratis/sin-tools",
                "pricing": {"prompt": "0", "completion": "0"},
                "supported_parameters": ["temperature"],
            },
        ]
    }


def test_filtro_gratis_se_basa_en_pricing_no_en_el_sufijo_free(monkeypatch):
    monkeypatch.setattr(
        openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa(_catalogo_gratis_de_ejemplo())
    )
    resultado = openrouter.obtener_modelos(solo_gratis=True)
    # openrouter/free entra aunque no lleve el sufijo; google/gemma...:free
    # queda fuera porque su precio real no es cero pese al sufijo.
    assert "openrouter/free" in resultado.modelos
    assert "google/gemma-4-31b-it:free" not in resultado.modelos
    assert "openai/gpt-4o-mini" not in resultado.modelos


def test_filtro_gratis_y_tools_se_combinan(monkeypatch):
    monkeypatch.setattr(
        openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa(_catalogo_gratis_de_ejemplo())
    )
    resultado = openrouter.obtener_modelos(solo_con_tools=True, solo_gratis=True)
    assert resultado.modelos == ["gratis/con-tools"]


@pytest.mark.parametrize(
    "pricing",
    [
        pytest.param(None, id="pricing_ausente_como_none"),
        pytest.param("no-es-un-dict", id="pricing_no_es_diccionario"),
        pytest.param({}, id="faltan_las_dos_claves"),
        pytest.param({"prompt": "0"}, id="falta_completion"),
        pytest.param({"completion": "0"}, id="falta_prompt"),
        pytest.param({"prompt": None, "completion": "0"}, id="prompt_none"),
        pytest.param({"prompt": "0", "completion": None}, id="completion_none"),
        pytest.param({"prompt": "gratis", "completion": "0"}, id="prompt_no_numerico"),
        pytest.param({"prompt": "0", "completion": "gratis"}, id="completion_no_numerico"),
        pytest.param({"prompt": "-0.0001", "completion": "0"}, id="prompt_negativo"),
        pytest.param({"prompt": "0", "completion": "-0.0001"}, id="completion_negativo"),
        pytest.param({"prompt": False, "completion": False}, id="booleanos_no_cuentan_como_cero"),
    ],
)
def test_pricing_malformado_o_no_cero_no_cuenta_como_gratis(monkeypatch, pricing):
    """El riesgo es cobrar por algo que la UI mostro como gratuito: un
    precio desconocido, ausente o con forma rara nunca debe pasar el
    filtro. Cubre las formas del encargo: ausente, claves faltantes, None,
    cadena no numerica y numero negativo -- mas booleanos, que en Python
    son int (False == 0) y colarian un falso gratis si no se excluyen a
    proposito."""
    entrada = {"id": "raro/modelo"}
    if pricing == "sin_campo_pricing":
        pass
    else:
        entrada["pricing"] = pricing
    cuerpo = {"data": [entrada]}
    monkeypatch.setattr(openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa(cuerpo))
    resultado = openrouter.obtener_modelos(solo_gratis=True)
    assert resultado.modelos == []


def test_pricing_ausente_del_todo_no_cuenta_como_gratis(monkeypatch):
    cuerpo = {"data": [{"id": "sin/pricing"}]}
    monkeypatch.setattr(openrouter.requests, "get", lambda *a, **k: _RespuestaFalsa(cuerpo))
    resultado = openrouter.obtener_modelos(solo_gratis=True)
    assert resultado.modelos == []


# ── Integracion con ModelManager ────────────────────────────────────────────
# _get_openrouter_models consulta este modulo y cae al fallback fijo de
# cfg.OPENROUTER_MODELS cuando en_vivo es False.


def test_model_manager_usa_catalogo_en_vivo_y_lo_marca(monkeypatch):
    from src.models.model import ModelManager

    monkeypatch.setattr(
        openrouter,
        "obtener_modelos",
        lambda solo_con_tools=False, solo_gratis=False: openrouter.ResultadoCatalogo(["a/b"], True),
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
        lambda solo_con_tools=False, solo_gratis=False: openrouter.ResultadoCatalogo([], False),
    )
    mm = ModelManager()
    assert mm.get_available_models("openrouter") == cfg.OPENROUTER_MODELS
    assert mm.openrouter_en_vivo is False


def test_model_manager_reenvia_solo_con_tools_a_openrouter(monkeypatch):
    from src.models.model import ModelManager

    recibido = {}

    def fake_obtener(solo_con_tools=False, solo_gratis=False):
        recibido["valor"] = solo_con_tools
        return openrouter.ResultadoCatalogo(["a/b"], True)

    monkeypatch.setattr(openrouter, "obtener_modelos", fake_obtener)
    mm = ModelManager()
    mm.get_available_models("openrouter", solo_con_tools=True)
    assert recibido["valor"] is True


def test_model_manager_reenvia_solo_gratis_a_openrouter(monkeypatch):
    from src.models.model import ModelManager

    recibido = {}

    def fake_obtener(solo_con_tools=False, solo_gratis=False):
        recibido["valor"] = solo_gratis
        return openrouter.ResultadoCatalogo(["a/b"], True)

    monkeypatch.setattr(openrouter, "obtener_modelos", fake_obtener)
    mm = ModelManager()
    mm.get_available_models("openrouter", solo_gratis=True)
    assert recibido["valor"] is True


def test_model_manager_sin_solo_gratis_no_se_reenvia_como_true(monkeypatch):
    from src.models.model import ModelManager

    recibido = {}

    def fake_obtener(solo_con_tools=False, solo_gratis=False):
        recibido["valor"] = solo_gratis
        return openrouter.ResultadoCatalogo(["a/b"], True)

    monkeypatch.setattr(openrouter, "obtener_modelos", fake_obtener)
    mm = ModelManager()
    mm.get_available_models("openrouter")
    assert recibido["valor"] is False
