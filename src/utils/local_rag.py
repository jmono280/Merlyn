from langchain_community.document_loaders import (
    PyPDFLoader,
    TextLoader,
    CSVLoader,
    Docx2txtLoader,
    JSONLoader,
    UnstructuredMarkdownLoader
)
from src.services.vectors import ChromaManager
import os
import streamlit as st

# Ruta absoluta para evitar problemas según el CWD de lanzamiento
_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
docs_directory = os.path.join(_project_root, "documents")

# Supported file types and their corresponding loaders
LOADERS = {
    ".pdf": PyPDFLoader,
    ".txt": TextLoader,
    ".csv": CSVLoader,
    ".docx": Docx2txtLoader,
    ".md": UnstructuredMarkdownLoader,
}

def load_document(file_path):
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".json":
        # JSONLoader requires a jq_schema
        loader = JSONLoader(file_path=file_path, jq_schema=".[]", text_content=False)
    elif ext in LOADERS:
        loader = LOADERS[ext](file_path)
    else:
        # Default to TextLoader for unknown but potentially text-based files
        loader = TextLoader(file_path)
    
    try:
        return loader.load()
    except Exception as e:
        print(f"Error loading {file_path}: {e}")
        return []

def add_documents(chroma: ChromaManager = None, uploaded_files=None, progress_callback=None):
    if chroma is None:
        chroma = ChromaManager()

    if not os.path.exists(docs_directory):
        os.makedirs(docs_directory)
        print(f"Created directory {docs_directory}.")

    # Save uploaded files if provided
    if uploaded_files:
        if progress_callback: progress_callback(f"Guardando {len(uploaded_files)} archivos...", 0.05)
        for uploaded_file in uploaded_files:
            file_path = os.path.join(docs_directory, uploaded_file.name)
            with open(file_path, "wb") as f:
                f.write(uploaded_file.getbuffer())

    all_docs = []

    # Obtener archivos para procesar
    files_to_process = [f for f in os.listdir(docs_directory) if not os.path.isdir(os.path.join(docs_directory, f))]
    total_files = len(files_to_process)

    # Iterate over files in the specified directory
    for i, filename in enumerate(files_to_process):
        file_path = os.path.join(docs_directory, filename)

        if progress_callback:
            progreso_lectura = 0.05 + (0.15 * ((i + 1) / total_files))
            progress_callback(f"Leyendo archivo ({i+1}/{total_files}): {filename}", progreso_lectura)

        docs = load_document(file_path)

        # Ensure metadata has the source filename
        for doc in docs:
            if "source" not in doc.metadata:
                doc.metadata["source"] = filename

        all_docs.extend(docs)

    if all_docs:
        chroma.add_documents(docs=all_docs, progress_callback=progress_callback)
    else:
        if progress_callback: progress_callback("No se encontraron documentos válidos.", 1.0)


def reset_database(chroma: ChromaManager = None):
    if chroma is None:
        chroma = ChromaManager()
    chroma.delete()


def on_message(query_text, response, elapsed_time, history_manager=None, conversation_id=None):
    if 'chat_history' not in st.session_state:
        st.session_state.chat_history = []

    user_msg = {"role": "user", "content": query_text}
    assistant_msg = {"role": "assistant", "content": response, "elapsed_time": elapsed_time}

    st.session_state.chat_history.append(user_msg)
    st.session_state.chat_history.append(assistant_msg)

    if history_manager and conversation_id is not None:
        history_manager.save_message(conversation_id, user_msg["role"], user_msg["content"])
        history_manager.save_message(conversation_id, assistant_msg["role"], assistant_msg["content"], elapsed_time)


def show_chat_history():
    if 'chat_history' not in st.session_state:
        st.session_state.chat_history = []

    for message in st.session_state.chat_history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message["role"] == "assistant" and message.get("elapsed_time"):
                st.caption(f"respondido en {message['elapsed_time']} segundos")


if __name__ == "__main__":
    print("1. ADD documents from 'documents' folder")
    print("2. RESET database")
    action_index = input("Select action (1/2): ")
    
    if action_index == "1":
        add_documents()
    elif action_index == "2":
        reset_database()
