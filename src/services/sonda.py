"""Sonda de tool-calling: comprueba que un modelo emite tool_calls de verdad.

El filtro por capacidad declarada (src/models/capacidades.py) descarta lo
imposible, pero no basta. Medido contra el entorno real de este proyecto:
`qwen2.5-coder:7b` declara la capacidad 'tools' y aun asi devuelve
`'{"name": "...", "arguments": {...}}'` como texto plano en lugar de emitir un
tool_call estructurado, mientras que `llama3.2` si lo emite. Esta sonda hace
una llamada minima antes de que el usuario gaste una conversacion
descubriendolo.
"""
import time
from dataclasses import dataclass

from langchain_core.tools import tool

from src.services.llm_service import build_chat_model


@dataclass(frozen=True)
class ResultadoSonda:
    soporta: bool
    detalle: str
    segundos: float


@tool
def _sonda_eco(valor: str) -> str:
    """Devuelve el valor recibido. Herramienta minima, solo para la sonda."""
    return valor


def probar_tool_calling(provider: str, model_name: str, modelo=None) -> ResultadoSonda:
    """Pide al modelo que llame a una herramienta trivial y comprueba si lo hace.

    modelo: doble inyectable para los tests. Si se omite, se construye el real.
    """
    inicio = time.time()
    try:
        if modelo is None:
            modelo = build_chat_model(provider, model_name, temperature=0.0)
        respuesta = modelo.bind_tools([_sonda_eco]).invoke(
            "Llama a la herramienta _sonda_eco con valor='ok'."
        )
    except Exception as e:
        return ResultadoSonda(
            soporta=False,
            detalle=f"La sonda no pudo ejecutarse: {type(e).__name__}: {e}",
            segundos=time.time() - inicio,
        )

    segundos = time.time() - inicio
    llamadas = getattr(respuesta, "tool_calls", None)
    if llamadas:
        return ResultadoSonda(
            soporta=True,
            detalle=f"Emitio un tool_call a '{llamadas[0]['name']}'.",
            segundos=segundos,
        )

    contenido = str(getattr(respuesta, "content", ""))[:200]
    return ResultadoSonda(
        soporta=False,
        detalle=(
            "No emitio un tool_call estructurado. Devolvio texto: "
            f"{contenido!r}"
        ),
        segundos=segundos,
    )
