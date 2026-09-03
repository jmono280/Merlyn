"""Calibra RAG_SCORE_THRESHOLD contra el set dorado, sobre el Recuperador real.

Task 9 retira el fallback del umbral (ver src/services/retrieval.py): cuando
nada supera `cfg.RAG_SCORE_THRESHOLD`, el sistema ya NO devuelve los
resultados sin filtrar. Eso vuelve el umbral genuinamente activo por primera
vez, y el valor heredado (0.1) nunca se eligio contra el rango de scores real
de estos embeddings (medido en -0.0003..0.39, sin normalizar a [0,1] --
Chroma avisa de ello). Este script mide MRR@5 (metrica primaria), recall@1 y
recall@5 en una rejilla de candidatos y elige el que maximiza MRR@5,
prefiriendo el valor mas alto en caso de empate (filtra mas ruido).

A diferencia de tests/eval/medir.py (que fija el comportamiento ACTUAL para
detectar regresiones), este script pasa por `Recuperador.recuperar()` de
verdad: mide exactamente el codigo que corre en produccion, incluido el
fallback de excepcion conservado (Ruling K), no una reimplementacion.

Requiere Ollama en marcha. Uso: .venv/bin/python -m tests.eval.calibrar
"""
import warnings

warnings.filterwarnings("ignore")

import src.config as cfg  # noqa: E402
from src.services.retrieval import Recuperador  # noqa: E402
from tests.eval.arnes import indexar_corpus_de_prueba, metricas  # noqa: E402
from tests.eval.medir import _desglose_por_corpus  # noqa: E402

# Rejilla sobre el rango de scores medido (-0.0003..0.39). Incluye 0.1 (el
# valor heredado, arbitrario) para poder mostrar explicitamente la caida al
# retirar el fallback, antes de que la calibracion la recupere.
CANDIDATOS = [-0.05, -0.02, 0.0, 0.02, 0.05, 0.06, 0.08, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.39]


def _recuperador_para(managers, umbral):
    """Adaptador al contrato (pregunta, corpus, k) -> [fuentes] que espera
    `metricas()`, pasando por el `Recuperador` real -- no una reimplementacion
    del filtro.

    Devuelve tambien un contador mutable `vacios` que cuenta cuantas de las
    llamadas devolvieron un `RetrievalResult` sin hits. No es lo mismo que
    "rango None" en `metricas()`: una pregunta puede tener rango None porque
    el recuperador SI devolvio resultados pero ninguno era la fuente
    esperada. `vacios` cuenta especificamente las respuestas honestas de "no
    encontre nada relevante" (o degradadas y sin nada), que es el efecto
    directo de subir el umbral que esta tarea existe para calibrar.
    """
    cfg.RAG_SCORE_THRESHOLD = umbral
    recuperador = Recuperador(managers)
    vacios = {"n": 0}

    def recuperar(pregunta, corpus, k):
        resultado = recuperador.recuperar(pregunta, corpus, k=k)
        if not resultado.hits:
            vacios["n"] += 1
        return [h.source for h in resultado.hits]

    return recuperar, vacios


def main():
    managers = indexar_corpus_de_prueba()
    umbral_original = cfg.RAG_SCORE_THRESHOLD
    filas = []
    detalle_por_umbral = {}
    n_preguntas = None
    try:
        print(f"{'umbral':>8}  {'MRR@5':>8}  {'recall@1':>9}  {'recall@5':>9}  {'vacios':>8}")
        for umbral in CANDIDATOS:
            recuperar, vacios = _recuperador_para(managers, umbral)
            resumen, detalle = metricas(recuperar, k=5)
            n_preguntas = len(detalle)
            filas.append((umbral, resumen, vacios["n"]))
            detalle_por_umbral[umbral] = detalle
            print(
                f"{umbral:>+8.3f}  {resumen['mrr']:>8.4f}  "
                f"{resumen['recall_1']:>8.2%}  {resumen['recall_k']:>8.2%}  "
                f"{vacios['n']:>5d}/{n_preguntas}"
            )

        # Mejor MRR@5; en empate, el umbral mas alto (tupla compara mrr y
        # luego umbral, y max() se queda con la ultima aparicion del maximo
        # en caso de empate exacto porque recorre en orden creciente).
        mejor_umbral, mejor_resumen, mejor_vacios = max(filas, key=lambda f: (round(f[1]["mrr"], 6), f[0]))

        print()
        print(f"Elegido: umbral={mejor_umbral:+.3f}  MRR@5={mejor_resumen['mrr']:.4f}  "
              f"recall@1={mejor_resumen['recall_1']:.2%}  recall@5={mejor_resumen['recall_k']:.2%}  "
              f"vacios={mejor_vacios}/{n_preguntas}")
        print()
        print("Desglose por corpus con el umbral elegido:")
        for corpus, m in _desglose_por_corpus(detalle_por_umbral[mejor_umbral]).items():
            print(f"  {corpus:<6} MRR@5 = {m['mrr']:.4f}  ({m['n']} preguntas)")
    finally:
        cfg.RAG_SCORE_THRESHOLD = umbral_original


if __name__ == "__main__":
    main()
