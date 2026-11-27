import os
import src.config as cfg
from src.ui.rendimiento import mostrar_rendimiento
import streamlit as st
from src.models.model import ModelManager
from src.models.query import Query
from typing import List, Dict, Optional
from src.services.ingest import add_documents
from src.services.vectors import ChromaManager
from src.utils import ollama_host, recursos



class View:
    """Clase que maneja la interfaz de usuario y maneja el modelo seleccionado"""

    def __init__(self, model_manager: ModelManager) -> list:
        self._model_manager = model_manager
        self._current_model_name: str = None
        self._current_temperature: float = None
        self._max_history: int = None
        self._current_provider: str = cfg.LLM_PROVIDER

    def _seleccion_servidor_ollama(self):
        """Selector Local / Remoto de Ollama. Devuelve (invalido, ip_a_guardar).

        Local es el valor de cada sesion nueva: el modo no se persiste, solo
        la ultima IP (cfg.OLLAMA_REMOTE_HOST). El servidor activo se deja en
        st.session_state["ollama_host_activo"] -- main.py lo copia a
        cfg.OLLAMA_HOST_ACTIVO al empezar cada ejecucion -- y tambien en cfg
        para que lo vea el resto de esta misma ejecucion.

        `invalido` es True si se eligio Remoto sin una direccion valida. NO
        se cae a local en silencio: el usuario creeria estar usando el
        servidor y estaria usando esta maquina. El llamador deja la lista de
        modelos vacia, y con ella el boton de carga deshabilitado.
        """
        activo = st.session_state.get("ollama_host_activo")
        modo = st.radio(
            "Servidor Ollama:",
            options=["Local", "Remoto"],
            index=1 if activo else 0,
            horizontal=True,
            key="ollama_modo",
        )
        host, invalido, ip_nueva = None, False, None
        if modo == "Remoto":
            texto = st.text_input(
                "IP o dirección del servidor:",
                value=cfg.OLLAMA_REMOTE_HOST or "",
                key="ollama_ip",
                placeholder="ej. 192.168.1.50",
            )
            host = ollama_host.normalizar_host(texto)
            if host is None:
                invalido = True
                if (texto or "").strip():
                    st.error("Dirección no válida. Usa una IP o nombre, con puerto opcional.")
                else:
                    st.info("Escribe la IP del servidor Ollama.")
            else:
                st.caption(f"Servidor: {host}")
                if st.button("🔌 Probar conexión", key="ollama_probar"):
                    ok, detalle = ollama_host.probar_conexion(host)
                    (st.success if ok else st.error)(detalle)
                if host != cfg.OLLAMA_REMOTE_HOST:
                    ip_nueva = host
        st.session_state["ollama_host_activo"] = host
        cfg.OLLAMA_HOST_ACTIVO = host
        return invalido, ip_nueva

    def show_model_selection(self, is_model_loaded: bool = False, loaded_model_name: str = None,
                             solo_con_tools: bool = False,
                             metricas_ultima=None, rendimiento_db=None) -> dict:
        """Muestra los controles de configuración del modelo (sin expander — se llama desde dentro de uno).

        `solo_con_tools`: si True, la lista se filtra a los modelos que
        declaran la capacidad 'tools' (ver src.models.capacidades). Lo usa
        la pestaña Agente; la pestaña Chatear no lo necesita porque un
        modelo de chat sin herramientas es perfectamente valido ahi.

        Para openrouter hay ademas una casilla "Solo modelos gratuitos" en
        pantalla (no un parametro de esta funcion): filtra por precio real
        (ver src.models.openrouter._es_gratis), no persiste entre sesiones
        y no aparece para ollama ni huggingface."""
        _providers = ["ollama", "huggingface", "openrouter"]
        _provider_index = _providers.index(self._current_provider) if self._current_provider in _providers else 0
        self._current_provider = st.radio(
            "Proveedor:",
            options=_providers,
            index=_provider_index,
            horizontal=True,
        )

        servidor_invalido, ollama_ip_nueva = False, None
        if self._current_provider == "ollama":
            servidor_invalido, ollama_ip_nueva = self._seleccion_servidor_ollama()

        # "Solo modelos gratuitos" solo tiene sentido para openrouter: es
        # el unico proveedor con precio consultable (ver
        # src.models.openrouter._es_gratis). No persiste entre sesiones a
        # proposito -- sin `value=` explicito, arranca desmarcada en cada
        # inicio de la app, igual que solo_con_tools no se guarda en
        # config. La key incluye solo_con_tools porque es la unica senal
        # que distingue, dentro de esta funcion, si la llama la pestaña
        # Chatear (False) o la pestaña Agente (True); sin una key distinta
        # las dos casillas compartirian el mismo valor en session_state,
        # igual que le pasaria a los selectbox de mas abajo si usaran la
        # misma key en las dos pestañas.
        solo_gratis = False
        if self._current_provider == "openrouter":
            solo_gratis = st.checkbox(
                "Solo modelos gratuitos",
                key=f"openrouter_solo_gratis_{solo_con_tools}",
            )

        if servidor_invalido:
            # Remoto sin direccion valida: preguntar ahora listaria los
            # modelos de esta maquina y los presentaria como los del servidor.
            available_models = []
        else:
            available_models = self._model_manager.get_available_models(
                self._current_provider, solo_con_tools=solo_con_tools, solo_gratis=solo_gratis
            )
        if solo_con_tools and self._current_provider == "ollama" and not available_models and not servidor_invalido:
            # Lista filtrada vacia por dos motivos muy distintos: o bien
            # Ollama respondio con modelos pero ninguno declara 'tools', o
            # bien no se pudo listar ningun modelo (servicio caido,
            # `ollama` no encontrado). Solo el primero justifica el aviso
            # sobre la capacidad 'tools'; en el segundo, ese aviso seria
            # falso en las dos afirmaciones que hace (no se consulto
            # metadato alguno, y `ollama pull` tampoco va a funcionar).
            modelos_sin_filtrar = self._model_manager.get_available_models(
                self._current_provider, solo_con_tools=False
            )
            if modelos_sin_filtrar:
                st.warning(
                    "Ningún modelo de Ollama declara la capacidad 'tools'. "
                    "Descarga uno que la soporte, por ejemplo: ollama pull llama3.2"
                )
            else:
                st.warning(
                    "No se pudo listar ningún modelo de Ollama. Puede que el "
                    "servicio no esté en marcha: comprueba `ollama serve` y "
                    "que `ollama list` responda."
                )

        if self._current_provider == "ollama":
            selected_model = st.selectbox(
                "Modelo (Ollama):",
                options=available_models,
                key="selected_model_ollama",
            )
        elif self._current_provider == "huggingface":
            selected_model = st.selectbox(
                "Modelo (HuggingFace):",
                options=available_models,
                key="selected_model_hf_list",
            )
        else:
            selected_model = st.selectbox(
                "Modelo (OpenRouter):",
                options=available_models,
                key="selected_model_openrouter",
            )
            custom_model = st.text_input(
                "...o escribe un Model ID personalizado:",
                key="openrouter_custom",
                placeholder="ej. openai/gpt-4o",
            )
            if custom_model:
                selected_model = custom_model

            # getattr, no acceso directo: openrouter_en_vivo solo existe en
            # el ModelManager real (lo pone _get_openrouter_models tras
            # consultar src.models.openrouter). None cubre tanto "no se
            # sabe" (atributo ausente) como "aun no se ha consultado"; en
            # ningun caso se calla que la lista pueda ser el fallback.
            en_vivo = getattr(self._model_manager, "openrouter_en_vivo", None)
            if en_vivo is False:
                st.caption(
                    "⚠️ No se pudo consultar el catálogo de OpenRouter: "
                    "esta es la lista de reserva, puede estar desactualizada."
                )

        # Visor de RAM y modelos cargados (Feature 1): nace de un cuelgue real
        # en el que Ollama mantuvo dos modelos cargados a la vez y el sistema
        # empezo a hacer swap. Un numero de RAM libre no lo hubiera evitado;
        # ver que modelos estan cargados si, asi que se muestra siempre, no
        # solo cuando algo va mal.
        remoto = ollama_host.host_activo() is not None
        if remoto:
            # psutil mide ESTA maquina; con el modelo en el servidor ese
            # numero no dice nada de donde se carga.
            st.caption("🧠 RAM: la del servidor remoto, no medible desde aquí")
        else:
            disponible_gb, total_gb = recursos.memoria_sistema()
            st.caption(f"🧠 RAM: {disponible_gb:.1f} GB libres de {total_gb:.1f} GB")

        modelos = recursos.modelos_cargados()
        if modelos is None:
            # None (no []) es la senal de "no se pudo preguntar a Ollama",
            # distinta de "se pregunto y no hay ninguno" (ver
            # src/utils/recursos.py). Decirlo tal cual evita afirmar algo
            # que no se sabe.
            st.caption("📦 Ollama: no se pudo consultar los modelos cargados")
        elif not modelos:
            st.caption("📦 Ollama: sin modelos cargados")
        else:
            texto_modelos = " · ".join(f"{nombre} ({tamano:.1f} GB)" for nombre, tamano in modelos)
            st.caption(f"📦 Ollama: {texto_modelos}")

        # Visor de rendimiento: misma pregunta que el de RAM -- que esta
        # haciendo el modelo que tengo cargado -- asi que va en el mismo
        # sitio. Opcional: si no se le pasa la base, no se pinta nada.
        if rendimiento_db is not None:
            mostrar_rendimiento(st, metricas_ultima, rendimiento_db)

        params = st.text_input("Temperatura:", value=str(cfg.DEFAULT_TEMPERATURE))
        # Max History solo lo usa la pestaña Chatear (main.py lee
        # view._max_history al construir el historial de la conversacion);
        # la pestaña Agente pasa siempre limit=200 y nunca lee este
        # atributo. Ofrecerlo tambien ahi prometeria un control que no hace
        # nada -- mismo defecto que ya resuelven, de forma condicional,
        # solo_con_tools y la casilla "Solo modelos gratuitos" mas arriba;
        # solo_con_tools es aqui, igual que alli, la unica senal que
        # distingue Chatear (False) de Agente (True).
        MAX_HISTORY = None
        if not solo_con_tools:
            MAX_HISTORY = st.number_input(
                "Max History", min_value=1, max_value=10, value=cfg.DEFAULT_MAX_HISTORY, step=1
            )
        # `not selected_model` cubre tanto None (nada elegido, p.ej. lista
        # filtrada vacia) como "" (custom_model de OpenRouter borrado tras
        # escribirlo): sin esto el boton quedaba activo y pulsarlo llamaba a
        # la sonda con model_name=None, mostrando un error desconcertante
        # sobre un modelo llamado "None" en vez de pedir elegir uno.
        load_disabled = not selected_model or (is_model_loaded and selected_model == loaded_model_name)
        load_button = st.button("🚀 Cargar Modelo", width="stretch", disabled=load_disabled)

        unload_button = False
        if is_model_loaded:
            unload_button = st.button(
                "📥 Descargar Modelo",
                width="stretch",
                type="primary",
            )

        if selected_model:
            self._current_model_name = selected_model
            self._current_temperature = float(params)
            if MAX_HISTORY is not None:
                self._max_history = int(MAX_HISTORY)

        return {"load": load_button, "unload": unload_button, "ollama_ip_nueva": ollama_ip_nueva}

    def show_docs_rag(self, managers: Dict[str, ChromaManager]) -> None:
        """Muestra la lista de documentos y permite subir nuevos o eliminar existentes.

        `managers` es el diccionario corpus -> ChromaManager (ver
        src.config.CORPORA: hoy "notas" y "codigo"). RULING J (Task 10): la
        ingesta reparte los documentos entre las colecciones merlyn_notas /
        merlyn_codigo segun su extension (src.services.troceado.corpus_para);
        antes esta vista listaba y borraba contra un ChromaManager() por
        defecto que apuntaba a la coleccion antigua personal_asystant, asi
        que un documento recien indexado no aparecia aqui y no se podia
        borrar. Se muestra a que corpus pertenece cada fuente porque ahora
        es informacion real: dos corpus, troceado distinto, coleccion
        distinta."""
        st.title("📁 Upload New Data To Agent")

        total_docs = sum(manager.count_documents() for manager in managers.values())
        st.write(f"**Total chunks in database:** {total_docs}")

        # Cada corpus se muestra siempre, tenga o no documentos: un corpus
        # vacio omitido en silencio se lee como un descuido, no como un
        # hecho constatado (el agente ya no calla esto -- ver
        # src.tools.corpus_tools.listar_documentos, que reutiliza la misma
        # pareja get_unique_sources()/count_documents() de ChromaManager).
        for corpus, manager in managers.items():
            fragmentos = manager.count_documents()
            st.write(f"### Corpus «{corpus}» ({fragmentos} fragmentos):")
            sources = manager.get_unique_sources()
            if not sources:
                st.info(f"Sin documentos en el corpus «{corpus}».")
                continue
            for source in sources:
                # Las fuentes se guardan como rutas absolutas; se muestra
                # solo el nombre de fichero, mas legible para el usuario.
                nombre = os.path.basename(source)
                col1, col2 = st.columns([0.8, 0.2])
                with col1:
                    st.markdown(f"- 📄 {nombre}")
                with col2:
                    if st.button("🗑️", key=f"del_{corpus}_{source}"):
                        if manager.delete_source(source):
                            st.success(f"Eliminado: {nombre}")
                            st.rerun()
                        else:
                            st.error(f"Error al eliminar {nombre}")

        st.markdown("---")

        uploaded_files = st.file_uploader(
            "Selecciona archivos para añadir a la base de conocimientos",
            type=["pdf", "docx", "txt", "md"],
            accept_multiple_files=True
        )

        if st.button("Index Documents"):
            status_container = st.status("Iniciando procesamiento...", expanded=True)
            progress_bar = st.progress(0)

            def update_ui(message, progress):
                status_container.write(message)
                progress_bar.progress(progress)

            try:
                if uploaded_files:
                    add_documents(uploaded_files=uploaded_files, progress_callback=update_ui)
                else:
                    add_documents(progress_callback=update_ui)

                status_container.update(label="¡Indexación completada!", state="complete", expanded=False)
                st.success("Base de conocimientos actualizada correctamente.")
                st.rerun()
            except Exception as e:
                status_container.update(label="Error en el procesamiento", state="error")
                st.error(f"Se produjo un error: {e}")
            


def QueryChatForm():
    """Muestra el formulario de consulta"""
    # Crea un input chat
    query_text = st.chat_input(
        "Ingrese su pregunta:",
        accept_file="multiple",
        file_type=["pdf", "docx", "txt", "md"],
        key="query_input",
        
    )

    if query_text:
        query = Query(query_text=query_text)
        return query