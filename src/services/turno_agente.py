"""Interpretacion de los pasos que emite el agente durante un turno.

Este modulo no importa Streamlit a proposito: es la parte del turno que se
puede probar sin levantar la UI (ver tests/unit/test_capas.py, que lo vigila).
La pestaña "Agente" de main.py se limita a cablear el generador del agente por
un lado y los widgets por el otro.
"""
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable
import time


@dataclass(frozen=True)
class LlamadaTool:
    """Una herramienta invocada y su resultado, ya emparejados.

    El modelo anuncia la llamada en un mensaje y la respuesta llega en otro
    posterior; esta clase es el par ya cerrado, listo para persistir o pintar.
    """
    nombre: str
    entrada: dict
    salida: str


@dataclass
class ResultadoTurno:
    """Todo lo que un turno del agente produjo, sin efectos secundarios."""
    respuesta: str = ""
    llamadas: list[LlamadaTool] = field(default_factory=list)
    propuesta_codigo: str | None = None
    propuesta_nota: dict | None = None
    agotado: bool = False


def _sin_efecto(_: Any) -> None:
    """Destino por defecto de los avisos: no hacer nada (lo que quiere un test)."""


def procesar_pasos(
    pasos: Iterable[dict],
    *,
    timeout: float,
    max_chars: int,
    al_evento: Callable[[str], None] = _sin_efecto,
    al_registro: Callable[[LlamadaTool], None] = _sin_efecto,
    reloj: Callable[[], float] = time.monotonic,
) -> ResultadoTurno:
    """Consume el stream del agente y devuelve lo que el turno produjo.

    `al_evento` recibe las lineas de progreso ("Llamando a X...") para que la UI
    las pinte en vivo. `al_registro` recibe cada llamada en cuanto se cierra,
    para persistirla sin esperar al final del turno. `reloj` se inyecta para
    poder agotar el timeout en un test sin esperarlo de verdad.

    Se usa time.monotonic y no time.time porque este reloj mide una duracion:
    time.time puede saltar hacia atras con una correccion NTP a mitad de turno,
    lo que abortaria un turno sano o dejaria correr indefinidamente uno atascado.
    """
    resultado = ResultadoTurno()
    # id de llamada -> {nombre, entrada}: la anuncia un AIMessage y la cierra el
    # ToolMessage que llega despues, que solo trae el id para reencontrarla.
    pendientes: dict[Any, dict] = {}
    inicio = reloj()

    for paso in pasos:
        if reloj() - inicio > timeout:
            resultado.agotado = True
            al_evento(f"⏱️ Timeout de ejecución ({timeout}s) alcanzado, deteniendo.")
            break

        ultimo = paso["messages"][-1]
        tipo = type(ultimo).__name__

        if tipo == "AIMessage" and getattr(ultimo, "tool_calls", None):
            for llamada in ultimo.tool_calls:
                al_evento(f"🔧 Llamando a `{llamada['name']}`...")
                pendientes[llamada["id"]] = {
                    "nombre": llamada["name"],
                    "entrada": llamada["args"],
                }
                if llamada["name"] == "propose_python_code":
                    resultado.propuesta_codigo = llamada["args"].get("code", "")
                if llamada["name"] == "guardar_nota":
                    resultado.propuesta_nota = {
                        "titulo": llamada["args"].get("titulo", ""),
                        "contenido": llamada["args"].get("contenido", ""),
                    }
        elif tipo == "ToolMessage":
            al_evento(f"📄 Resultado de `{ultimo.name}` recibido.")
            # Si el id no cuadra (o no viene), el nombre del propio ToolMessage
            # es mejor que perder el registro: se pierde la entrada, no el paso.
            info = pendientes.pop(
                getattr(ultimo, "tool_call_id", None),
                {"nombre": ultimo.name, "entrada": {}},
            )
            registro = LlamadaTool(
                nombre=info["nombre"],
                entrada=info["entrada"],
                salida=str(ultimo.content)[:max_chars],
            )
            resultado.llamadas.append(registro)
            al_registro(registro)
        elif tipo == "AIMessage":
            # Un AIMessage sin tool_calls es la respuesta final del turno.
            resultado.respuesta = ultimo.content or ""

    if resultado.agotado and not resultado.respuesta:
        resultado.respuesta = (
            f"⏱️ Se alcanzó el timeout de ejecución ({timeout}s) "
            "antes de obtener una respuesta final."
        )
    return resultado
