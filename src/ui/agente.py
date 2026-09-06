"""Piezas de la pestaña "Agente" que se pueden mirar por separado.

`avisos_de_herramientas` es una funcion pura (decide QUE avisar) y vive aqui
porque lo que decide son mensajes de interfaz; el resto del modulo si pinta.
"""
import json
from typing import Any, Dict, List, Tuple

import streamlit as st

HERRAMIENTAS_DISPONIBLES = [
    "rag",
    "web_search",
    "web_fetch",
    "code_exec",
    "listar_documentos",
    "buscar_en_historial",
    "leer_fichero",
    "guardar_nota",
]

HERRAMIENTAS_POR_DEFECTO = ["rag", "web_search", "web_fetch"]


def avisos_de_herramientas(
    seleccionadas: List[str], raiz_ficheros: str
) -> List[Tuple[str, str]]:
    """Avisos que corresponden a la seleccion actual, como (nivel, texto).

    El nivel es el nombre del metodo de Streamlit que lo pinta ("warning",
    "caption"), de modo que quien llama no tiene que traducir nada.
    """
    avisos: List[Tuple[str, str]] = []
    if "code_exec" in seleccionadas:
        avisos.append((
            "warning",
            "⚠️ code_exec ejecuta Python real con los permisos del sistema "
            "operativo (sin sandbox de filesystem/red). Cada ejecución exige "
            "tu confirmación manual antes de correr.",
        ))
    if "leer_fichero" in seleccionadas and not raiz_ficheros:
        avisos.append((
            "warning",
            "⚠️ leer_fichero está seleccionada pero no hay ninguna carpeta "
            "configurada en AGENT_FILES_ROOT (pestaña Configuración). Sin "
            "eso, la herramienta no se activará.",
        ))
    if "guardar_nota" in seleccionadas:
        avisos.append((
            "caption",
            "📝 guardar_nota solo propone la nota — se guarda e indexa "
            "tras tu confirmación manual.",
        ))
    return avisos


def pintar_avisos(contenedor, avisos: List[Tuple[str, str]]) -> None:
    """Vuelca los avisos en un contenedor de Streamlit (st.sidebar, st, ...)."""
    for nivel, texto in avisos:
        getattr(contenedor, nivel)(texto)


def render_historial_agente(historial: List[Dict[str, Any]], max_chars: int) -> None:
    """Pinta el historial del agente, incluidos los pasos role="tool"."""
    for mensaje in historial:
        rol = mensaje["role"]
        if rol == "tool":
            try:
                datos = json.loads(mensaje["content"])
            except (TypeError, ValueError):
                # Un registro corrupto se muestra en crudo en vez de tumbar la
                # pagina entera: el resto del historial sigue siendo util.
                datos = {"tool": "?", "input": {}, "output": mensaje["content"]}
            with st.expander(f"🔧 {datos.get('tool', 'tool')}", expanded=False):
                st.json(datos.get("input", {}))
                st.text(str(datos.get("output", ""))[:max_chars])
        else:
            with st.chat_message(rol):
                st.markdown(mensaje["content"])


def confirmar_propuesta_de_codigo(history_db, conv_id: int, timeout: int) -> None:
    """Dialogo de confirmacion del codigo propuesto por el agente.

    El agente nunca ejecuta: deja la propuesta en session_state y es este
    dialogo, y solo el, quien puede lanzarla.
    """
    from src.tools.system_tools import run_python_sandboxed

    if not st.session_state.get("pending_code_proposal"):
        return

    st.markdown("#### 🐍 Código propuesto por el agente")
    st.code(st.session_state.pending_code_proposal, language="python")
    st.caption(
        "Se ejecutará en un subproceso con permisos del sistema operativo del "
        "usuario, sin acceso a tus API keys ni otras variables de entorno, "
        f"con un timeout de {timeout}s. No hay sandbox de "
        "filesystem/red — no confirmes código que no entiendas."
    )
    col1, col2 = st.columns(2)
    with col1:
        if st.button("▶️ Ejecutar", width="stretch", type="primary"):
            with st.spinner("Ejecutando..."):
                resultado, directorio = run_python_sandboxed(
                    st.session_state.pending_code_proposal
                )
            history_db.save_message(
                conv_id,
                "assistant",
                f"**Resultado de la ejecución confirmada** (directorio: `{directorio}`):\n"
                f"```\n{resultado}\n```",
            )
            st.session_state.pending_code_proposal = None
            st.rerun()
    with col2:
        if st.button("✖️ Cancelar", width="stretch"):
            history_db.save_message(
                conv_id, "assistant", "Ejecución cancelada por el usuario."
            )
            st.session_state.pending_code_proposal = None
            st.rerun()


def confirmar_propuesta_de_nota(history_db, conv_id: int, directorio_docs, indexar) -> None:
    """Dialogo de confirmacion de la nota propuesta por el agente."""
    from src.tools.note_tools import confirmar_nota

    propuesta = st.session_state.get("pending_note_proposal")
    if not propuesta:
        return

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
                mensaje = confirmar_nota(
                    propuesta.get("titulo", ""),
                    propuesta.get("contenido", ""),
                    directorio_docs,
                    indexar,
                )
            history_db.save_message(conv_id, "assistant", mensaje)
            st.session_state.pending_note_proposal = None
            st.rerun()
    with col2:
        if st.button("✖️ Cancelar", key="btn_cancelar_nota"):
            history_db.save_message(
                conv_id, "assistant", "Guardado de nota cancelado por el usuario."
            )
            st.session_state.pending_note_proposal = None
            st.rerun()
