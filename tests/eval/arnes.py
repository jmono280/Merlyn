"""Arnes de evaluacion de recuperacion. No necesita LLM: mide solo recuperacion."""
from pathlib import Path

import yaml
from langchain_core.documents import Document

from src.services.troceado import trocear
from src.services.vectors import ChromaManager

RAIZ = Path(__file__).resolve().parents[1]
CORPUS = RAIZ / "fixtures" / "corpus"
GOLDEN = RAIZ / "golden" / "retrieval.yaml"

COLECCIONES_EVAL = {"notas": "eval_notas", "codigo": "eval_codigo"}

# Almacen Chroma dedicado a la evaluacion, separado del chroma_db/ real que
# usa el asistente en produccion. Sin esto, ChromaManager() por defecto
# apunta a <repo>/chroma_db y el arnes crea y borra colecciones dentro del
# almacen vectorial real del usuario en cada ejecucion.
CHROMA_EVAL_PATH = str(RAIZ.parent / "chroma_db_eval")

# Sobre-pesca de chunks antes de deduplicar a fuentes distintas. El
# recuperador devuelve una fuente por CHUNK, y un mismo documento puede
# ocupar varios de los k puestos si esta troceado en muchos fragmentos.
# Pedir k*4 chunks y quedarse con las primeras k fuentes distintas hace que
# el rango dependa del numero de documentos relevantes, no del numero de
# chunks en que esta partido cada uno — invariante frente a cambios de
# troceado (vease RULING E en el fix de la ronda 1 de revision).
FACTOR_SOBRE_PESCA = 4


def cargar_set_dorado():
    return yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["preguntas"]


def indexar_corpus_de_prueba():
    """Indexa las fixtures en colecciones dedicadas y devuelve un manager por corpus.

    Trocea cada fichero con `src.services.troceado.trocear()` — el mismo
    camino que usa la ingesta real (`src/services/ingest.py`) — en vez de
    dejar que `ChromaManager.add_documents` trocee con el splitter generico.
    Sin esto el arnes mediria un troceado distinto al que corre en
    produccion y no podria detectar el efecto del troceado consciente de
    sintaxis que introduce esta tarea (notas 800/150, codigo 1500/200, ver
    `cfg.CORPORA`). Se pasa `ya_troceado=True` para que `add_documents` no
    vuelva a trocear lo que `trocear()` ya trocea.
    """
    managers = {}
    for corpus, coleccion in COLECCIONES_EVAL.items():
        manager = ChromaManager(path=CHROMA_EVAL_PATH, collection_name=coleccion)
        try:
            manager.delete()  # arrancar siempre de cero: el numero debe ser reproducible
        except Exception:
            pass
        manager = ChromaManager(path=CHROMA_EVAL_PATH, collection_name=coleccion)

        trozos = []
        # Filtrar dotfiles: restos AppleDouble de macOS (._foo.py) han roto
        # los tests de este proyecto dos veces ya.
        for ruta in sorted(p for p in (CORPUS / corpus).iterdir() if not p.name.startswith(".")):
            doc = Document(
                page_content=ruta.read_text(encoding="utf-8"),
                metadata={"source": ruta.name},
            )
            trozos.extend(trocear([doc], ruta.name))
        manager.add_documents(trozos, ya_troceado=True)
        managers[corpus] = manager
    return managers


def _deduplicar_a_fuentes_distintas(fuentes_por_chunk, k):
    """Colapsa una lista de fuentes por-chunk a las primeras k fuentes DISTINTAS.

    Preserva el orden de relevancia (primera aparicion) y descarta repeticiones
    del mismo documento en chunks distintos. Sin esto, k cuenta CHUNKS y un
    documento muy fragmentado puede ocupar varios puestos el solo, haciendo que
    el rango dependa del troceado en vez de la relevancia (ver RULING E).
    """
    vistas = set()
    distintas = []
    for fuente in fuentes_por_chunk:
        if fuente in vistas:
            continue
        vistas.add(fuente)
        distintas.append(fuente)
        if len(distintas) == k:
            break
    return distintas


def metricas(recuperador, k=5):
    """Calcula MRR@k, recall@1 y recall@k a partir de una sola pasada de rangos.

    `k` cuenta DOCUMENTOS distintos, no chunks: el recuperador devuelve una
    fuente por chunk recuperado, y un mismo documento puede ocupar varios de
    los k puestos si esta troceado en muchos fragmentos. Para que el rango no
    dependa del tamano de troceado (que cambia en tareas posteriores), se
    piden k*FACTOR_SOBRE_PESCA chunks y se deduplica a las primeras k fuentes
    distintas antes de calcular el rango.

    El rango es la posicion (base 1) de la fuente esperada dentro de esas k
    fuentes distintas, o None si no aparece. MRR es la metrica primaria: mide
    el ORDEN, que es lo que cambian el troceado por corpus, la fusion hibrida
    y la calibracion del umbral. recall@k se conserva solo como guardia de
    regresion: ya esta en su techo y no puede subir.
    """
    detalle = []
    for entrada in cargar_set_dorado():
        fuentes_por_chunk = recuperador(entrada["pregunta"], entrada["corpus"], k * FACTOR_SOBRE_PESCA)
        recuperadas = _deduplicar_a_fuentes_distintas(fuentes_por_chunk, k)
        try:
            rango = recuperadas.index(entrada["fuente_esperada"]) + 1
        except ValueError:
            rango = None
        detalle.append({
            "pregunta": entrada["pregunta"],
            "corpus": entrada["corpus"],
            "esperada": entrada["fuente_esperada"],
            "recuperadas": recuperadas,
            "rango": rango,
        })

    n = len(detalle)
    # 0.0 explicito cuando rango es None: evita dividir por cero y dice
    # con claridad que una fuente ausente no aporta nada al MRR.
    suma_inversos = sum((1.0 / fila["rango"]) if fila["rango"] else 0.0 for fila in detalle)
    aciertos_rango_1 = sum(1 for fila in detalle if fila["rango"] == 1)
    aciertos_en_k = sum(1 for fila in detalle if fila["rango"] is not None)

    resumen = {
        "mrr": suma_inversos / n,
        "recall_1": aciertos_rango_1 / n,
        "recall_k": aciertos_en_k / n,
    }
    return resumen, detalle


def recall_en_k(recuperador, k=5):
    """Fraccion de preguntas cuya fuente esperada aparece entre las k fuentes
    distintas recuperadas. Delega en metricas() para que exista un unico bucle
    de recuperacion y una unica definicion de rango: recall@k y MRR@k deben
    salir siempre de la misma pasada, nunca de calculos duplicados que puedan
    divergir en silencio.
    """
    resumen, detalle_metricas = metricas(recuperador, k=k)
    detalle = [
        {
            "pregunta": fila["pregunta"],
            "corpus": fila["corpus"],
            "esperada": fila["esperada"],
            "recuperadas": fila["recuperadas"],
            "acierto": fila["rango"] is not None,
        }
        for fila in detalle_metricas
    ]
    return resumen["recall_k"], detalle
