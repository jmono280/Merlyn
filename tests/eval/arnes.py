"""Arnes de evaluacion de recuperacion. No necesita LLM: mide solo recuperacion."""
from pathlib import Path

import yaml
from langchain_core.documents import Document

from src.services.vectors import ChromaManager

RAIZ = Path(__file__).resolve().parents[1]
CORPUS = RAIZ / "fixtures" / "corpus"
GOLDEN = RAIZ / "golden" / "retrieval.yaml"

COLECCIONES_EVAL = {"notas": "eval_notas", "codigo": "eval_codigo"}


def cargar_set_dorado():
    return yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["preguntas"]


def indexar_corpus_de_prueba(chunk_size=500, chunk_overlap=50):
    """Indexa las fixtures en colecciones dedicadas y devuelve un manager por corpus.

    Los valores por defecto son los del sistema ACTUAL (cfg.CHUNK_SIZE=500,
    CHUNK_OVERLAP=50), para que el baseline mida lo que hay hoy.
    """
    managers = {}
    for corpus, coleccion in COLECCIONES_EVAL.items():
        manager = ChromaManager(collection_name=coleccion)
        try:
            manager.delete()  # arrancar siempre de cero: el numero debe ser reproducible
        except Exception:
            pass
        manager = ChromaManager(collection_name=coleccion)
        manager.chunk_size = chunk_size
        manager.chunk_overlap = chunk_overlap

        docs = []
        for ruta in sorted((CORPUS / corpus).iterdir()):
            docs.append(Document(
                page_content=ruta.read_text(encoding="utf-8"),
                metadata={"source": ruta.name},
            ))
        manager.add_documents(docs)
        managers[corpus] = manager
    return managers


def recall_en_k(recuperador, k=5):
    """Fraccion de preguntas cuya fuente esperada aparece entre las k recuperadas."""
    detalle = []
    aciertos = 0
    for entrada in cargar_set_dorado():
        fuentes = recuperador(entrada["pregunta"], entrada["corpus"], k)
        acerto = entrada["fuente_esperada"] in fuentes[:k]
        aciertos += int(acerto)
        detalle.append({
            "pregunta": entrada["pregunta"],
            "corpus": entrada["corpus"],
            "esperada": entrada["fuente_esperada"],
            "recuperadas": fuentes[:k],
            "acierto": acerto,
        })
    return aciertos / len(detalle), detalle
