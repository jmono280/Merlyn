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
from tests.eval.arnes import cargar_set_dorado, indexar_corpus_de_prueba, metricas  # noqa: E402
from tests.eval.medir import _desglose_por_corpus  # noqa: E402

# Rejilla sobre el rango de scores medido (-0.0003..0.39). Incluye 0.1 (el
# valor heredado, arbitrario) para poder mostrar explicitamente la caida al
# retirar el fallback, antes de que la calibracion la recupere.
CANDIDATOS = [-0.05, -0.02, 0.0, 0.02, 0.03, 0.05, 0.06, 0.08, 0.1, 0.15, 0.2, 0.25, 0.3, 0.35, 0.39]


def _recuperador_para(managers, umbral):
    """Adaptador al contrato (pregunta, corpus, k) -> [fuentes] que espera
    `metricas()`, pasando por el `Recuperador` real -- no una reimplementacion
    del filtro.

    Devuelve tambien dos contadores mutables:

    - `vacios`: cuantas de las llamadas devolvieron un `RetrievalResult` sin
      hits. No es lo mismo que "rango None" en `metricas()`: una pregunta
      puede tener rango None porque el recuperador SI devolvio resultados
      pero ninguno era la fuente esperada. `vacios` cuenta especificamente
      las respuestas honestas de "no encontre nada relevante" (o degradadas
      y sin nada), que es el efecto directo de subir el umbral que esta
      tarea existe para calibrar.
    - `degradados`: cuantas llamadas activaron el fallback de excepcion
      conservado en `Recuperador.recuperar` (Ruling K), que ignora el
      umbral por completo y devuelve resultados con score centinela 0.0.
      Si este contador es distinto de 0 para algun umbral candidato, el
      MRR@5 de esa fila esta parcialmente producido por resultados sin
      filtrar -- exactamente el defecto que esta tarea existe para
      eliminar, reapareciendo una capa mas arriba en el propio instrumento
      de calibracion. Una fila con `degradados > 0` no es valida para
      elegir umbral y debe descartarse o investigarse, nunca leerse como
      si el umbral por si solo produjera ese MRR@5.
    """
    cfg.RAG_SCORE_THRESHOLD = umbral
    recuperador = Recuperador(managers)
    vacios = {"n": 0}
    degradados = {"n": 0}

    def recuperar(pregunta, corpus, k):
        resultado = recuperador.recuperar(pregunta, corpus, k=k)
        if not resultado.hits:
            vacios["n"] += 1
        if resultado.degradado:
            degradados["n"] += 1
        return [h.source for h in resultado.hits]

    return recuperar, vacios, degradados


def _fragmentos_por_pregunta(managers, umbral):
    """Mide, con el `k` real de produccion (`cfg.RAG_N_RESULTS`), cuantos
    fragmentos devuelve `Recuperador.recuperar` en promedio por pregunta.

    Deliberadamente NO reutiliza la sobre-pesca `k * FACTOR_SOBRE_PESCA` de
    `metricas()` (pensada para medir el RANGO de forma invariante al
    troceado, no el volumen real de contexto que recibe el LLM). MRR@5 no
    puede ver cuanto ruido se cuela junto al fragmento correcto -- solo si
    ese fragmento sigue en rango -- asi que en la meseta donde varios
    umbrales empatan en MRR@5 (Ruling M), esta es la columna que rompe el
    empate: cuantos fragmentos de mas le llegan al LLM con cada umbral
    candidato, con el mismo `k` que usaria la aplicacion real.
    """
    cfg.RAG_SCORE_THRESHOLD = umbral
    recuperador = Recuperador(managers)
    preguntas = cargar_set_dorado()
    total = sum(
        len(recuperador.recuperar(p["pregunta"], p["corpus"], k=cfg.RAG_N_RESULTS).hits)
        for p in preguntas
    )
    return total / len(preguntas)


def main():
    managers = indexar_corpus_de_prueba()
    umbral_original = cfg.RAG_SCORE_THRESHOLD
    filas = []
    detalle_por_umbral = {}
    n_preguntas = None
    try:
        print(f"{'umbral':>8}  {'MRR@5':>8}  {'recall@1':>9}  {'recall@5':>9}  {'vacios':>8}  "
              f"{'degrad.':>8}  {'frag/preg':>9}")
        for umbral in CANDIDATOS:
            recuperar, vacios, degradados = _recuperador_para(managers, umbral)
            resumen, detalle = metricas(recuperar, k=5)
            n_preguntas = len(detalle)
            frag_por_pregunta = _fragmentos_por_pregunta(managers, umbral)
            filas.append((umbral, resumen, vacios["n"], degradados["n"], frag_por_pregunta))
            detalle_por_umbral[umbral] = detalle
            aviso = "  <- degradado != 0, fila NO valida" if degradados["n"] else ""
            print(
                f"{umbral:>+8.3f}  {resumen['mrr']:>8.4f}  "
                f"{resumen['recall_1']:>8.2%}  {resumen['recall_k']:>8.2%}  "
                f"{vacios['n']:>5d}/{n_preguntas}  {degradados['n']:>8d}  "
                f"{frag_por_pregunta:>9.2f}{aviso}"
            )

        # Mejor MRR@5; en empate, el umbral mas alto. El tie-break lo
        # implementa la tupla-clave: compara primero mrr y, si empata, el
        # propio umbral `f[0]` como segundo termino, asi que el candidato
        # con umbral mayor gana cualquier empate exacto de mrr sin
        # necesitar nada especial de max() sobre el orden de recorrido.
        #
        # NOTA (Ruling M): esta regla de desempate se escribio asumiendo
        # que un empate en MRR@5 es un empate real. No lo es: MRR@5 no ve
        # cuanto ruido adicional deja pasar cada umbral de la meseta -- la
        # columna frag/preg de arriba si. El valor que imprime "Elegido"
        # abajo es el resultado de ESTA regla (solo MRR@5 + umbral), no la
        # eleccion final de la tarea -- ver el documento de evaluacion para
        # el umbral realmente elegido (0.03) y por que.
        mejor_umbral, mejor_resumen, mejor_vacios, _, mejor_frag = max(
            filas, key=lambda f: (round(f[1]["mrr"], 6), f[0])
        )

        print()
        print(f"Elegido (solo por MRR@5 + umbral, ver NOTA arriba): umbral={mejor_umbral:+.3f}  "
              f"MRR@5={mejor_resumen['mrr']:.4f}  recall@1={mejor_resumen['recall_1']:.2%}  "
              f"recall@5={mejor_resumen['recall_k']:.2%}  vacios={mejor_vacios}/{n_preguntas}  "
              f"frag/preg={mejor_frag:.2f}")
        print()
        print("Desglose por corpus con el umbral elegido:")
        for corpus, m in _desglose_por_corpus(detalle_por_umbral[mejor_umbral]).items():
            print(f"  {corpus:<6} MRR@5 = {m['mrr']:.4f}  ({m['n']} preguntas)")
    finally:
        cfg.RAG_SCORE_THRESHOLD = umbral_original


if __name__ == "__main__":
    main()
