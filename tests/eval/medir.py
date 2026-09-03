"""Ejecuta la evaluacion e imprime MRR@5 (primaria), recall@1 y recall@5.

Requiere Ollama en marcha.
Uso: .venv/bin/python -m tests.eval.medir
     .venv/bin/python -m tests.eval.medir --baseline-historico   (ver mas abajo)
"""
import sys
import warnings

warnings.filterwarnings("ignore")

from src.services.retrieval import Recuperador  # noqa: E402
from tests.eval.arnes import indexar_corpus_de_prueba, metricas  # noqa: E402


def construir_recuperador_actual(managers):
    """Adaptador de `src.services.retrieval.Recuperador` al contrato
    (pregunta, corpus, k) -> [fuentes] que espera `metricas()`.

    Ruta PRIMARIA de medicion desde la Task 9 (Ruling L): pasa por el
    `Recuperador` real de produccion, no por una reimplementacion de su
    logica. Antes de la Task 9 esta funcion reimplementaba la recuperacion
    a mano (ver `construir_recuperador_baseline_historico` mas abajo); esa
    reimplementacion era fiel a produccion hasta la Task 6 inclusive, pero
    divergio en la Task 9 cuando se retiro el fallback silencioso del
    umbral en `Recuperador.recuperar()` sin tocar la copia de aqui. El
    resultado era un instrumento que seguia certificando el comportamiento
    ANTERIOR mientras produccion ya habia cambiado -- exactamente el tipo
    de defecto que este instrumento existe para impedir en el sistema bajo
    prueba. Se devuelve una lista vacia de fuentes cuando el
    `RetrievalResult` viene vacio (sin relevancia o degradado): no hay
    fallback que reponer aqui, el vacio es la respuesta honesta.
    """
    recuperador = Recuperador(managers)

    def recuperar(pregunta, corpus, k):
        resultado = recuperador.recuperar(pregunta, corpus, k=k)
        return [h.source for h in resultado.hits]

    return recuperar


def construir_recuperador_baseline_historico(managers):
    """Replica manual de la logica de recuperacion PRE-Task 9, fallback de
    umbral incluido. NO es la ruta primaria de medicion.

    Escrita en la Task 3 para reproducir el sistema anterior a cualquier
    cambio de este plan. Fue equivalente a produccion hasta la Task 6
    inclusive (mismo camino denso, mismo umbral, mismo fallback), por lo
    que los numeros historicos medidos con ella (MRR@5 = 0.9167 en el
    baseline, 0.9222 tras el troceado por corpus -- ver
    docs/superpowers/evals/) siguen siendo validos y comparables entre si.
    Se conserva bajo este nombre explicito solo para poder reproducir esa
    linea base historica bajo demanda; usar `construir_recuperador_actual`
    para medir el comportamiento real de la aplicacion.

    ChromaManager.get_context_from_query() devuelve un str con los textos
    pegados y TIRA los metadatos, asi que no se puede medir a traves de el.
    Se llama al mismo similarity_search_with_relevance_scores subyacente y
    se leen las fuentes ANTES de que el join las descarte.
    """
    import src.config as cfg

    def recuperar(pregunta, corpus, k):
        vs = managers[corpus].vectorstore
        resultados = vs.similarity_search_with_relevance_scores(pregunta, k=k)
        relevantes = [d for d, s in resultados if s > cfg.RAG_SCORE_THRESHOLD]
        if not relevantes and resultados:          # el fallback silencioso historico (retirado en Task 9)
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


def _constructor_segun_argv(argv):
    """Elige que funcion constructora de recuperador usar segun los
    argumentos de linea de comandos.

    Vive fuera de `main()` a proposito: la Task 9 (Ruling L) fue
    encontrada divergiendo de produccion porque `medir.py` reimplementaba
    la logica de recuperacion a mano; para que esa divergencia no pueda
    colarse de nuevo sin que un test lo note, un test estructural
    (`tests/unit/test_capas.py::test_main_de_medir_no_usa_la_replica_historica`)
    verifica que el CUERPO de `main()` nunca nombra
    `construir_recuperador_baseline_historico` -- solo delega en esta
    funcion, que es la unica que conoce ambos nombres. Asi el flag
    `--baseline-historico` (Ruling M / hallazgo "bajo demanda no
    ejercitado") sigue siendo real y invocable sin que main() adopte la
    replica como su ruta por defecto ante cualquier refactor futuro.
    """
    if "--baseline-historico" in argv:
        return construir_recuperador_baseline_historico, "REPLICA HISTORICA (fallback de umbral incluido, Task 3)"
    return construir_recuperador_actual, "RECUPERADOR REAL (Recuperador.recuperar, ruta primaria)"


def main():
    managers = indexar_corpus_de_prueba()
    constructor, etiqueta = _constructor_segun_argv(sys.argv[1:])
    print(f"Camino medido: {etiqueta}")
    print()
    resumen, detalle = metricas(constructor(managers), k=5)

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
