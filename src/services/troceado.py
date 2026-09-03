"""Enrutado de fichero a corpus y troceado consciente del tipo de contenido."""
import os

from langchain_text_splitters import Language, RecursiveCharacterTextSplitter

import src.config as cfg

# Tabla explicita: nada de inferir el lenguaje. Verificado contra
# langchain_text_splitters: los 11 miembros de Language existen.
EXTENSIONES_CODIGO = {
    ".py": Language.PYTHON,
    ".js": Language.JS,
    ".ts": Language.TS,
    ".java": Language.JAVA,
    ".go": Language.GO,
    ".rs": Language.RUST,
    ".rb": Language.RUBY,
    ".php": Language.PHP,
    ".cpp": Language.CPP,
    ".c": Language.C,
    ".cs": Language.CSHARP,
}


def corpus_para(ruta: str) -> str:
    """'codigo' si la extension es de un lenguaje conocido, 'notas' en caso contrario."""
    extension = os.path.splitext(ruta)[1].lower()
    return "codigo" if extension in EXTENSIONES_CODIGO else "notas"


def splitter_para(ruta: str):
    corpus = corpus_para(ruta)
    ajustes = cfg.CORPORA[corpus]
    comunes = {
        "chunk_size": ajustes["chunk_size"],
        "chunk_overlap": ajustes["chunk_overlap"],
        "add_start_index": True,
    }
    if corpus == "codigo":
        lenguaje = EXTENSIONES_CODIGO[os.path.splitext(ruta)[1].lower()]
        return RecursiveCharacterTextSplitter.from_language(lenguaje, **comunes)
    return RecursiveCharacterTextSplitter(**comunes)


def trocear(docs, ruta: str):
    return splitter_para(ruta).split_documents(docs)
