"""Helpers de presentacion del chat en Streamlit."""
import streamlit as st


def etiqueta_score(score: float) -> str:
    """Texto legible para el score de un fragmento recuperado en el
    expander de fragmentos de la pestaña Chatear.

    La decision es POR HIT, no por el flag `degradado` del RetrievalResult
    fusionado (ver src.services.retrieval.fusionar_resultados_por_corpus):
    si un corpus degrada y otro no, el resultado fusionado puede llevar
    hits con score real junto a hits centinela, y etiquetarlos todos igual
    presentaria mediciones reales como si no fueran fiables -- el defecto
    espejo del que esta tarea (Task 10) existe para arreglar.
    `Recuperador.recuperar` usa 0.0 exactamente como centinela cuando el
    fallback de excepcion no pudo puntuar; `filtrar_por_umbral` exige
    score > umbral (0.03 calibrado) para que un hit pase el filtro real, asi
    que ese hit nunca puede tener score exactamente 0.0 -- la comprobacion
    es exacta, sin falsos positivos ni negativos."""
    if score == 0.0:
        return "sin puntuar (modo degradado)"
    return f"score {score:.4f}"


def on_message(query_text, response, elapsed_time, history_manager=None, conversation_id=None):
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    user_msg = {"role": "user", "content": query_text}
    assistant_msg = {"role": "assistant", "content": response, "elapsed_time": elapsed_time}

    st.session_state.chat_history.append(user_msg)
    st.session_state.chat_history.append(assistant_msg)

    if history_manager and conversation_id is not None:
        history_manager.save_message(conversation_id, user_msg["role"], user_msg["content"])
        history_manager.save_message(
            conversation_id, assistant_msg["role"], assistant_msg["content"], elapsed_time
        )


def show_chat_history():
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    for message in st.session_state.chat_history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message["role"] == "assistant" and message.get("elapsed_time"):
                st.caption(f"respondido en {message['elapsed_time']} segundos")
