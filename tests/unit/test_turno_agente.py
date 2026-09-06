"""El bucle que interpreta los pasos del agente.

Antes de existir src/services/turno_agente.py esto vivia dentro de un
`with st.status(...)` en main.py y no habia forma de probarlo: los fallos de
aqui (perder un paso de herramienta, confundir una propuesta con la respuesta
final, un timeout que no corta) llegaban a la UI sin que nada los detuviera.
"""
import pytest

from src.services.turno_agente import LlamadaTool, procesar_pasos
from src.ui.agente import avisos_de_herramientas


class AIMessage:
    """Doble del mensaje de LangChain: procesar_pasos mira type(x).__name__."""

    def __init__(self, content="", tool_calls=None):
        self.content = content
        self.tool_calls = tool_calls or []


class ToolMessage:
    def __init__(self, name, content, tool_call_id=None):
        self.name = name
        self.content = content
        self.tool_call_id = tool_call_id


def pasos(*mensajes):
    """El agente emite el estado completo en cada paso; solo cuenta el ultimo."""
    return [{"messages": [m]} for m in mensajes]


def procesar(*mensajes, **kwargs):
    kwargs.setdefault("timeout", 120)
    kwargs.setdefault("max_chars", 8000)
    return procesar_pasos(pasos(*mensajes), **kwargs)


def test_la_propuesta_de_codigo_no_se_confunde_con_la_respuesta_final():
    """El codigo propuesto va a su campo; el texto del modelo, a respuesta.

    Si se cruzaran, main.py pintaria el codigo como respuesta y no abriria el
    dialogo de confirmacion: se ejecutaria sin querer o no se ejecutaria nunca.
    """
    turno = procesar(
        AIMessage(
            content="Voy a calcularlo.",
            tool_calls=[{
                "id": "c1",
                "name": "propose_python_code",
                "args": {"code": "print(2 + 2)"},
            }],
        ),
        ToolMessage("propose_python_code", "propuesta registrada", "c1"),
        AIMessage(content="Aqui tienes el resultado."),
    )
    assert turno.propuesta_codigo == "print(2 + 2)"
    assert turno.respuesta == "Aqui tienes el resultado."
    assert turno.propuesta_nota is None


def test_la_propuesta_de_nota_conserva_titulo_y_contenido():
    turno = procesar(
        AIMessage(tool_calls=[{
            "id": "n1",
            "name": "guardar_nota",
            "args": {"titulo": "Vulkan", "contenido": "Detecta la 760M."},
        }]),
    )
    assert turno.propuesta_nota == {"titulo": "Vulkan", "contenido": "Detecta la 760M."}


def test_un_tool_message_sin_id_correlativo_no_pierde_el_registro():
    """Si el id no cuadra, se conserva el paso con el nombre del ToolMessage.

    Perder el registro dejaria un hueco en el historial: el usuario veria la
    respuesta sin el paso que la sustenta.
    """
    turno = procesar(
        AIMessage(tool_calls=[{"id": "esperado", "name": "rag", "args": {"q": "x"}}]),
        ToolMessage("rag", "tres fragmentos", tool_call_id="otro-distinto"),
    )
    assert len(turno.llamadas) == 1
    assert turno.llamadas[0] == LlamadaTool(nombre="rag", entrada={}, salida="tres fragmentos")


def test_el_registro_empareja_la_entrada_de_la_llamada_con_su_salida():
    turno = procesar(
        AIMessage(tool_calls=[{"id": "a", "name": "rag", "args": {"query": "vulkan"}}]),
        ToolMessage("rag", "resultado", "a"),
    )
    assert turno.llamadas == [
        LlamadaTool(nombre="rag", entrada={"query": "vulkan"}, salida="resultado")
    ]


def test_la_salida_de_una_herramienta_se_recorta_a_max_chars():
    turno = procesar(
        AIMessage(tool_calls=[{"id": "a", "name": "web_fetch", "args": {}}]),
        ToolMessage("web_fetch", "x" * 5000, "a"),
        max_chars=100,
    )
    assert len(turno.llamadas[0].salida) == 100


def test_el_timeout_corta_el_bucle_y_deja_constancia():
    """Con un reloj falso: la prueba no espera los 120s de verdad."""
    tics = iter([0, 1, 999])  # inicio, primer paso dentro, segundo ya fuera
    consumidos = []

    def generador():
        for m in (AIMessage(content="parcial"), AIMessage(content="tardio")):
            consumidos.append(m.content)
            yield {"messages": [m]}

    turno = procesar_pasos(
        generador(), timeout=10, max_chars=8000, reloj=lambda: next(tics)
    )
    assert turno.agotado is True
    assert consumidos == ["parcial", "tardio"]  # el segundo se lee pero no se procesa
    assert turno.respuesta == "parcial"  # lo ya obtenido no se tira


def test_un_timeout_sin_respuesta_alguna_lo_explica_al_usuario():
    tics = iter([0, 999])
    turno = procesar_pasos(
        ({"messages": [AIMessage(content="tardio")]} for _ in range(1)),
        timeout=10,
        max_chars=8000,
        reloj=lambda: next(tics),
    )
    assert turno.agotado is True
    assert "timeout" in turno.respuesta.lower()


def test_los_eventos_describen_cada_llamada_y_cada_resultado():
    vistos = []
    procesar(
        AIMessage(tool_calls=[{"id": "a", "name": "rag", "args": {}}]),
        ToolMessage("rag", "ok", "a"),
        al_evento=vistos.append,
    )
    assert any("rag" in e and "Llamando" in e for e in vistos)
    assert any("rag" in e and "Resultado" in e for e in vistos)


def test_cada_llamada_se_persiste_en_cuanto_se_cierra():
    """al_registro es lo que main.py usa para guardar el paso sin esperar
    al final del turno; si dejara de dispararse, un turno interrumpido
    perderia su traza."""
    guardados = []
    procesar(
        AIMessage(tool_calls=[{"id": "a", "name": "rag", "args": {}}]),
        ToolMessage("rag", "ok", "a"),
        al_registro=guardados.append,
    )
    assert [r.nombre for r in guardados] == ["rag"]


def test_un_turno_sin_herramientas_solo_trae_la_respuesta():
    turno = procesar(AIMessage(content="No hace falta buscar nada."))
    assert turno.respuesta == "No hace falta buscar nada."
    assert turno.llamadas == []
    assert turno.agotado is False


@pytest.mark.parametrize(
    "seleccionadas, raiz, esperado",
    [
        (["leer_fichero"], "", ["warning"]),
        (["leer_fichero"], "/home/user/docs", []),
        (["rag", "web_search"], "", []),
        (["code_exec"], "", ["warning"]),
        (["guardar_nota"], "", ["caption"]),
    ],
)
def test_los_avisos_dependen_de_la_seleccion_y_de_la_raiz(seleccionadas, raiz, esperado):
    """El caso que se rompe en silencio: leer_fichero sin AGENT_FILES_ROOT.

    La herramienta no se activa, y sin este aviso el usuario la ve marcada en
    la lista y cree que la tiene.
    """
    assert [nivel for nivel, _ in avisos_de_herramientas(seleccionadas, raiz)] == esperado


def test_el_aviso_de_leer_fichero_nombra_la_variable_que_hay_que_configurar():
    (_, texto), = avisos_de_herramientas(["leer_fichero"], "")
    assert "AGENT_FILES_ROOT" in texto
