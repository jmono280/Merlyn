"""Servidor Ollama activo: local (por defecto) o remoto. No abre ninguna
conexion real: se falsean ollama.Client y las clases de LangChain."""
import subprocess

import pytest

import src.config as cfg
from src.utils import ollama_host


class _ClienteFalso:
    """Doble de ollama.Client: registra con que host/timeout se creo."""
    creados = []

    def __init__(self, host=None, **kwargs):
        self.host = host
        self.kwargs = kwargs
        _ClienteFalso.creados.append(self)

    def list(self):
        return type("R", (), {"models": [type("M", (), {"model": "a:1"})(), type("M", (), {"model": "b:2"})()]})()

    def ps(self):
        return type("R", (), {"models": []})()

    def show(self, modelo):
        return ("show", modelo)

    def generate(self, **kw):
        _ClienteFalso.ultimo_generate = kw


@pytest.fixture(autouse=True)
def _cliente_falso(monkeypatch):
    _ClienteFalso.creados = []
    monkeypatch.setattr(ollama_host.ollama, "Client", _ClienteFalso)


def _remoto(monkeypatch, host="http://192.168.1.50:11434"):
    monkeypatch.setattr(cfg, "OLLAMA_HOST_ACTIVO", host)


# --- normalizar_host ---------------------------------------------------

@pytest.mark.parametrize("entrada, esperado", [
    ("192.168.1.50", "http://192.168.1.50:11434"),
    ("192.168.1.50:8080", "http://192.168.1.50:8080"),
    ("http://192.168.1.50", "http://192.168.1.50:11434"),
    ("http://192.168.1.50:11434/api/generate", "http://192.168.1.50:11434"),
    ("  mi-servidor.local  ", "http://mi-servidor.local:11434"),
    ("https://ollama.casa:443", "https://ollama.casa:443"),
    ("http://[::1]:11434", "http://[::1]:11434"),
])
def test_normalizar_host_acepta_ip_con_o_sin_puerto_y_esquema(entrada, esperado):
    assert ollama_host.normalizar_host(entrada) == esperado


@pytest.mark.parametrize("entrada", ["", "   ", None, "http://", "ftp://x", "a b", "host:abc", "host:99999"])
def test_normalizar_host_rechaza_entradas_invalidas(entrada):
    assert ollama_host.normalizar_host(entrada) is None


# --- host_activo / api -------------------------------------------------

def test_en_local_no_hay_host_activo_y_api_es_el_modulo_ollama(monkeypatch):
    monkeypatch.setattr(cfg, "OLLAMA_HOST_ACTIVO", None)
    assert ollama_host.host_activo() is None
    assert ollama_host.api() is ollama_host.ollama
    assert _ClienteFalso.creados == []


def test_en_remoto_api_es_un_cliente_apuntando_al_servidor(monkeypatch):
    _remoto(monkeypatch)
    cliente = ollama_host.api()
    assert isinstance(cliente, _ClienteFalso)
    assert cliente.host == "http://192.168.1.50:11434"
    assert cliente.kwargs.get("timeout")  # nunca sin limite: un servidor caido no debe colgar la UI


# --- probar_conexion ---------------------------------------------------

def test_probar_conexion_ok_cuenta_los_modelos():
    ok, detalle = ollama_host.probar_conexion("http://192.168.1.50:11434")
    assert ok is True
    assert "2" in detalle


def test_probar_conexion_no_propaga_si_falla(monkeypatch):
    class _Roto(_ClienteFalso):
        def list(self):
            raise ConnectionError("sin ruta")

    monkeypatch.setattr(ollama_host.ollama, "Client", _Roto)
    ok, detalle = ollama_host.probar_conexion("http://192.168.1.50:11434")
    assert ok is False
    assert detalle


# --- cableado en los puntos que hablan con Ollama ----------------------

def test_chatollama_recibe_el_host_activo(monkeypatch):
    import src.services.llm_service as llm
    recibido = {}
    monkeypatch.setattr(llm, "ChatOllama", lambda **kw: recibido.update(kw) or object())
    monkeypatch.setattr(cfg, "OLLAMA_HOST_ACTIVO", None)
    llm.build_chat_model("ollama", "m")
    assert recibido["base_url"] is None
    _remoto(monkeypatch)
    llm.build_chat_model("ollama", "m")
    assert recibido["base_url"] == "http://192.168.1.50:11434"


def test_embeddings_reciben_el_host_activo(monkeypatch, tmp_path):
    import src.services.vectors as vectors
    recibido = {}
    monkeypatch.setattr(vectors, "OllamaEmbeddings", lambda **kw: recibido.update(kw) or object())
    monkeypatch.setattr(vectors, "Chroma", lambda **kw: object())
    monkeypatch.setattr(vectors.chromadb, "PersistentClient",
                        lambda path: type("C", (), {"get_or_create_collection": lambda s, n: object()})())
    _remoto(monkeypatch)
    vectors.ChromaManager(path=str(tmp_path), collection_name="x")
    assert recibido["base_url"] == "http://192.168.1.50:11434"


def test_listado_de_modelos_en_local_sigue_usando_el_binario_ollama(monkeypatch):
    from src.models.model import ModelManager
    monkeypatch.setattr(cfg, "OLLAMA_HOST_ACTIVO", None)
    monkeypatch.setattr(subprocess, "check_output",
                        lambda *a, **k: "NAME ID SIZE MODIFIED\nllama3.2:latest abc 1GB now\n")
    assert ModelManager()._get_ollama_models() == ["llama3.2:latest"]


def test_listado_de_modelos_en_remoto_pregunta_al_servidor_no_al_binario_local(monkeypatch):
    from src.models.model import ModelManager

    def _no_debe_llamarse(*a, **k):
        raise AssertionError("no debe ejecutar el binario ollama local en modo remoto")

    monkeypatch.setattr(subprocess, "check_output", _no_debe_llamarse)
    _remoto(monkeypatch)
    assert ModelManager()._get_ollama_models() == ["a:1", "b:2"]


def test_listado_remoto_caido_devuelve_lista_vacia_sin_propagar(monkeypatch):
    from src.models.model import ModelManager

    class _Roto(_ClienteFalso):
        def list(self):
            raise ConnectionError("caido")

    monkeypatch.setattr(ollama_host.ollama, "Client", _Roto)
    _remoto(monkeypatch)
    assert ModelManager()._get_ollama_models() == []


def test_ps_y_descarga_van_al_servidor_remoto(monkeypatch):
    from src.utils import recursos
    _remoto(monkeypatch)
    assert recursos.modelos_cargados() == []
    assert recursos.descargar_modelo("ollama", "gemma3:4b") is True
    assert _ClienteFalso.ultimo_generate == {"model": "gemma3:4b", "prompt": "", "keep_alive": 0}
    assert {c.host for c in _ClienteFalso.creados} == {"http://192.168.1.50:11434"}


def test_show_de_capacidades_va_al_servidor_remoto(monkeypatch):
    from src.models import capacidades
    _remoto(monkeypatch)
    llamadas = []
    monkeypatch.setattr(_ClienteFalso, "show", lambda self, m: llamadas.append((self.host, m)) or (_ for _ in ()).throw(RuntimeError("x")))
    capacidades.declara_tools("modelo:1")
    assert llamadas == [("http://192.168.1.50:11434", "modelo:1")]
