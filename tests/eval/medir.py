"""Ejecuta la evaluacion e imprime MRR@5 (primaria), recall@1 y recall@5.

Requiere Ollama en marcha. Uso: .venv/bin/python -m tests.eval.medir
"""
import warnings

warnings.filterwarnings("ignore")

from tests.eval.arnes import indexar_corpus_de_prueba, metricas  # noqa: E402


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


def _desglose_por_corpus(detalle):
    """MRR@5 calculado por separado dentro de cada corpus (notas/codigo).

    metricas() ya calcula el rango de cada pregunta en una unica pasada; esto
    solo reagrupa ese detalle por corpus para ver si el troceado propio de
    cada uno (ver cfg.CORPORA) mueve la aguja de forma distinta en notas que
    en codigo.
    """
    por_corpus = {}
    for fila in detalle:
        por_corpus.setdefault(fila["corpus"], []).append(fila)

    resumen = {}
    for corpus, filas in por_corpus.items():
        n = len(filas)
        suma_inversos = sum((1.0 / f["rango"]) if f["rango"] else 0.0 for f in filas)
        resumen[corpus] = {"mrr": suma_inversos / n, "n": n}
    return resumen


def main():
    managers = indexar_corpus_de_prueba()
    resumen, detalle = metricas(construir_recuperador_actual(managers), k=5)

    for fila in detalle:
        rango = fila["rango"] if fila["rango"] is not None else "-"
        # "esperada=" y "recuperadas=" van explicitos: un guion (fallo) junto a
        # un simple "->" se leia como si esa fuente SI se hubiera recuperado,
        # cuando es precisamente la que falto.
        print(
            f"rango {rango!s:<4} [{fila['corpus']:>6}] {fila['pregunta'][:40]:<40} "
            f"esperada={fila['esperada']:<32} recuperadas={fila['recuperadas'][:3]}"
        )

    print()
    print(f"MRR@5    = {resumen['mrr']:.4f}   <- metrica primaria")
    print(f"recall@1 = {resumen['recall_1']:.2%}")
    print(f"recall@5 = {resumen['recall_k']:.2%}  (guardia de regresion)")

    print()
    print("Desglose por corpus:")
    for corpus, m in _desglose_por_corpus(detalle).items():
        fragmentos = managers[corpus].count_documents()
        print(f"  {corpus:<6} MRR@5 = {m['mrr']:.4f}  ({m['n']} preguntas, {fragmentos} fragmentos indexados)")


if __name__ == "__main__":
    main()
