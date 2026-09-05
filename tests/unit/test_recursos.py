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
