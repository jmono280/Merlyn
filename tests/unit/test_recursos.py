"""RAM disponible y modelos cargados en Ollama. No habla con el sistema real
ni con Ollama: se falsean `psutil.virtual_memory` y `ollama.ps` (mismo patron
que test_capacidades.py con ollama.show)."""
from src.utils import recursos


class _MemoriaFalsa:
    def __init__(self, available, total):
        self.available = available
        self.total = total


class _ModeloProceso:
    def __init__(self, nombre, size_bytes):
        self.model = nombre
        self.size = size_bytes


class _ProcessResponseFalsa:
    def __init__(self, modelos):
        self.models = modelos


def test_memoria_sistema_convierte_bytes_a_gb(monkeypatch):
    un_gb = 1024 ** 3
    monkeypatch.setattr(
        recursos.psutil, "virtual_memory", lambda: _MemoriaFalsa(available=un_gb * 9.8, total=un_gb * 14.7)
    )
    disponible_gb, total_gb = recursos.memoria_sistema()
    assert round(disponible_gb, 1) == 9.8
    assert round(total_gb, 1) == 14.7


def test_modelos_cargados_lista_vacia_si_ollama_no_tiene_nada_cargado(monkeypatch):
    monkeypatch.setattr(recursos.ollama, "ps", lambda: _ProcessResponseFalsa([]))
    assert recursos.modelos_cargados() == []


def test_modelos_cargados_devuelve_nombre_y_tamano_en_gb(monkeypatch):
    un_gb = 1024 ** 3
    modelos = [
        _ModeloProceso("llama3.2", int(un_gb * 2.6)),
        _ModeloProceso("llama3.1:8b", int(un_gb * 5.6)),
    ]
    monkeypatch.setattr(recursos.ollama, "ps", lambda: _ProcessResponseFalsa(modelos))

    resultado = recursos.modelos_cargados()

    assert resultado is not None
    assert len(resultado) == 2
    nombre0, tamano0 = resultado[0]
    nombre1, tamano1 = resultado[1]
    assert nombre0 == "llama3.2"
    assert round(tamano0, 1) == 2.6
    assert nombre1 == "llama3.1:8b"
    assert round(tamano1, 1) == 5.6


def test_modelos_cargados_devuelve_none_si_ollama_no_responde(monkeypatch):
    """Fallo cerrado: si no se pudo preguntar, no se puede afirmar 'sin
    modelos cargados' (seria falso). None es la senal de que no se supo,
    distinta de la lista vacia (se supo y no habia ninguno)."""
    def ps_que_falla():
        raise ConnectionError("no se pudo conectar con Ollama")

    monkeypatch.setattr(recursos.ollama, "ps", ps_que_falla)

    assert recursos.modelos_cargados() is None


class _RespuestaSinModels:
    """Simula una respuesta de ollama.ps() con forma inesperada: le falta
    el atributo 'models', que hoy es obligatorio en ProcessResponse pero
    que no hay garantia de que siga siendolo para siempre."""
    pass


def test_modelos_cargados_devuelve_none_si_la_respuesta_no_tiene_models(monkeypatch):
    """Una respuesta con forma inesperada (sin 'models') no es lo mismo que
    una respuesta que dice 'no hay nada cargado': lo primero es un
    desconocido, lo segundo es un hecho verificado. Antes de este fix,
    `getattr(respuesta, "models", None) or []` colapsaba ambos casos en
    una lista vacia, afirmando "sin modelos cargados" sin haberlo
    comprobado."""
    monkeypatch.setattr(recursos.ollama, "ps", lambda: _RespuestaSinModels())

    assert recursos.modelos_cargados() is None


def test_descargar_modelo_pide_a_ollama_keep_alive_cero_solo_para_ese_modelo(monkeypatch):
    llamadas = []
    monkeypatch.setattr(
        recursos.ollama, "generate", lambda **kw: llamadas.append(kw)
    )
    assert recursos.descargar_modelo("ollama", "gemma3:4b") is True
    assert llamadas == [{"model": "gemma3:4b", "prompt": "", "keep_alive": 0}]


def test_descargar_modelo_no_toca_ollama_si_el_proveedor_no_es_ollama(monkeypatch):
    llamadas = []
    monkeypatch.setattr(
        recursos.ollama, "generate", lambda **kw: llamadas.append(kw)
    )
    assert recursos.descargar_modelo("openrouter", "x/y") is False
    assert recursos.descargar_modelo("huggingface", "m.gguf") is False
    assert llamadas == []


def test_descargar_modelo_sin_nombre_no_toca_ollama(monkeypatch):
    llamadas = []
    monkeypatch.setattr(
        recursos.ollama, "generate", lambda **kw: llamadas.append(kw)
    )
    assert recursos.descargar_modelo("ollama", "") is False
    assert recursos.descargar_modelo("ollama", None) is False
    assert llamadas == []


def test_descargar_modelo_no_propaga_si_ollama_falla(monkeypatch):
    def _roto(**kw):
        raise ConnectionError("Ollama caido")

    monkeypatch.setattr(recursos.ollama, "generate", _roto)
    assert recursos.descargar_modelo("ollama", "gemma3:4b") is False
