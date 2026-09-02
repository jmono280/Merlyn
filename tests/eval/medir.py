"""Ejecuta la evaluacion e imprime recall@5. Requiere Ollama en marcha.

Uso: .venv/bin/python -m tests.eval.medir
"""
import warnings

warnings.filterwarnings("ignore")

from tests.eval.arnes import indexar_corpus_de_prueba, recall_en_k  # noqa: E402


def construir_recuperador_actual(managers):
    """Replica exactamente la ruta de recuperacion de hoy.

    ChromaManager.get_context_from_query() devuelve un str con los textos
    pegados y TIRA los metadatos, asi que no se puede medir a traves de el.
    Se llama al mismo similarity_search_with_relevance_scores subyacente y se
    leen las fuentes ANTES de que el join las descarte. Se replica tambien el
    fallback actual, para que el baseline mida el comportamiento real.
    """
    import src.config as cfg

    def recuperar(pregunta, corpus, k):
        vs = managers[corpus].vectorstore
        resultados = vs.similarity_search_with_relevance_scores(pregunta, k=k)
        relevantes = [d for d, s in resultados if s > cfg.RAG_SCORE_THRESHOLD]
        if not relevantes and resultados:          # el fallback silencioso actual
            relevantes = [d for d, _ in resultados]
        return [d.metadata.get("source", "?") for d in relevantes]

    return recuperar


def main():
    managers = indexar_corpus_de_prueba()
    recall, detalle = recall_en_k(construir_recuperador_actual(managers), k=5)

    for fila in detalle:
        marca = "OK  " if fila["acierto"] else "FALLO"
        print(f"{marca} [{fila['corpus']:>6}] {fila['pregunta'][:52]:<52} -> {fila['recuperadas'][:3]}")

    print()
    print(f"recall@5 = {recall:.2%}  ({sum(f['acierto'] for f in detalle)}/{len(detalle)})")


if __name__ == "__main__":
    main()
