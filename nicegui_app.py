import asyncio
import time
import gc
import io
from pathlib import Path
from dotenv import set_key
from nicegui import ui, app as nicegui_app
from src.ui.theme import apply_theme, AVATAR_USER, AVATAR_ASSISTANT, BG_SIDEBAR, BG_CHAT, BG_CARD
from src.services.llm_service import LLMService
from src.services.vectors import ChromaManager
from src.services.history_db import HistoryManager
from src.models.model import ModelManager
from src.utils.local_rag import add_documents
import src.config as cfg

_ENV_PATH = Path(__file__).parent / "src" / ".env"


def _save_cfg(key: str, value):
    original = getattr(cfg, key, None)
    if original is not None:
        try:
            value = type(original)(value)
        except (TypeError, ValueError):
            pass
    setattr(cfg, key, value)
    set_key(str(_ENV_PATH), key, str(value))

# Servir imágenes de avatares desde src/assets/
nicegui_app.add_static_files("/assets", "src/assets")


# ── Singletons ─────────────────────────────────────────────────────────────────
chroma = ChromaManager()
history_db = HistoryManager()
model_manager = ModelManager()

# ── Estado global ───────────────────────────────────────────────────────────────
state = {
    "conversation_id": None,
    "chat_history": [],
    "llm_service": None,
    "max_history": cfg.DEFAULT_MAX_HISTORY,
}

# Referencias a elementos UI (se asignan al construir la página)
_ui = {
    "chat_container": None,
    "scroll_area": None,
    "model_status": None,
    "model_select": None,
    "docs_count": None,
    "sources_list_refresh": None,
    "temperature": None,
    "max_history_slider": None,
    "provider_select": None,
}


# ── Inicialización ──────────────────────────────────────────────────────────────

def _init_conversation():
    convs = history_db.get_conversations()
    if convs:
        state["conversation_id"] = convs[0]["id"]
        state["chat_history"] = history_db.get_history(convs[0]["id"])
    else:
        cid = history_db.create_conversation()
        state["conversation_id"] = cid
        state["chat_history"] = []


def _build_history_str() -> str:
    max_h = state["max_history"] * 2
    return "\n".join(
        f"{m['role']}: {m['content']}"
        for m in state["chat_history"][-max_h:]
    )


# ── Gestión de conversaciones ───────────────────────────────────────────────────

def _render_chat_history():
    container = _ui["chat_container"]
    container.clear()
    with container:
        for msg in state["chat_history"]:
            _add_bubble(msg["role"], msg["content"], msg.get("elapsed_time"))
    _scroll_bottom()


def _add_bubble(role: str, content: str, elapsed: float = None):
    sent = role == "user"
    avatar = AVATAR_USER if sent else AVATAR_ASSISTANT
    name = "Tú" if sent else cfg.IA_NAME
    bg = "deep-purple-9" if sent else "indigo-9"
    with ui.chat_message(name=name, avatar=avatar, sent=sent).props(
        f"bg-color={bg} text-color=white"
    ):
        ui.markdown(content)
        if not sent and elapsed:
            ui.label(f"respondido en {elapsed}s").classes("text-caption text-grey-6")


def _scroll_bottom():
    if _ui["scroll_area"]:
        _ui["scroll_area"].scroll_to(percent=1.0)


@ui.refreshable
def conversation_list():
    for conv in history_db.get_conversations():
        is_active = conv["id"] == state["conversation_id"]
        with ui.row().classes("w-full items-center no-wrap gap-0"):
            (
                ui.button(conv["title"], on_click=lambda c=conv: _switch_conversation(c["id"]))
                .classes("flex-grow text-left")
                .props(f"{'unelevated color=primary' if is_active else 'flat color=white'} no-caps dense")
            )
            ui.button("✏️", on_click=lambda c=conv: _rename_dialog(c)).props("flat dense round color=white")
            ui.button("🗑️", on_click=lambda c=conv: _delete_conversation(c["id"])).props("flat dense round color=negative")


def _switch_conversation(conv_id: int):
    state["conversation_id"] = conv_id
    state["chat_history"] = history_db.get_history(conv_id)
    _render_chat_history()
    conversation_list.refresh()


def _new_conversation():
    cid = history_db.create_conversation()
    state["conversation_id"] = cid
    state["chat_history"] = []
    _ui["chat_container"].clear()
    conversation_list.refresh()


def _rename_dialog(conv: dict):
    with ui.dialog() as dlg, ui.card().classes("w-96"):
        ui.label("Renombrar conversación").classes("text-h6")
        name_input = ui.input("Nombre", value=conv["title"]).classes("w-full")
        with ui.row().classes("justify-end"):
            ui.button("Cancelar", on_click=dlg.close).props("flat")
            ui.button(
                "Guardar",
                on_click=lambda: _save_rename(dlg, conv["id"], name_input.value),
            ).props("color=primary")
    dlg.open()


def _save_rename(dlg, conv_id: int, title: str):
    if title.strip():
        history_db.rename_conversation(conv_id, title.strip())
        conversation_list.refresh()
    dlg.close()


def _delete_conversation(conv_id: int):
    was_active = conv_id == state["conversation_id"]
    history_db.delete_conversation(conv_id)
    if was_active:
        remaining = history_db.get_conversations()
        if remaining:
            _switch_conversation(remaining[0]["id"])
        else:
            new_id = history_db.create_conversation()
            state["conversation_id"] = new_id
            state["chat_history"] = []
            _ui["chat_container"].clear()
    conversation_list.refresh()


# ── Envío de mensajes ───────────────────────────────────────────────────────────

async def _send_message(msg_input: ui.input):
    query = msg_input.value.strip()
    if not query:
        return
    msg_input.value = ""

    if not state["llm_service"]:
        ui.notify("Primero carga un modelo en ⚙️ Configuración", type="warning")
        return

    # Auto-título desde el primer mensaje
    if not state["chat_history"]:
        title = query[:45] + ("…" if len(query) > 45 else "")
        history_db.rename_conversation(state["conversation_id"], title)
        conversation_list.refresh()

    # Burbuja del usuario
    with _ui["chat_container"]:
        with ui.chat_message(name="Tú", avatar=AVATAR_USER, sent=True).props(
            "bg-color=deep-purple-9 text-color=white"
        ):
            ui.markdown(query)
    _scroll_bottom()

    # Contexto RAG
    context = chroma.get_context_from_query(query, n_results=cfg.RAG_N_RESULTS)
    history_str = _build_history_str()

    # Burbuja del asistente — streaming
    response_md = None
    time_label = None
    with _ui["chat_container"]:
        with ui.chat_message(name=cfg.IA_NAME, avatar=AVATAR_ASSISTANT, sent=False).props(
            "bg-color=indigo-9 text-color=white"
        ):
            response_md = ui.markdown("▌")
            time_label = ui.label("").classes("text-caption text-grey-6")
    _scroll_bottom()

    start = time.time()
    full_response = ""
    try:
        async for chunk in state["llm_service"].stream_response_async(
            query_text=query,
            chat_history=history_str,
            context=context,
        ):
            full_response += chunk
            response_md.content = (full_response + "▌")
            _scroll_bottom()
            await asyncio.sleep(0)
    except Exception as e:
        full_response = f"Lo siento, ocurrió un error: {e}"

    elapsed = round(time.time() - start, 2)
    response_md.content = (full_response)
    time_label.set_text(f"respondido en {elapsed}s")
    _scroll_bottom()

    # Guardar
    conv_id = state["conversation_id"]
    state["chat_history"].append({"role": "user", "content": query})
    state["chat_history"].append({"role": "assistant", "content": full_response, "elapsed_time": elapsed})
    history_db.save_message(conv_id, "user", query)
    history_db.save_message(conv_id, "assistant", full_response, elapsed)


# ── Modelo ──────────────────────────────────────────────────────────────────────

async def _update_model_list(provider: str):
    loop = asyncio.get_event_loop()
    models = await loop.run_in_executor(
        None, model_manager.get_available_models, provider
    )
    sel = _ui["model_select"]
    sel.options = models
    sel.value = models[0] if models else None
    sel.update()
    if not models:
        ui.notify(f"No se encontraron modelos para '{provider}'", type="warning")


async def _on_provider_change(e):
    await _update_model_list(e.value)


async def _load_model():
    model_name = _ui["model_select"].value
    provider = _ui["provider_select"].value
    temperature = _ui["temperature"].value

    if not model_name:
        ui.notify("Selecciona un modelo", type="warning")
        return

    with ui.dialog() as loading_dlg, ui.card().classes("items-center q-pa-lg"):
        ui.spinner(size="xl")
        ui.label(f"Cargando {model_name}...")
    loading_dlg.open()
    try:
        if state["llm_service"]:
            state["llm_service"] = None
            gc.collect()
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except ImportError:
                pass

        loop = asyncio.get_event_loop()
        state["llm_service"] = await loop.run_in_executor(
            None,
            lambda: LLMService(provider=provider, model_name=model_name, temperature=temperature),
        )
        state["max_history"] = int(_ui["max_history_slider"].value)
        _ui["model_status"].set_text(f"✅ {provider}: {model_name}")
        _ui["model_status"].classes(add="text-positive", remove="text-warning text-negative")
        ui.notify(f"✅ {model_name} listo", type="positive")
    except Exception as e:
        ui.notify(f"Error al cargar: {e}", type="negative", timeout=8000)
    finally:
        loading_dlg.close()


def _unload_model():
    state["llm_service"] = None
    gc.collect()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except ImportError:
        pass
    _ui["model_status"].set_text("⚠️ Sin modelo cargado")
    _ui["model_status"].classes(add="text-warning", remove="text-positive text-negative")
    ui.notify("Modelo descargado de memoria", type="info")


# ── Documentos ──────────────────────────────────────────────────────────────────

@ui.refreshable
def sources_list():
    sources = chroma.get_unique_sources()
    if not sources:
        ui.label("No hay documentos indexados.").classes("text-grey-5 q-pa-md")
        return
    for source in sources:
        with ui.row().classes("items-center w-full q-py-xs"):
            ui.icon("description").classes("text-blue-4")
            ui.label(source).classes("flex-grow text-body2")
            ui.button(
                "🗑️",
                on_click=lambda s=source: _delete_source(s),
            ).props("flat dense round color=negative")


def _delete_source(source: str):
    if chroma.delete_source(source):
        count = chroma.count_documents()
        if _ui["docs_count"]:
            _ui["docs_count"].set_text(f"Base de conocimientos: {count} fragmentos")
        sources_list.refresh()
        ui.notify(f"'{source}' eliminado", type="positive")
    else:
        ui.notify(f"Error al eliminar '{source}'", type="negative")


def _handle_upload(e):
    class _File:
        def __init__(self, name, data):
            self.name = name
            self._data = data

        def getbuffer(self):
            return self._data

    try:
        name = getattr(e, "name", None) or getattr(e, "filename", "archivo")

        # Compatibilidad con distintas versiones de NiceGUI
        if hasattr(e, "content"):
            raw = e.content.read() if hasattr(e.content, "read") else bytes(e.content)
        elif hasattr(e, "data"):
            raw = bytes(e.data) if e.data else b""
        else:
            public = [a for a in dir(e) if not a.startswith("_")]
            raise AttributeError(f"Atributos del evento: {public}")

        uploaded = [_File(name, raw)]
        add_documents(chroma=chroma, uploaded_files=uploaded, progress_callback=lambda m, p: None)
        count = chroma.count_documents()
        if _ui["docs_count"]:
            _ui["docs_count"].set_text(f"Base de conocimientos: {count} fragmentos")
        sources_list.refresh()
        ui.notify(f"'{name}' indexado correctamente", type="positive")
    except Exception as ex:
        ui.notify(f"Error al indexar: {ex}", type="negative", timeout=10000)


# ── Página principal ────────────────────────────────────────────────────────────

@ui.page("/")
async def main_page():
    _init_conversation()
    apply_theme()

    # Contenedor raíz — ocupa toda la pantalla, sin scroll en el body
    with ui.element("div").style(
        "display: flex; flex-direction: row; height: 100vh; width: 100%; overflow: hidden;"
    ):

        # ── Sidebar ────────────────────────────────────────────────────────────
        with ui.element("div").style(
            f"width: 280px; min-width: 280px; flex-shrink: 0; height: 100%; "
            f"display: flex; flex-direction: column; overflow-y: auto; "
            f"background: {BG_SIDEBAR}; border-right: 1px solid #1e1b4b;"
        ):
            ui.label(f"🤖 {cfg.IA_NAME}").classes("text-h6 text-weight-bold q-pa-md")

            ui.button("➕ Nueva conversación", on_click=_new_conversation).classes(
                "full-width q-mb-sm q-px-md"
            ).props("outline color=white no-caps")

            ui.separator().classes("q-mb-sm")

            conversation_list()

            ui.separator().classes("q-my-sm")

            with ui.expansion("⚙️ Configuración del modelo", value=True).classes(
                "w-full text-white"
            ):
                _ui["provider_select"] = ui.select(
                    ["ollama", "huggingface", "openrouter"],
                    value=cfg.LLM_PROVIDER,
                    label="Proveedor",
                    on_change=_on_provider_change,
                ).classes("w-full").props("outlined dark dense")

                _ui["model_select"] = ui.select([], label="Modelo").classes("w-full").props("outlined dark dense")

                _ui["temperature"] = ui.slider(
                    min=0.0, max=1.0, step=0.1, value=cfg.DEFAULT_TEMPERATURE
                ).classes("w-full q-mt-sm")
                ui.label().bind_text_from(
                    _ui["temperature"], "value", lambda v: f"Temperatura: {round(v, 1)}"
                ).classes("text-caption text-grey-4")

                _ui["max_history_slider"] = ui.slider(
                    min=1, max=10, step=1, value=cfg.DEFAULT_MAX_HISTORY
                ).classes("w-full")
                ui.label().bind_text_from(
                    _ui["max_history_slider"], "value", lambda v: f"Historial: {int(v)} mensajes"
                ).classes("text-caption text-grey-4")

                with ui.row().classes("w-full gap-1 q-mt-sm"):
                    ui.button("🚀 Cargar", on_click=_load_model).classes("flex-grow").props(
                        "color=primary no-caps"
                    )
                    ui.button("📥 Descargar", on_click=_unload_model).classes("flex-grow").props(
                        "outline color=negative no-caps"
                    )

            _ui["model_status"] = ui.label("⚠️ Sin modelo cargado").classes(
                "text-warning text-caption q-pa-sm"
            )

        # ── Área principal ─────────────────────────────────────────────────────
        with ui.element("div").style(
            "flex: 1; min-width: 0; height: 100%; display: flex; flex-direction: column; overflow: hidden;"
        ):
            # Barra de tabs
            with ui.tabs(value="chat").style(
                f"width: 100%; flex-shrink: 0; "
                f"background: {BG_SIDEBAR}; border-bottom: 1px solid #1e1b4b;"
            ) as tabs:
                ui.tab("chat", label="💬 Chat")
                ui.tab("docs", label="📁 Documentos")
                ui.tab("config", label="⚙️ Configuración")

            # Paneles — crecen para llenar el espacio restante
            with ui.tab_panels(tabs, value="chat").style(
                "flex: 1; min-height: 0; width: 100%; overflow: hidden;"
            ):

                # ── Tab Chat ───────────────────────────────────────────────────
                with ui.tab_panel("chat").style(
                    "height: 100%; padding: 0; display: flex; flex-direction: column;"
                ):
                    # Scroll ocupa todo el ancho pero el contenido se centra
                    _ui["scroll_area"] = ui.scroll_area().style(
                        f"flex: 1; min-height: 0; width: 100%; background: {BG_CHAT};"
                    )
                    with _ui["scroll_area"]:
                        # Columna centrada — igual que ChatGPT
                        with ui.element("div").style(
                            "max-width: 800px; width: 100%; margin: 0 auto; padding: 16px 0;"
                        ):
                            _ui["chat_container"] = ui.column().style("width: 100%; gap: 12px;")
                            with _ui["chat_container"]:
                                for msg in state["chat_history"]:
                                    _add_bubble(msg["role"], msg["content"], msg.get("elapsed_time"))

                    # Input fijo al fondo — fondo full-width, contenido centrado
                    with ui.element("div").style(
                        f"flex-shrink: 0; width: 100%; background: {BG_SIDEBAR}; "
                        f"border-top: 1px solid #1e1b4b; padding: 12px 16px 40px;"
                    ):
                        with ui.element("div").style(
                            "max-width: 800px; margin: 0 auto; display: flex; align-items: center; gap: 8px;"
                        ):
                            # Upload oculto — el botón clip lo activa por JS
                            chat_upload = ui.upload(
                                on_upload=_handle_upload,
                                auto_upload=True,
                                multiple=True,
                            ).props('accept=".pdf,.docx,.txt,.md" flat').style("display: none;")

                            # Botón clip
                            ui.button(
                                icon="attach_file",
                                on_click=lambda: ui.run_javascript(
                                    f"getElement({chat_upload.id}).$el"
                                    f".querySelector('.q-uploader__input').click()"
                                ),
                            ).props("flat round dense color=white").style("flex-shrink: 0;")

                            msg_input = (
                                ui.input(placeholder="Escribe tu mensaje… (Enter para enviar)")
                                .style("flex: 1;")
                                .props("outlined dense clearable dark bg-color=grey-10")
                            )
                            msg_input.on(
                                "keydown.enter",
                                lambda: asyncio.ensure_future(_send_message(msg_input)),
                            )
                            ui.button(
                                "Enviar",
                                on_click=lambda: asyncio.ensure_future(_send_message(msg_input)),
                            ).props("color=primary no-caps")

                # ── Tab Documentos ─────────────────────────────────────────────
                with ui.tab_panel("docs").style(
                    f"height: 100%; overflow-y: auto; background: {BG_CHAT};"
                ):
                    with ui.element("div").style(
                        "max-width: 800px; width: 100%; margin: 0 auto; padding: 24px 16px;"
                    ):
                        _ui["docs_count"] = ui.label(
                            f"Base de conocimientos: {chroma.count_documents()} fragmentos"
                        ).classes("text-xl font-semibold q-mb-md")

                        with ui.card().classes("w-full rounded-borders q-mb-md").style(f"background: {BG_CARD};"):
                            ui.label("Documentos indexados").classes("text-subtitle1 q-mb-sm")
                            sources_list()

                        with ui.card().classes("w-full rounded-borders").style(f"background: {BG_CARD};"):
                            ui.label("Añadir documentos").classes("text-subtitle1 q-mb-sm")
                            ui.upload(
                                on_upload=_handle_upload,
                                multiple=True,
                                label="Arrastra archivos o haz clic (PDF, DOCX, TXT, MD)",
                            ).props('accept=".pdf,.docx,.txt,.md" color=primary').classes("w-full")

                # ── Tab Configuración ──────────────────────────────────────────
                with ui.tab_panel("config").style(
                    f"height: 100%; overflow-y: auto; background: {BG_CHAT};"
                ):
                    with ui.element("div").style(
                        "max-width: 700px; width: 100%; margin: 0 auto; padding: 24px 16px;"
                    ):
                        # ── Identidad ──────────────────────────────────────────
                        with ui.card().classes("w-full rounded-borders q-mb-md").style(f"background: {BG_CARD};"):
                            ui.label("Identidad del asistente").classes("text-subtitle1 q-mb-sm")
                            cfg_name = ui.input("Nombre del asistente (IA_NAME)", value=cfg.IA_NAME or "").classes("w-full").props("outlined dark dense")
                            cfg_prompt = ui.textarea(
                                "System Prompt",
                                value=cfg.SYSTEM_PROMPT or "",
                            ).classes("w-full q-mt-sm").props("outlined dark rows=6")

                        # ── RAG ────────────────────────────────────────────────
                        with ui.card().classes("w-full rounded-borders q-mb-md").style(f"background: {BG_CARD};"):
                            ui.label("Recuperación de contexto (RAG)").classes("text-subtitle1 q-mb-sm")
                            cfg_rag_n = ui.number("Fragmentos a recuperar (RAG_N_RESULTS)", value=cfg.RAG_N_RESULTS, min=1, max=20, step=1).classes("w-full").props("outlined dark dense")
                            cfg_rag_thresh = ui.number("Umbral de similitud (RAG_SCORE_THRESHOLD)", value=cfg.RAG_SCORE_THRESHOLD, min=0.0, max=1.0, step=0.05, precision=2).classes("w-full").props("outlined dark dense")
                            cfg_chunk_size = ui.number("Tamaño de fragmento (CHUNK_SIZE)", value=cfg.CHUNK_SIZE, min=200, max=5000, step=100).classes("w-full").props("outlined dark dense")
                            cfg_chunk_overlap = ui.number("Solapamiento (CHUNK_OVERLAP)", value=cfg.CHUNK_OVERLAP, min=0, max=1000, step=50).classes("w-full").props("outlined dark dense")

                        # ── APIs ───────────────────────────────────────────────
                        with ui.card().classes("w-full rounded-borders q-mb-md").style(f"background: {BG_CARD};"):
                            ui.label("Claves de API y URLs").classes("text-subtitle1 q-mb-sm")
                            cfg_ollama_url = ui.input("Ollama API URL", value=cfg.OLLAMA_API_URL or "").classes("w-full").props("outlined dark dense")
                            cfg_or_key = ui.input("OpenRouter API Key", value=cfg.OPENROUTER_API_KEY or "").classes("w-full q-mt-sm").props("outlined dark dense type=password")
                            cfg_hf_token = ui.input("HuggingFace Token", value=cfg.HUGGINGFACE_API_TOKEN or "").classes("w-full q-mt-sm").props("outlined dark dense type=password")

                        # ── LlamaCpp avanzado ──────────────────────────────────
                        with ui.expansion("🔧 Avanzado (LlamaCpp / HuggingFace local)", value=False).classes("w-full q-mb-md text-white"):
                            cfg_llamacpp_ctx = ui.number("Contexto (LLAMACPP_N_CTX)", value=cfg.LLAMACPP_N_CTX, min=512, max=16384, step=512).classes("w-full").props("outlined dark dense")
                            cfg_llamacpp_tokens = ui.number("Max tokens (LLAMACPP_MAX_TOKENS)", value=cfg.LLAMACPP_MAX_TOKENS, min=256, max=8192, step=256).classes("w-full").props("outlined dark dense")

                        # ── Guardar ────────────────────────────────────────────
                        def _on_save_config():
                            _save_cfg("IA_NAME", cfg_name.value)
                            _save_cfg("SYSTEM_PROMPT", cfg_prompt.value)
                            _save_cfg("RAG_N_RESULTS", int(cfg_rag_n.value or cfg.RAG_N_RESULTS))
                            _save_cfg("RAG_SCORE_THRESHOLD", float(cfg_rag_thresh.value or cfg.RAG_SCORE_THRESHOLD))
                            _save_cfg("CHUNK_SIZE", int(cfg_chunk_size.value or cfg.CHUNK_SIZE))
                            _save_cfg("CHUNK_OVERLAP", int(cfg_chunk_overlap.value or cfg.CHUNK_OVERLAP))
                            _save_cfg("OLLAMA_API_URL", cfg_ollama_url.value)
                            _save_cfg("OPENROUTER_API_KEY", cfg_or_key.value)
                            _save_cfg("HUGGINGFACE_API_TOKEN", cfg_hf_token.value)
                            _save_cfg("LLAMACPP_N_CTX", int(cfg_llamacpp_ctx.value or cfg.LLAMACPP_N_CTX))
                            _save_cfg("LLAMACPP_MAX_TOKENS", int(cfg_llamacpp_tokens.value or cfg.LLAMACPP_MAX_TOKENS))
                            ui.notify("Configuración guardada ✅", type="positive")

                        ui.button("💾 Guardar configuración", on_click=_on_save_config).props("color=primary no-caps").classes("w-full")

    await _update_model_list(cfg.LLM_PROVIDER)


if __name__ == "__main__":
    ui.run(
        title=cfg.IA_NAME,
        dark=True,
        reload=False,
        port=8080,
        show=True,
    )
