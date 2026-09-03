"""Helpers de presentacion del chat en Streamlit."""
import streamlit as st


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
