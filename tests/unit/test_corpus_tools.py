"""listar_documentos y buscar_en_historial: dos tools de solo lectura sobre
lo que el usuario ya tiene (indice RAG + historial de chat), no sobre la
red. Van en src/tools/corpus_tools.py, separado de web_tools.py por el mismo
motivo que separa system_tools.py: no salen a internet.

Los managers de Chroma se falsean (mismo patron que test_estado_vacio.py /
test_agent_rag_tool.py): no se toca chroma_db real. HistoryManager si se usa
real, pero siempre contra tmp_path.
"""
from src.services.history_db import HistoryManager
from src.tools.corpus_tools import build_list_documents_tool, build_search_history_tool


class _ManagerFalso:
    def __init__(self, sources, count):
        self._sources = sources
        self._count = count

    def get_unique_sources(self):
        return self._sources

    def count_documents(self):
        return self._count


class _ManagerQueFalla:
    def get_unique_sources(self):
        raise RuntimeError("no se pudo conectar a la coleccion")

    def count_documents(self):
        raise RuntimeError("no se pudo conectar a la coleccion")


# ─── listar_documentos ──────────────────────────────────────────────────────


def test_lista_ambos_corpus_con_contenido():
    managers = {
        "notas": _ManagerFalso(
            ["/home/user/Documents/Merlyn/documents/CV.pdf",
             "/home/user/Documents/Merlyn/documents/tesis.pdf"],
            count=42,
        ),
        "codigo": _ManagerFalso(["/home/user/proyecto/main.py"], count=10),
    }
    tool_fn = build_list_documents_tool(managers)

    resultado = tool_fn.invoke({})

    assert "notas" in resultado
    assert "codigo" in resultado
    assert "CV.pdf" in resultado
    assert "tesis.pdf" in resultado
    assert "main.py" in resultado
    assert "42" in resultado
    assert "10" in resultado


def test_corpus_vacio_se_declara_explicitamente():
    managers = {
        "notas": _ManagerFalso(["/x/doc.pdf"], count=5),
        "codigo": _ManagerFalso([], count=0),
    }
    tool_fn = build_list_documents_tool(managers)

    resultado = tool_fn.invoke({})

    assert "codigo" in resultado
    assert "sin documentos" in resultado


def test_muestra_solo_el_nombre_de_archivo_no_la_ruta_absoluta():
    managers = {
        "notas": _ManagerFalso(
            ["/home/gutidev/Documents/Dev/Merlyn_2.0.1/documents/CV_ESP_2025.pdf"],
            count=3,
        ),
    }
    tool_fn = build_list_documents_tool(managers)

    resultado = tool_fn.invoke({})

    assert "CV_ESP_2025.pdf" in resultado
    assert "/home/gutidev" not in resultado
    assert "Merlyn_2.0.1" not in resultado


def test_fallo_al_consultar_un_corpus_degrada_a_mensaje_sin_lanzar():
    managers = {
        "notas": _ManagerFalso(["/x/doc.pdf"], count=1),
        "codigo": _ManagerQueFalla(),
    }
    tool_fn = build_list_documents_tool(managers)

    resultado = tool_fn.invoke({})

    assert isinstance(resultado, str)
    assert "doc.pdf" in resultado  # notas se reporta igualmente
    assert "codigo" in resultado
    assert "error" in resultado.lower()


def test_ningun_corpus_configurado_no_lanza():
    tool_fn = build_list_documents_tool({})

    resultado = tool_fn.invoke({})

    assert isinstance(resultado, str)


# ─── buscar_en_historial ────────────────────────────────────────────────────


def _historial(tmp_path):
    return HistoryManager(db_path=str(tmp_path / "chat_history.db"))


def test_encuentra_coincidencia_en_conversacion_de_chat(tmp_path):
    hm = _historial(tmp_path)
    conv_id = hm.create_conversation("Vacaciones", kind="chat")
    hm.save_message(conv_id, "user", "reservamos el vuelo a Lisboa el jueves")
    tool_fn = build_search_history_tool(hm)

    resultado = tool_fn.invoke({"texto": "Lisboa"})

    assert "Lisboa" in resultado
    assert "Vacaciones" in resultado


def test_no_encuentra_lo_que_solo_esta_en_conversacion_del_agente(tmp_path):
    hm = _historial(tmp_path)
    conv_agente = hm.create_conversation("🤖 Agente", kind="agent")
    hm.save_message(conv_agente, "assistant", "El puerto configurado es el 8080.")
    tool_fn = build_search_history_tool(hm)

    resultado = tool_fn.invoke({"texto": "8080"})

    assert "El puerto configurado" not in resultado
    assert "🤖 Agente" not in resultado
    assert "No se encontr" in resultado


def test_sin_coincidencias_da_mensaje_legible_no_string_vacio(tmp_path):
    hm = _historial(tmp_path)
    conv_id = hm.create_conversation("Charla", kind="chat")
    hm.save_message(conv_id, "user", "hola")
    tool_fn = build_search_history_tool(hm)

    resultado = tool_fn.invoke({"texto": "algo_que_no_existe_jamas"})

    assert resultado != ""
    assert isinstance(resultado, str)
    assert len(resultado) > 0


def test_termino_con_caracteres_especiales_sql_no_lanza(tmp_path):
    hm = _historial(tmp_path)
    conv_id = hm.create_conversation("Charla", kind="chat")
    hm.save_message(conv_id, "user", "100% seguro, variable_x = 1, dijo 'ok'")
    tool_fn = build_search_history_tool(hm)

    # Ninguna de estas debe lanzar, y deben tratarse como texto literal.
    r1 = tool_fn.invoke({"texto": "100%"})
    r2 = tool_fn.invoke({"texto": "variable_x"})
    r3 = tool_fn.invoke({"texto": "dijo 'ok'"})

    assert "100%" in r1
    assert "variable_x" in r2
    assert "ok" in r3


def test_fallo_del_history_manager_degrada_a_mensaje_sin_lanzar():
    class _HistoryManagerQueFalla:
        def search_messages(self, texto, kind="chat"):
            raise RuntimeError("base de datos bloqueada")

    tool_fn = build_search_history_tool(_HistoryManagerQueFalla())

    resultado = tool_fn.invoke({"texto": "cualquier cosa"})

    assert isinstance(resultado, str)
    assert "error" in resultado.lower()
