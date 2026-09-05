"""HistoryManager.search_messages: busqueda de texto en mensajes de
conversaciones de chat (nunca del agente).

El motivo de excluir kind='agent' no es cosmetico: si el agente afirmo algo
erroneo en una conversacion suya, esa afirmacion queda guardada. Si
search_messages no filtrara por kind, una busqueda futura del propio agente
encontraria su propio error y lo trataria como un hecho establecido. Por eso
el test mas importante de este fichero es el que verifica que una
conversacion kind='agent' es invisible a la busqueda.

Todos los tests usan tmp_path: nunca la base de datos real del usuario.
"""
from src.services.history_db import HistoryManager


def _historial(tmp_path):
    return HistoryManager(db_path=str(tmp_path / "chat_history.db"))


def test_encuentra_coincidencia_en_una_conversacion_de_chat(tmp_path):
    hm = _historial(tmp_path)
    conv_id = hm.create_conversation("Vacaciones", kind="chat")
    hm.save_message(conv_id, "user", "¿Cuando reservamos el vuelo a Lisboa?")

    resultados = hm.search_messages("Lisboa")

    assert len(resultados) == 1
    assert resultados[0]["conversation_title"] == "Vacaciones"
    assert "Lisboa" in resultados[0]["content"]


def test_no_encuentra_lo_que_solo_existe_en_una_conversacion_del_agente(tmp_path):
    """El test que sostiene el requisito: kind='agent' debe ser invisible."""
    hm = _historial(tmp_path)
    conv_agente = hm.create_conversation("🤖 Agente", kind="agent")
    hm.save_message(conv_agente, "assistant", "El servidor usa PostgreSQL 12.")

    resultados = hm.search_messages("PostgreSQL")

    assert resultados == []


def test_conversacion_de_chat_y_de_agente_misma_palabra_solo_devuelve_la_de_chat(tmp_path):
    hm = _historial(tmp_path)
    conv_chat = hm.create_conversation("Chat normal", kind="chat")
    conv_agente = hm.create_conversation("🤖 Agente", kind="agent")
    hm.save_message(conv_chat, "user", "hablamos de dragones ayer")
    hm.save_message(conv_agente, "assistant", "hablamos de dragones tambien aqui")

    resultados = hm.search_messages("dragones")

    assert len(resultados) == 1
    assert resultados[0]["conversation_title"] == "Chat normal"


def test_sin_coincidencias_devuelve_lista_vacia(tmp_path):
    hm = _historial(tmp_path)
    conv_id = hm.create_conversation("Charla", kind="chat")
    hm.save_message(conv_id, "user", "hola que tal")

    resultados = hm.search_messages("inexistente_de_verdad")

    assert resultados == []


def test_porcentaje_en_el_texto_buscado_no_actua_como_comodin(tmp_path):
    """LIKE trata '%' como comodin salvo que se escape. Si search_messages no
    lo escapa, buscar '50%' encontraria cualquier mensaje (comodin abierto),
    no solo los que contienen el caracter literal '%'."""
    hm = _historial(tmp_path)
    conv_id = hm.create_conversation("Charla", kind="chat")
    hm.save_message(conv_id, "user", "el descuento es del 50%")
    hm.save_message(conv_id, "user", "esto no tiene nada que ver")

    resultados = hm.search_messages("50%")

    assert len(resultados) == 1
    assert "50%" in resultados[0]["content"]


def test_guion_bajo_en_el_texto_buscado_no_actua_como_comodin(tmp_path):
    """'_' en LIKE significa "un caracter cualquiera" salvo que se escape."""
    hm = _historial(tmp_path)
    conv_id = hm.create_conversation("Charla", kind="chat")
    hm.save_message(conv_id, "user", "el archivo se llama mi_variable.py")
    hm.save_message(conv_id, "user", "el archivo se llama miXvariable.py")

    resultados = hm.search_messages("mi_variable")

    assert len(resultados) == 1
    assert "mi_variable.py" in resultados[0]["content"]


def test_comilla_simple_en_el_texto_buscado_no_rompe_la_consulta(tmp_path):
    """Si el texto se interpolase directamente en el SQL en vez de ir como
    parametro ligado, una comilla simple romperia la consulta o abriria la
    puerta a inyeccion. Con parametros ligados debe buscarse como literal."""
    hm = _historial(tmp_path)
    conv_id = hm.create_conversation("Charla", kind="chat")
    hm.save_message(conv_id, "user", "dijo: no es lo que parece'; DROP TABLE messages;--")

    resultados = hm.search_messages("parece'; DROP TABLE")

    assert len(resultados) == 1
    # La tabla debe seguir intacta: una segunda busqueda no debe fallar.
    otra_vez = hm.search_messages("dijo")
    assert len(otra_vez) == 1


def test_respeta_el_limite_de_resultados(tmp_path):
    hm = _historial(tmp_path)
    conv_id = hm.create_conversation("Charla", kind="chat")
    for i in range(5):
        hm.save_message(conv_id, "user", f"mensaje repetido numero {i}")

    resultados = hm.search_messages("mensaje repetido", limit=2)

    assert len(resultados) == 2
