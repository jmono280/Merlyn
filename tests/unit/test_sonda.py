"""Sonda de tool-calling. No habla con Ollama: se inyecta un modelo doble."""
import time

from src.services.sonda import ResultadoSonda, probar_tool_calling


class _RespuestaConToolCall:
    tool_calls = [{"name": "_sonda_eco", "args": {"valor": "ok"}, "id": "1"}]
    content = ""


class _RespuestaSinToolCall:
    tool_calls = []
    content = '{"name": "_sonda_eco", "arguments": {"valor": "ok"}}'


class _RespuestaConToolCallMalformado:
    """tool_calls no vacio pero sin la clave 'name' -- forma inesperada,
    ajena al contrato ToolCall de LangChain, pero que un modelo real
    podria devolver."""
    tool_calls = [{"args": {"valor": "ok"}, "id": "1"}]
    content = ""


class _RespuestaConToolCallsComoDict:
    """tool_calls es un dict, no una lista/tupla -- el continente en si
    viene con una forma inesperada, no solo su primer elemento."""
    tool_calls = {"name": "_sonda_eco"}
    content = ""


class _ModeloDoble:
    """Imita lo justo de un BaseChatModel: bind_tools() e invoke()."""
    def __init__(self, respuesta=None, excepcion=None):
        self._respuesta = respuesta
        self._excepcion = excepcion
        self.herramientas_recibidas = None

    def bind_tools(self, herramientas):
        self.herramientas_recibidas = herramientas
        return self

    def invoke(self, _mensaje):
        if self._excepcion:
            raise self._excepcion
        return self._respuesta


def test_soporta_cuando_llega_un_tool_call_estructurado():
    r = probar_tool_calling("ollama", "da-igual", modelo=_ModeloDoble(_RespuestaConToolCall()))
    assert r.soporta is True
    assert "_sonda_eco" in r.detalle


def test_no_soporta_cuando_devuelve_el_json_como_texto():
    """El fallo real de qwen2.5-coder: JSON plano en vez de tool_call."""
    r = probar_tool_calling("ollama", "da-igual", modelo=_ModeloDoble(_RespuestaSinToolCall()))
    assert r.soporta is False
    assert "_sonda_eco" in r.detalle  # el detalle muestra lo que devolvio


def test_no_soporta_si_la_llamada_revienta():
    doble = _ModeloDoble(excepcion=RuntimeError("conexion rechazada"))
    r = probar_tool_calling("ollama", "da-igual", modelo=doble)
    assert r.soporta is False
    assert "conexion rechazada" in r.detalle


def test_no_revienta_si_el_tool_call_no_trae_name():
    """Un tool_calls no vacio cuyo primer elemento no tiene 'name' no debe
    lanzar KeyError/TypeError: debe degradar a un detalle descrito."""
    r = probar_tool_calling(
        "ollama", "da-igual", modelo=_ModeloDoble(_RespuestaConToolCallMalformado())
    )
    assert r.soporta is True
    assert isinstance(r.detalle, str) and r.detalle


def test_no_soporta_si_tool_calls_no_es_una_lista_ni_tupla():
    """El continente importa tanto como el elemento: un tool_calls truthy
    que no es lista/tupla (p.ej. un dict) no es indexable por posicion y no
    debe tratarse como si trajera un tool_call real."""
    r = probar_tool_calling(
        "ollama", "da-igual", modelo=_ModeloDoble(_RespuestaConToolCallsComoDict())
    )
    assert r.soporta is False
    assert "tool_calls" in r.detalle


def test_la_sonda_vincula_exactamente_una_herramienta():
    doble = _ModeloDoble(_RespuestaConToolCall())
    probar_tool_calling("ollama", "da-igual", modelo=doble)
    assert len(doble.herramientas_recibidas) == 1


def test_mide_el_tiempo_empleado():
    r = probar_tool_calling("ollama", "da-igual", modelo=_ModeloDoble(_RespuestaConToolCall()))
    assert r.segundos >= 0.0


def test_el_resultado_es_inmutable():
    import dataclasses
    import pytest
    r = ResultadoSonda(True, "x", 1.0, True)
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.soporta = False


def test_se_ejecuto_es_true_cuando_el_modelo_respondio_sin_tool_call():
    """soporta=False por texto plano (qwen2.5-coder) es un resultado real
    de la sonda, no un fallo en ejecutarla: se_ejecuto debe ser True para
    que el llamador no confunda "no sabe usar herramientas" con "no se
    pudo comprobar"."""
    r = probar_tool_calling("ollama", "da-igual", modelo=_ModeloDoble(_RespuestaSinToolCall()))
    assert r.soporta is False
    assert r.se_ejecuto is True


def test_se_ejecuto_es_false_cuando_la_llamada_revienta():
    """Una excepcion de red/timeout/config impide que la sonda compruebe
    nada sobre el modelo: se_ejecuto debe ser False para que el llamador
    no le achaque al modelo una incapacidad que no se llego a observar."""
    doble = _ModeloDoble(excepcion=RuntimeError("conexion rechazada"))
    r = probar_tool_calling("ollama", "da-igual", modelo=doble)
    assert r.soporta is False
    assert r.se_ejecuto is False


def test_se_ejecuto_es_true_cuando_hay_tool_call_estructurado():
    r = probar_tool_calling("ollama", "da-igual", modelo=_ModeloDoble(_RespuestaConToolCall()))
    assert r.se_ejecuto is True


def test_se_ejecuto_es_true_cuando_tool_calls_tiene_forma_inesperada():
    r = probar_tool_calling(
        "ollama", "da-igual", modelo=_ModeloDoble(_RespuestaConToolCallsComoDict())
    )
    assert r.se_ejecuto is True


# ── Timeout propio de la sonda ──────────────────────────────────────────────
# ChatOllama no admite un timeout propio: un Ollama ocupado o bloqueado
# dejaba la llamada de la sonda (y con ella el spinner "Comprobando que el
# modelo usa herramientas...") girando para siempre. La sonda ahora acota
# cuanto tarda ELLA en devolver el control corriendo la llamada en un hilo
# daemon con plazo; no puede cancelar la llamada de red en si (Python no
# mata hilos), solo dejar de esperarla.


class _ModeloLento:
    """Simula un modelo cuya llamada real tarda mas que el plazo de la
    sonda -- el caso de un Ollama ocupado o bloqueado que nunca responde."""

    def __init__(self, segundos):
        self._segundos = segundos

    def bind_tools(self, herramientas):
        return self

    def invoke(self, _mensaje):
        time.sleep(self._segundos)
        return _RespuestaConToolCall()


def test_si_se_agota_el_plazo_no_soporta_y_no_se_ejecuto():
    """Cumplido el plazo, la sonda debe devolver el control con un
    detalle legible -- nunca colgarse ni fingir que el modelo fallo la
    comprobacion de verdad (se_ejecuto=False: no se llego a observar nada)."""
    r = probar_tool_calling(
        "ollama", "da-igual", modelo=_ModeloLento(2.0), timeout=0.05
    )
    assert r.soporta is False
    assert r.se_ejecuto is False
    assert "0.05" in r.detalle


def test_una_sonda_normal_no_se_ve_afectada_por_el_plazo():
    """Con un modelo que responde rapido, pasar un `timeout` explicito no
    debe cambiar el resultado de siempre."""
    r = probar_tool_calling(
        "ollama", "da-igual", modelo=_ModeloDoble(_RespuestaConToolCall()), timeout=5.0
    )
    assert r.soporta is True
    assert r.se_ejecuto is True
