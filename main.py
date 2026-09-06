import streamlit as st
import json
from pathlib import Path
from dotenv import set_key
from src.models.model import ModelManager
from src.services.llm_service import LLMService
from src.services.agent_service import AgentService, history_to_messages
from src.tools.system_tools import run_python_sandboxed, estadisticas_ejecuciones
from src.tools.note_tools import guardar_nota_en_disco
import src.services.ingest as ingest
from src.ui.view import View, QueryChatForm
import time
from src.ui.chat import on_message, show_chat_history, etiqueta_score
from src.services.vectors import ChromaManager
from src.services.retrieval import Recuperador, assemble_context, fusionar_resultados_por_corpus
from src.services.history_db import HistoryManager
import gc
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

st.set_page_config(page_title=cfg.IA_NAME, layout="centered", page_icon="🤖")


@st.cache_resource
def get_managers():
    """Un ChromaManager por corpus (ver src.config.CORPORA): notas y codigo
    viven en colecciones separadas (merlyn_notas / merlyn_codigo), cada una
    con su propio troceado (src.services.troceado). Sustituye al antiguo
    ChromaManager() por defecto, que apuntaba a la coleccion personal_asystant
    y no sabia nada de esta separacion."""
    return {
        nombre: ChromaManager(collection_name=ajustes["coleccion"])
        for nombre, ajustes in cfg.CORPORA.items()
    }


@st.cache_resource
def get_recuperador():
    return Recuperador(get_managers())


@st.cache_resource
def get_history_manager():
    return HistoryManager()


def _switch_conversation(history_db: HistoryManager, conv_id: int):
    st.session_state.current_conversation_id = conv_id
    st.session_state.chat_history = history_db.get_history(conv_id)


def _sidebar_conversations(history_db: HistoryManager):
    st.sidebar.markdown("### 💬 Conversaciones")

    if st.sidebar.button("➕ Nueva conversación", width="stretch"):
        cid = history_db.create_conversation()
        _switch_conversation(history_db, cid)
        st.rerun()

    st.sidebar.markdown("---")

    conversations = history_db.get_conversations()
    current_id = st.session_state.get("current_conversation_id")
    renaming_id = st.session_state.get("renaming_conv_id")

    for conv in conversations:
        is_active = conv["id"] == current_id
        is_renaming = conv["id"] == renaming_id

        if is_renaming:
            # Modo edición: text_input + confirmar + cancelar
            col1, col2, col3 = st.sidebar.columns([0.65, 0.17, 0.17])
            with col1:
                new_title = st.text_input(
                    "Renombrar",
                    value=conv["title"],
                    key=f"rename_input_{conv['id']}",
                    label_visibility="collapsed",
                )
            with col2:
                if st.button("✓", key=f"rename_ok_{conv['id']}"):
                    if new_title.strip():
                        history_db.rename_conversation(conv["id"], new_title.strip())
                    st.session_state.renaming_conv_id = None
                    st.rerun()
            with col3:
                if st.button("✗", key=f"rename_cancel_{conv['id']}"):
                    st.session_state.renaming_conv_id = None
                    st.rerun()
        else:
            # Modo normal: título + editar + borrar
            col1, col2, col3 = st.sidebar.columns([0.65, 0.17, 0.17])
            with col1:
                if st.button(
                    conv["title"],
                    key=f"conv_{conv['id']}",
                    width="stretch",
                    type="primary" if is_active else "secondary",
                ):
                    _switch_conversation(history_db, conv["id"])
                    st.rerun()
            with col2:
                if st.button("✏️", key=f"rename_{conv['id']}"):
                    st.session_state.renaming_conv_id = conv["id"]
                    st.rerun()
            with col3:
                if st.button("🗑️", key=f"del_conv_{conv['id']}"):
                    history_db.delete_conversation(conv["id"])
                    if is_active:
                        remaining = history_db.get_conversations()
                        if remaining:
                            _switch_conversation(history_db, remaining[0]["id"])
                        else:
                            new_id = history_db.create_conversation()
                            _switch_conversation(history_db, new_id)
                    st.rerun()

    st.sidebar.markdown("---")


def main():
    history_db = get_history_manager()

    # ── Inicializar conversación activa ────────────────────────────────────────
    if "current_conversation_id" not in st.session_state:
        convs = history_db.get_conversations()
        if convs:
            st.session_state.current_conversation_id = convs[0]["id"]
            st.session_state.chat_history = history_db.get_history(convs[0]["id"])
        else:
            cid = history_db.create_conversation()
            st.session_state.current_conversation_id = cid
            st.session_state.chat_history = []

    if "llm_service" not in st.session_state:
        st.session_state.llm_service = None

    conv_id: int = st.session_state.current_conversation_id

    # ── Sidebar ────────────────────────────────────────────────────────────────
    _sidebar_conversations(history_db)

    model_manager = ModelManager()
    view = View(model_manager)

    tabs = st.sidebar.radio(
        "Sección", ["Chatear", "Agente", "Gestionar documentos", "Configuración"], index=0, label_visibility="collapsed"
    )

    # ── Tab: Chatear ───────────────────────────────────────────────────────────
    if tabs == "Chatear":
        is_loaded = st.session_state.llm_service is not None
        loaded_model = st.session_state.llm_service.model_name if is_loaded else None

        # Expander de configuración (abierto solo si no hay modelo cargado)
        with st.sidebar.expander("⚙️ Configuración del modelo", expanded=not is_loaded):
            actions = view.show_model_selection(
                is_model_loaded=is_loaded,
                loaded_model_name=loaded_model,
            )

        if actions["load"]:
            with st.sidebar:
                with st.spinner("Cargando modelo..."):
                    st.session_state.llm_service = LLMService(
                        provider=view._current_provider,
                        model_name=view._current_model_name,
                        temperature=view._current_temperature,
                    )
                    st.rerun()

        if actions["unload"]:
            with st.sidebar:
                with st.spinner("Descargando modelo..."):
                    st.session_state.llm_service = None
                    gc.collect()
                    try:
                        import torch
                        if torch.cuda.is_available():
                            torch.cuda.empty_cache()
                    except ImportError:
                        pass
                    st.success("Modelo descargado correctamente.")
                    time.sleep(1)
                    st.rerun()

        if st.session_state.llm_service:
            st.sidebar.success(
                f"✅ {st.session_state.llm_service.provider.capitalize()}: "
                f"{st.session_state.llm_service.model_name}"
            )
        else:
            st.sidebar.warning("⚠️ Sin modelo cargado.")

        corpus_activos = st.sidebar.multiselect(
            "Buscar en",
            options=list(cfg.CORPORA.keys()),
            default=list(cfg.CORPORA.keys()),
            key="corpus_activos",
        )

        show_chat_history()

        query_result = QueryChatForm()

        if query_result:
            if not st.session_state.llm_service:
                st.error("Por favor, carga un modelo antes de realizar una consulta.")
            else:
                query_text = query_result.query_text.text

                # Auto-título desde el primer mensaje
                if not st.session_state.chat_history:
                    title = query_text[:45] + ("…" if len(query_text) > 45 else "")
                    history_db.rename_conversation(conv_id, title)

                with st.chat_message("user"):
                    st.markdown(query_text)

                with st.chat_message("assistant"):
                    start_time = time.time()

                    with st.spinner("Buscando contexto..."):
                        recuperador = get_recuperador()
                        resultado_final = fusionar_resultados_por_corpus(
                            recuperador, query_text, corpus_activos, cfg.RAG_N_RESULTS
                        )
                        context = assemble_context(resultado_final)

                        max_history = view._max_history or cfg.DEFAULT_MAX_HISTORY
                        history_str = "\n".join([
                            f"{m['role']}: {m['content']}"
                            for m in st.session_state.chat_history[-(max_history * 2):]
                        ])

                    response = st.write_stream(
                        st.session_state.llm_service.stream_response(
                            query_text=query_text,
                            chat_history=history_str,
                            context=context,
                        )
                    )

                    elapsed_time = round(time.time() - start_time, 2)
                    st.caption(f"respondido en {elapsed_time} segundos")

                    if resultado_final.hits:
                        with st.expander(f"📄 {len(resultado_final.hits)} fragmentos recuperados"):
                            if resultado_final.degradado:
                                st.warning(
                                    "⚠️ Al menos un corpus buscado degradó (falló el cálculo "
                                    "de relevancia). Los fragmentos marcados como \"sin "
                                    "puntuar\" abajo no llevan un score real; el resto sí."
                                )
                            for i, hit in enumerate(resultado_final.hits, start=1):
                                ubicacion = f" ({hit.locator})" if hit.locator else ""
                                st.markdown(
                                    f"**[{i}] {hit.source}**{ubicacion} — {etiqueta_score(hit.score)}"
                                )
                                st.text(hit.text[:800])
                    else:
                        st.info("No se encontró contexto relevante en tus documentos.")

                on_message(query_text, response, elapsed_time, history_manager=history_db, conversation_id=conv_id)

        if st.sidebar.button("🗑️ Limpiar chat", width="stretch"):
            history_db.clear_history(conv_id)
            st.session_state.chat_history = []
            st.rerun()

    # ── Tab: Agente ────────────────────────────────────────────────────────────
    elif tabs == "Agente":
        if "agent_service" not in st.session_state:
            st.session_state.agent_service = None
        if "pending_code_proposal" not in st.session_state:
            st.session_state.pending_code_proposal = None
        if "pending_note_proposal" not in st.session_state:
            st.session_state.pending_note_proposal = None

        # Conversación dedicada del agente (kind="agent"), separada de las
        # conversaciones de "Chatear" — así el sidebar de Conversaciones y
        # show_chat_history() (que no sabe interpretar role="tool") no se ven
        # afectados. Se persiste en el mismo chat_history.db vía HistoryManager.
        if "agent_conversation_id" not in st.session_state:
            agent_convs = history_db.get_conversations(kind="agent")
            if agent_convs:
                st.session_state.agent_conversation_id = agent_convs[0]["id"]
            else:
                st.session_state.agent_conversation_id = history_db.create_conversation(
                    "🤖 Agente", kind="agent"
                )
        agent_conv_id = st.session_state.agent_conversation_id

        is_agent_loaded = st.session_state.agent_service is not None
        loaded_agent_model = st.session_state.agent_service.model_name if is_agent_loaded else None

        # Instancia propia de View: el agente elige proveedor/modelo de forma
        # independiente al modelo cargado en la pestaña Chatear.
        agent_view = View(model_manager)

        st.sidebar.markdown("**🛠️ Herramientas del agente**")
        selected_tools = st.sidebar.multiselect(
            "Herramientas habilitadas",
            options=["rag", "web_search", "web_fetch", "code_exec", "listar_documentos", "buscar_en_historial", "leer_fichero", "guardar_nota"],
            default=["rag", "web_search", "web_fetch"],
            label_visibility="collapsed",
            key="agent_tool_multiselect",
            disabled=is_agent_loaded,
        )
        if is_agent_loaded:
            st.sidebar.caption("Descarga el agente para cambiar las herramientas.")
        if "code_exec" in selected_tools:
            st.sidebar.warning(
                "⚠️ code_exec ejecuta Python real con los permisos del sistema "
                "operativo (sin sandbox de filesystem/red). Cada ejecución exige "
                "tu confirmación manual antes de correr."
            )
        if "leer_fichero" in selected_tools and not cfg.AGENT_FILES_ROOT:
            st.sidebar.warning(
                "⚠️ leer_fichero está seleccionada pero no hay ninguna carpeta "
                "configurada en AGENT_FILES_ROOT (pestaña Configuración). Sin "
                "eso, la herramienta no se activará."
            )
        if "guardar_nota" in selected_tools:
            st.sidebar.caption(
                "📝 guardar_nota solo propone la nota — se guarda e indexa "
                "tras tu confirmación manual."
            )

        with st.sidebar.expander("⚙️ Configuración del agente", expanded=not is_agent_loaded):
            agent_actions = agent_view.show_model_selection(
                is_model_loaded=is_agent_loaded,
                loaded_model_name=loaded_agent_model,
                solo_con_tools=True,
            )

        if agent_actions["load"]:
            with st.sidebar:
                with st.spinner("Comprobando que el modelo usa herramientas..."):
                    from src.services.sonda import probar_tool_calling
                    sonda = probar_tool_calling(
                        agent_view._current_provider, agent_view._current_model_name
                    )
                if not sonda.soporta:
                    if sonda.se_ejecuto:
                        st.error(
                            f"**{agent_view._current_model_name} no emite llamadas a herramientas.**\n\n"
                            f"{sonda.detalle}\n\n"
                            "El agente no funcionaría con este modelo: declararía usar sus "
                            "herramientas sin llegar a hacerlo. Prueba con otro, por ejemplo "
                            "llama3.2."
                        )
                    else:
                        st.error(
                            f"**No se pudo comprobar si {agent_view._current_model_name} usa herramientas.**\n\n"
                            f"{sonda.detalle}\n\n"
                            "Esto no es un veredicto sobre el modelo: la sonda no llegó a "
                            "ejecutarse. Revisa que Ollama esté en marcha y la conexión, y "
                            "vuelve a intentarlo."
                        )
                    st.stop()
                st.caption(f"✅ Sonda superada en {sonda.segundos:.1f}s — {sonda.detalle}")
                with st.spinner("Cargando agente..."):
                    st.session_state.agent_service = AgentService(
                        provider=agent_view._current_provider,
                        model_name=agent_view._current_model_name,
                        temperature=agent_view._current_temperature,
                        managers=get_managers(),
                        enabled_tools=selected_tools,
                    )
                    st.rerun()

        if agent_actions["unload"]:
            with st.sidebar:
                with st.spinner("Descargando agente..."):
                    st.session_state.agent_service = None
                    gc.collect()
                    st.success("Agente descargado correctamente.")
                    time.sleep(1)
                    st.rerun()

        if st.session_state.agent_service:
            active_tools = ", ".join(t.name for t in st.session_state.agent_service.tools) or "ninguna"
            st.sidebar.success(
                f"✅ {st.session_state.agent_service.provider.capitalize()}: "
                f"{st.session_state.agent_service.model_name}"
            )
            st.sidebar.caption(f"Herramientas activas: {active_tools}")
        else:
            st.sidebar.warning("⚠️ Sin modelo cargado.")

        st.caption(
            "🧪 El agente puede buscar en tus documentos indexados (RAG), en la "
            "web (búsqueda + lectura de páginas) y, si habilitas code_exec o "
            "guardar_nota, proponer código Python o una nota — ambos solo se "
            "ejecutan/guardan tras tu confirmación manual explícita. "
            "leer_fichero solo se activa si has configurado una carpeta raíz "
            "en Configuración."
        )

        agent_history = history_db.get_history(agent_conv_id, limit=200)

        for message in agent_history:
            role = message["role"]
            if role == "tool":
                try:
                    data = json.loads(message["content"])
                except (TypeError, ValueError):
                    data = {"tool": "?", "input": {}, "output": message["content"]}
                with st.expander(f"🔧 {data.get('tool', 'tool')}", expanded=False):
                    st.json(data.get("input", {}))
                    st.text(str(data.get("output", ""))[: cfg.AGENT_MAX_OUTPUT_CHARS])
            else:
                with st.chat_message(role):
                    st.markdown(message["content"])

        agent_query = st.chat_input("Pídele algo al agente...", key="agent_query_input")

        if agent_query:
            if not st.session_state.agent_service:
                st.error("Por favor, carga un modelo antes de realizar una consulta.")
            else:
                # Historial previo a este turno, para dar contexto al agente
                # (los pasos role="tool" no se reinyectan, ver history_to_messages).
                history_messages = history_to_messages(agent_history)

                history_db.save_message(agent_conv_id, "user", agent_query)
                with st.chat_message("user"):
                    st.markdown(agent_query)

                with st.chat_message("assistant"):
                    final_answer = ""
                    code_proposal = None
                    note_proposal = None
                    pending_tool_calls = {}
                    start_time = time.time()
                    timed_out = False
                    with st.status("🤖 Agente trabajando...", expanded=True) as status:
                        for step in st.session_state.agent_service.stream_steps(agent_query, history_messages):
                            if time.time() - start_time > cfg.AGENT_RUN_TIMEOUT:
                                timed_out = True
                                status.write(f"⏱️ Timeout de ejecución ({cfg.AGENT_RUN_TIMEOUT}s) alcanzado, deteniendo.")
                                break

                            last = step["messages"][-1]
                            kind = type(last).__name__
                            if kind == "AIMessage" and getattr(last, "tool_calls", None):
                                for tc in last.tool_calls:
                                    status.write(f"🔧 Llamando a `{tc['name']}`...")
                                    pending_tool_calls[tc["id"]] = {"name": tc["name"], "input": tc["args"]}
                                    if tc["name"] == "propose_python_code":
                                        code_proposal = tc["args"].get("code", "")
                                    if tc["name"] == "guardar_nota":
                                        note_proposal = {
                                            "titulo": tc["args"].get("titulo", ""),
                                            "contenido": tc["args"].get("contenido", ""),
                                        }
                            elif kind == "ToolMessage":
                                status.write(f"📄 Resultado de `{last.name}` recibido.")
                                call_info = pending_tool_calls.pop(
                                    getattr(last, "tool_call_id", None),
                                    {"name": last.name, "input": {}},
                                )
                                history_db.save_message(
                                    agent_conv_id,
                                    "tool",
                                    json.dumps({
                                        "tool": call_info["name"],
                                        "input": call_info["input"],
                                        "output": str(last.content)[: cfg.AGENT_MAX_OUTPUT_CHARS],
                                    }),
                                )
                            elif kind == "AIMessage":
                                final_answer = last.content or ""
                        status.update(
                            label="Timeout" if timed_out else "Listo",
                            state="error" if timed_out else "complete",
                            expanded=False,
                        )
                    if timed_out and not final_answer:
                        final_answer = (
                            f"⏱️ Se alcanzó el timeout de ejecución ({cfg.AGENT_RUN_TIMEOUT}s) "
                            "antes de obtener una respuesta final."
                        )
                    st.markdown(final_answer)

                history_db.save_message(agent_conv_id, "assistant", final_answer)
                if code_proposal:
                    st.session_state.pending_code_proposal = code_proposal
                    st.rerun()
                if note_proposal:
                    st.session_state.pending_note_proposal = note_proposal
                    st.rerun()

        if st.session_state.get("pending_code_proposal"):
            st.markdown("#### 🐍 Código propuesto por el agente")
            st.code(st.session_state.pending_code_proposal, language="python")
            st.caption(
                "Se ejecutará en un subproceso con permisos del sistema operativo del "
                "usuario, sin acceso a tus API keys ni otras variables de entorno, "
                f"con un timeout de {cfg.AGENT_TOOL_TIMEOUT}s. No hay sandbox de "
                "filesystem/red — no confirmes código que no entiendas."
            )
            col1, col2 = st.columns(2)
            with col1:
                if st.button("▶️ Ejecutar", width="stretch", type="primary"):
                    with st.spinner("Ejecutando..."):
                        result, directorio_ejecucion = run_python_sandboxed(
                            st.session_state.pending_code_proposal
                        )
                    history_db.save_message(
                        agent_conv_id,
                        "assistant",
                        f"**Resultado de la ejecución confirmada** (directorio: `{directorio_ejecucion}`):\n"
                        f"```\n{result}\n```",
                    )
                    st.session_state.pending_code_proposal = None
                    st.rerun()
            with col2:
                if st.button("✖️ Cancelar", width="stretch"):
                    history_db.save_message(
                        agent_conv_id, "assistant", "Ejecución cancelada por el usuario."
                    )
                    st.session_state.pending_code_proposal = None
                    st.rerun()

        if st.session_state.get("pending_note_proposal"):
            propuesta = st.session_state.pending_note_proposal
            st.markdown("#### 📝 Nota propuesta por el agente")
            st.text_input(
                "Título",
                value=propuesta.get("titulo", ""),
                disabled=True,
                key="pending_note_title_display",
            )
            st.text_area(
                "Contenido",
                value=propuesta.get("contenido", ""),
                disabled=True,
                height=200,
                key="pending_note_content_display",
            )
            st.caption(
                "Se guardará como un fichero .md dentro de documents/ (corpus "
                "«notas») y se indexará automáticamente. El nombre de fichero "
                "se deriva del título; si ya existe uno igual, se añade un "
                "sufijo — nunca se sobrescribe."
            )
            col1, col2 = st.columns(2)
            with col1:
                if st.button("💾 Guardar nota", type="primary", key="btn_confirmar_nota"):
                    with st.spinner("Guardando e indexando..."):
                        try:
                            ruta_guardada = guardar_nota_en_disco(
                                propuesta.get("titulo", ""),
                                propuesta.get("contenido", ""),
                                ingest.docs_directory,
                            )
                            ingest.add_documents()
                            mensaje = f"**Nota guardada e indexada:** `{ruta_guardada.name}`"
                        except Exception as e:  # noqa: BLE001 -- no debe romper la UI, ver run_python_sandboxed
                            mensaje = f"**No se pudo guardar la nota:** {e}"
                    history_db.save_message(agent_conv_id, "assistant", mensaje)
                    st.session_state.pending_note_proposal = None
                    st.rerun()
            with col2:
                if st.button("✖️ Cancelar", key="btn_cancelar_nota"):
                    history_db.save_message(
                        agent_conv_id, "assistant", "Guardado de nota cancelado por el usuario."
                    )
                    st.session_state.pending_note_proposal = None
                    st.rerun()

        if st.sidebar.button("🗑️ Limpiar chat del agente", width="stretch"):
            history_db.clear_history(agent_conv_id)
            st.rerun()

    # ── Tab: Gestionar documentos ──────────────────────────────────────────────
    elif tabs == "Gestionar documentos":
        view.show_docs_rag(get_managers())

    # ── Tab: Configuración ─────────────────────────────────────────────────────
    elif tabs == "Configuración":
        st.title("⚙️ Configuración")

        with st.expander("🤖 Identidad del asistente", expanded=True):
            ia_name = st.text_input("Nombre del asistente (IA_NAME)", value=cfg.IA_NAME or "")
            system_prompt = st.text_area("System Prompt", value=cfg.SYSTEM_PROMPT or "", height=180)

        with st.expander("🔍 Recuperación de contexto (RAG)", expanded=True):
            rag_n = st.number_input("Fragmentos a recuperar (RAG_N_RESULTS)", min_value=1, max_value=20, value=cfg.RAG_N_RESULTS, step=1)
            rag_thresh = st.number_input("Umbral de similitud (RAG_SCORE_THRESHOLD)", min_value=0.0, max_value=1.0, value=cfg.RAG_SCORE_THRESHOLD, step=0.05, format="%.2f")
            chunk_size = st.number_input("Tamaño de fragmento (CHUNK_SIZE)", min_value=200, max_value=5000, value=cfg.CHUNK_SIZE, step=100)
            chunk_overlap = st.number_input("Solapamiento (CHUNK_OVERLAP)", min_value=0, max_value=1000, value=cfg.CHUNK_OVERLAP, step=50)

        with st.expander("🔑 Claves de API y URLs"):
            ollama_url = st.text_input("Ollama API URL", value=cfg.OLLAMA_API_URL or "")
            or_key = st.text_input("OpenRouter API Key", value=cfg.OPENROUTER_API_KEY or "", type="password")
            hf_token = st.text_input("HuggingFace Token", value=cfg.HUGGINGFACE_API_TOKEN or "", type="password")

        with st.expander("🔧 Avanzado (LlamaCpp / HuggingFace local)"):
            llamacpp_ctx = st.number_input("Contexto (LLAMACPP_N_CTX)", min_value=512, max_value=16384, value=cfg.LLAMACPP_N_CTX, step=512)
            llamacpp_tokens = st.number_input("Max tokens (LLAMACPP_MAX_TOKENS)", min_value=256, max_value=8192, value=cfg.LLAMACPP_MAX_TOKENS, step=256)

        with st.expander("🤖 Agente"):
            agent_max_iter = st.number_input("Máx. iteraciones (AGENT_MAX_ITERATIONS)", min_value=1, max_value=50, value=cfg.AGENT_MAX_ITERATIONS, step=1)
            agent_tool_timeout = st.number_input("Timeout por herramienta en segundos (AGENT_TOOL_TIMEOUT)", min_value=5, max_value=300, value=cfg.AGENT_TOOL_TIMEOUT, step=5)
            agent_run_timeout = st.number_input("Timeout total de ejecución en segundos (AGENT_RUN_TIMEOUT)", min_value=10, max_value=600, value=cfg.AGENT_RUN_TIMEOUT, step=10)
            agent_max_chars = st.number_input("Máx. caracteres por resultado de herramienta (AGENT_MAX_OUTPUT_CHARS)", min_value=500, max_value=50000, value=cfg.AGENT_MAX_OUTPUT_CHARS, step=500)
            st.caption("Proveedor de búsqueda web: `ddgs` (único implementado).")
            agent_code_mode = st.selectbox("Modo de ejecución de código (AGENT_CODE_TOOL_MODE)", options=["disabled", "python_subprocess"], index=["disabled", "python_subprocess"].index(cfg.AGENT_CODE_TOOL_MODE) if cfg.AGENT_CODE_TOOL_MODE in ["disabled", "python_subprocess"] else 0)
            if agent_code_mode != "disabled":
                st.warning("⚠️ La ejecución de código corre con los permisos del sistema operativo del usuario. No hay sandbox de filesystem/red.")
            num_ejecuciones, bytes_ejecuciones = estadisticas_ejecuciones()
            mb_ejecuciones = bytes_ejecuciones / (1024 * 1024)
            st.caption(
                f"📂 ~/.merlyn/ejecuciones acumula {num_ejecuciones} ejecución(es) "
                f"guardadas ({mb_ejecuciones:.1f} MB). Nunca se borran automáticamente."
            )
            agent_files_root = st.text_input(
                "Carpeta raíz de lectura de la herramienta leer_fichero (AGENT_FILES_ROOT)",
                value=cfg.AGENT_FILES_ROOT or "",
                key="agent_files_root_input",
            )
            st.caption(
                "Vacío por defecto: sin carpeta, la herramienta leer_fichero no "
                "se activa aunque esté seleccionada. Si la rellenas, el agente "
                "solo podrá leer ficheros dentro de esa carpeta — nunca fuera, "
                "ni siquiera con «..» o enlaces simbólicos que apunten fuera."
            )

        if st.button("💾 Guardar configuración", width="stretch", type="primary"):
            _save_cfg("IA_NAME", ia_name)
            _save_cfg("SYSTEM_PROMPT", system_prompt)
            _save_cfg("RAG_N_RESULTS", int(rag_n))
            _save_cfg("RAG_SCORE_THRESHOLD", float(rag_thresh))
            _save_cfg("CHUNK_SIZE", int(chunk_size))
            _save_cfg("CHUNK_OVERLAP", int(chunk_overlap))
            _save_cfg("OLLAMA_API_URL", ollama_url)
            _save_cfg("OPENROUTER_API_KEY", or_key)
            _save_cfg("HUGGINGFACE_API_TOKEN", hf_token)
            _save_cfg("LLAMACPP_N_CTX", int(llamacpp_ctx))
            _save_cfg("LLAMACPP_MAX_TOKENS", int(llamacpp_tokens))
            _save_cfg("AGENT_MAX_ITERATIONS", int(agent_max_iter))
            _save_cfg("AGENT_TOOL_TIMEOUT", int(agent_tool_timeout))
            _save_cfg("AGENT_RUN_TIMEOUT", int(agent_run_timeout))
            _save_cfg("AGENT_MAX_OUTPUT_CHARS", int(agent_max_chars))
            _save_cfg("AGENT_CODE_TOOL_MODE", agent_code_mode)
            _save_cfg("AGENT_FILES_ROOT", agent_files_root)
            st.success("✅ Configuración guardada correctamente.")


if __name__ == "__main__":
    main()
