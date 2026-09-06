"""Sonda de tool-calling: comprueba que un modelo emite tool_calls de verdad.

El filtro por capacidad declarada (src/models/capacidades.py) descarta lo
imposible, pero no basta. Medido contra el entorno real de este proyecto:
`qwen2.5-coder:7b` declara la capacidad 'tools' y aun asi devuelve
`'{"name": "...", "arguments": {...}}'` como texto plano en lugar de emitir un
tool_call estructurado, mientras que `llama3.2` si lo emite. Esta sonda hace
una llamada minima antes de que el usuario gaste una conversacion
descubriendolo.
"""
import threading
import time
from dataclasses import dataclass

from langchain_core.tools import tool

import src.config as cfg
from src.services.llm_service import build_chat_model


@dataclass(frozen=True)
class ResultadoSonda:
    """`segundos` mide desde el inicio de `probar_tool_calling`: si no se
    inyecta `modelo`, incluye tanto la construccion del modelo
    (`build_chat_model`) como la inferencia, no solo esta ultima. Con Ollama
    la construccion es barata y el numero lo domina la inferencia; con
    proveedores que cargan pesos locales (p.ej. `huggingface` con un
    `.gguf`) la construccion puede dominar el tiempo total y el numero
    reportado no es comparable entre proveedores sin ese matiz.

    `se_ejecuto` distingue las dos causas de `soporta=False` que el resto
    de este dataclass no puede separar por si solo: True si la llamada al
    modelo se hizo y respondio (soporta puede seguir siendo False porque
    no emitio un tool_call), False si la sonda ni siquiera pudo hacer la
    llamada (excepcion de red, timeout, proveedor mal configurado). Un
    llamador no debe presentar "este modelo no sabe usar herramientas" en
    el segundo caso: no se llego a comprobar nada sobre el modelo."""
    soporta: bool
    detalle: str
    segundos: float
    se_ejecuto: bool


@tool
def _sonda_eco(valor: str) -> str:
    """Devuelve el valor recibido. Herramienta minima, solo para la sonda."""
    return valor


def _nombre_de_la_llamada(llamada) -> str:
    """Extrae el nombre de una tool_call de forma tolerante.

    `tool_calls[0]` deberia ser un dict con clave 'name' (el contrato
    `ToolCall` de LangChain), pero esta funcion no confia en que todo
    modelo lo respete: una forma inesperada debe describirse, no reventar
    la sonda con un KeyError o TypeError.
    """
    if isinstance(llamada, dict) and "name" in llamada:
        return str(llamada["name"])
    return f"(forma inesperada de tool_call: {llamada!r})"


def probar_tool_calling(
    provider: str, model_name: str, modelo=None, timeout: float = None
) -> ResultadoSonda:
    """Pide al modelo que llame a una herramienta trivial y comprueba si lo hace.

    Es una heuristica de una sola llamada, no una garantia. Que la sonda
    pase demuestra que el modelo PUEDE emitir un tool_call estructurado ante
    un encargo trivial y explicito, no que lo haga de forma fiable a lo
    largo de una conversacion real, con varias herramientas disponibles o
    bajo un system prompt cargado. Que la sonda falle tampoco prueba
    necesariamente una incapacidad del modelo para usar herramientas: una
    excepcion de red, un timeout o un proveedor mal configurado producen el
    mismo `soporta=False` que una negativa real a emitir un tool_call
    estructurado (el campo `detalle` es lo que permite distinguirlos).

    modelo: doble inyectable para los tests. Si se omite, se construye el real.

    timeout: limite en segundos para la llamada real al modelo (por defecto
    cfg.AGENT_TOOL_TIMEOUT). ChatOllama no expone un parametro de timeout
    propio, asi que la llamada (construccion del modelo incluida cuando no
    se inyecta `modelo`) corre en un hilo aparte y esta funcion solo espera
    hasta `timeout`. IMPORTANTE -- esto acota cuanto tarda ESTA FUNCION en
    devolver el control, no la llamada de red en si: Python no tiene forma
    de matar un hilo en marcha, asi que si se agota el plazo la peticion al
    modelo puede seguir en curso en segundo plano, sin que nadie llegue a
    leer su resultado. Es preferible a un spinner que gira para siempre en
    la UI, pero no es una garantia de que no quede nada corriendo -- el
    hilo se lanza como daemon precisamente para que, aunque quede colgado,
    no le impida salir al proceso.
    """
    if timeout is None:
        timeout = cfg.AGENT_TOOL_TIMEOUT
    inicio = time.time()
    resultado_hilo: dict = {}

    def _llamar():
        try:
            m = modelo
            if m is None:
                m = build_chat_model(provider, model_name, temperature=0.0)
            resultado_hilo["respuesta"] = m.bind_tools([_sonda_eco]).invoke(
                "Llama a la herramienta _sonda_eco con valor='ok'."
            )
        except Exception as e:  # noqa: BLE001 -- se reporta via resultado_hilo, no se pierde
            resultado_hilo["excepcion"] = e

    hilo = threading.Thread(target=_llamar, daemon=True)
    hilo.start()
    hilo.join(timeout=timeout)

    if hilo.is_alive():
        return ResultadoSonda(
            soporta=False,
            detalle=(
                f"La sonda no respondio dentro de los {timeout}s de plazo. "
                "Ollama puede estar ocupado o bloqueado; la peticion podria "
                "seguir en marcha en segundo plano (no se puede cancelar un "
                "hilo ya lanzado), pero esta comprobacion ya no espera mas."
            ),
            segundos=time.time() - inicio,
            se_ejecuto=False,
        )

    if "excepcion" in resultado_hilo:
        e = resultado_hilo["excepcion"]
        return ResultadoSonda(
            soporta=False,
            detalle=f"La sonda no pudo ejecutarse: {type(e).__name__}: {e}",
            segundos=time.time() - inicio,
            se_ejecuto=False,
        )

    respuesta = resultado_hilo["respuesta"]
    segundos = time.time() - inicio
    llamadas = getattr(respuesta, "tool_calls", None)
    # Se valida el continente (lista/tupla) ademas del contenido (el primer
    # elemento, ver _nombre_de_la_llamada): un dict u otro objeto truthy en
    # tool_calls es indexable por clave, no por posicion, y `llamadas[0]`
    # sobre el reventaria. Es la tercera vez en este plan que una forma no
    # prevista se cuela por dar por buena la forma esperada sin comprobarla.
    if isinstance(llamadas, (list, tuple)) and llamadas:
        nombre = _nombre_de_la_llamada(llamadas[0])
        return ResultadoSonda(
            soporta=True,
            detalle=f"Emitio un tool_call a '{nombre}'.",
            segundos=segundos,
            se_ejecuto=True,
        )

    if llamadas:
        return ResultadoSonda(
            soporta=False,
            detalle=(
                "El atributo tool_calls vino con una forma inesperada "
                f"(no es una lista ni una tupla): {llamadas!r}"
            ),
            segundos=segundos,
            se_ejecuto=True,
        )

    contenido = str(getattr(respuesta, "content", ""))[:200]
    return ResultadoSonda(
        soporta=False,
        detalle=(
            "No emitio un tool_call estructurado. Devolvio texto: "
            f"{contenido!r}"
        ),
        segundos=segundos,
        se_ejecuto=True,
    )
