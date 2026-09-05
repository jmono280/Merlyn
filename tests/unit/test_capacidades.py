"""Filtro por capacidad declarada. No habla con Ollama: se falsea ollama.show."""
import pytest

from src.models import capacidades


class _RespuestaFalsa:
    def __init__(self, capabilities):
        self.capabilities = capabilities


def _falsear_show(monkeypatch, mapa):
    """mapa: {nombre_modelo: [capacidades]} ; un nombre ausente lanza excepcion."""
    def show(modelo):
        if modelo not in mapa:
            raise RuntimeError(f"modelo desconocido: {modelo}")
        return _RespuestaFalsa(mapa[modelo])
    monkeypatch.setattr(capacidades.ollama, "show", show)


def test_declara_tools_true_si_la_capacidad_esta(monkeypatch):
    _falsear_show(monkeypatch, {"bueno": ["completion", "tools"]})
    assert capacidades.declara_tools("bueno") is True


def test_declara_tools_false_si_no_esta(monkeypatch):
    _falsear_show(monkeypatch, {"solo_texto": ["completion"]})
    assert capacidades.declara_tools("solo_texto") is False


def test_declara_tools_false_si_ollama_falla(monkeypatch):
    """Un modelo que no se puede consultar no se ofrece: fallar cerrado."""
    _falsear_show(monkeypatch, {})
    assert capacidades.declara_tools("inexistente") is False


def test_declara_tools_tolera_capabilities_ausente(monkeypatch):
    class SinCapacidades:
        pass
    monkeypatch.setattr(capacidades.ollama, "show", lambda m: SinCapacidades())
    assert capacidades.declara_tools("viejo") is False


def test_declara_tools_tolera_capabilities_no_iterable_bool(monkeypatch):
    """capabilities presente pero malformado (bool en vez de lista): fallar cerrado."""
    monkeypatch.setattr(capacidades.ollama, "show", lambda m: _RespuestaFalsa(True))
    assert capacidades.declara_tools("raro") is False


def test_declara_tools_tolera_capabilities_no_iterable_entero(monkeypatch):
    """capabilities presente pero malformado (entero en vez de lista): fallar cerrado."""
    monkeypatch.setattr(capacidades.ollama, "show", lambda m: _RespuestaFalsa(7))
    assert capacidades.declara_tools("raro") is False


def test_declara_tools_false_si_capabilities_es_una_cadena_sin_la_palabra(monkeypatch):
    """Una cadena no es una lista de capacidades: fallar cerrado."""
    monkeypatch.setattr(capacidades.ollama, "show", lambda m: _RespuestaFalsa("sin-tools"))
    assert capacidades.declara_tools("raro") is False


def test_declara_tools_false_si_capabilities_es_la_cadena_tools(monkeypatch):
    """Contraintuitivo a proposito: "tools" (str) no es ["tools"] (list). 'in'
    sobre un str busca subcadena, no elemento, y dejaria pasar cualquier
    modelo cuyos metadatos vinieran malformados como texto en vez de lista.
    """
    monkeypatch.setattr(capacidades.ollama, "show", lambda m: _RespuestaFalsa("tools"))
    assert capacidades.declara_tools("raro") is False


def test_filtrar_conserva_el_orden_y_solo_los_capaces(monkeypatch):
    _falsear_show(monkeypatch, {
        "a": ["completion", "tools"],
        "b": ["completion"],
        "c": ["completion", "tools", "insert"],
    })
    assert capacidades.filtrar_por_tools(["a", "b", "c"]) == ["a", "c"]


def test_filtrar_lista_vacia(monkeypatch):
    _falsear_show(monkeypatch, {})
    assert capacidades.filtrar_por_tools([]) == []


def test_model_manager_filtra_solo_si_se_le_pide(monkeypatch):
    from src.models.model import ModelManager
    _falsear_show(monkeypatch, {"a": ["completion", "tools"], "b": ["completion"]})
    mm = ModelManager()
    monkeypatch.setattr(mm, "_get_ollama_models", lambda: ["a", "b"])
    assert mm.get_available_models("ollama") == ["a", "b"]
    assert mm.get_available_models("ollama", solo_con_tools=True) == ["a"]


def test_model_manager_no_filtra_huggingface_sin_metadatos(monkeypatch):
    """Huggingface no tiene de donde sacar si un modelo declara 'tools':
    solo_con_tools no filtra nada ahi. Distinto de ollama y, desde que
    existe src.models.openrouter, tambien distinto de openrouter -- ver
    test_openrouter.py para ese caso."""
    from src.models.model import ModelManager
    mm = ModelManager()
    monkeypatch.setattr(mm, "_get_hf_models", lambda: ["x/y", "z/w"])
    assert mm.get_available_models("huggingface", solo_con_tools=True) == ["x/y", "z/w"]
