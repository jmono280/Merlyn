"""Tools de agente que consultan lo que el usuario ya tiene guardado
localmente (indice RAG en Chroma, historial de chat en SQLite), no la red.
Van separadas de web_tools.py por eso: web_tools sale a internet, estas no
-- mismo motivo que mantiene system_tools.py aparte."""
import os
import time

from langchain_core.tools import tool
import src.config as cfg


def _truncate(text: str) -> str:
    if len(text) > cfg.AGENT_MAX_OUTPUT_CHARS:
        return text[: cfg.AGENT_MAX_OUTPUT_CHARS] + "\n[...contenido truncado...]"
    return text


def build_list_documents_tool(managers: dict):
    """managers: dict corpus -> ChromaManager (ver src.config.CORPORA, hoy
    'notas' y 'codigo'). Se apoya en ChromaManager.get_unique_sources() y
    count_documents(), que ya existen."""
    @tool
    def listar_documentos() -> str:
        """Devuelve el inventario de documentos indexados en cada corpus del
        usuario: que archivos hay en cada uno y cuantos fragmentos ocupa.
        Un corpus sin documentos se indica explicitamente como
        'sin documentos' -- no se omite, porque esa ausencia tambien es
        informacion util."""
        try:
            if not managers:
                return "No hay corpus configurados."

            lineas = []
            for corpus, manager in managers.items():
                try:
                    sources = manager.get_unique_sources()
                    total = manager.count_documents()
                except Exception as e:
                    lineas.append(f"{corpus}: error al consultar el corpus ({e})")
                    continue

                if not sources:
                    lineas.append(f"{corpus}: sin documentos")
                    continue

                nombres = ", ".join(os.path.basename(s) for s in sources)
                lineas.append(f"{corpus} ({total} fragmentos): {nombres}")

            return _truncate("\n".join(lineas))
        except Exception as e:
            return f"Error al listar documentos: {e}"

    return listar_documentos


def build_search_history_tool(history_manager):
    """history_manager: instancia de HistoryManager (src.services.history_db),
    que ya sabe distinguir conversaciones 'chat' de 'agent' via search_messages."""
    @tool
    def buscar_en_historial(texto: str) -> str:
        """Busca `texto` en los mensajes de las conversaciones de CHAT del
        usuario (pestaña Chatear). NUNCA busca en las conversaciones del
        propio agente -- estan excluidas a proposito, para que el agente no
        pueda encontrar y reafirmar sus propios errores pasados como si
        fueran hechos del historial del usuario.

        Importante: lo que devuelve esta tool es lo que se dijo en una
        conversacion anterior, no un hecho verificado. Que algo aparezca
        aqui no lo hace cierto."""
        try:
            resultados = history_manager.search_messages(texto, kind="chat")

            if not resultados:
                return f"No se encontraron coincidencias para «{texto}» en el historial de chat."

            lineas = []
            for r in resultados:
                try:
                    momento = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["timestamp"]))
                except Exception:
                    momento = "fecha desconocida"
                titulo = r.get("conversation_title", "?")
                rol = r.get("role", "?")
                contenido = r.get("content", "")
                lineas.append(f"- [{titulo}] ({momento}, {rol}): {contenido}")
            return _truncate("\n".join(lineas))
        except Exception as e:
            return f"Error al buscar en el historial: {e}"

    return buscar_en_historial
