"""Recuperacion: dada una consulta, que fragmentos y de donde.

Separado de vectors.py, que administra el almacen. Aqui vive lo que crece:
fusion, citas y el estado explicito de "no encontre nada".
"""
from dataclasses import dataclass

import src.config as cfg


@dataclass(frozen=True)
class Hit:
    text: str
    source: str
    locator: str
    score: float


@dataclass(frozen=True)
class RetrievalResult:
    hits: list
    empty_reason: str | None
    # Distingue "no hay nada relevante" (False, resultado honesto del filtro
    # de umbral) de "algo fallo y se degrado a busqueda sin puntuar" (True).
    # Default para que las construcciones anteriores a la Task 9 no cambien.
    degradado: bool = False


def localizador(metadata: dict) -> str:
    """Ubicacion legible del fragmento dentro de su fuente."""
    if "page" in metadata:
        try:
            return f"p. {int(metadata['page']) + 1}"
        except (TypeError, ValueError):
            # Pagina malformada (None, texto no numerico, etc.): degradar a la
            # siguiente opcion en vez de propagar la excepcion.
            pass
    if "start_index" in metadata:
        return f"car. {metadata['start_index']}"
    return ""


def _sanitizar_fuente(source: str) -> str:
    """Escapa los corchetes literales de un nombre de fuente.

    assemble_context antepone a cada fragmento un marcador "[i]" que el LLM
    debe citar tal cual. Un fichero llamado, p.ej., "informe[2].pdf" produce
    sin esto una cabecera "[1] informe[2].pdf" indistinguible de dos citas
    seguidas -- ambiguedad detectada al conectar las citas a la UI (Task 10),
    cuando por primera vez llegan tal cual al LLM y a la pantalla."""
    return source.replace("[", "\\[").replace("]", "\\]")


def assemble_context(resultado: RetrievalResult) -> str:
    """Convierte el resultado en el bloque de contexto numerado del prompt."""
    if not resultado.hits:
        motivo = resultado.empty_reason or "sin resultados"
        return f"No se encontro contexto en los documentos indexados ({motivo})."

    bloques = []
    for i, hit in enumerate(resultado.hits, start=1):
        cabecera = f"[{i}] {_sanitizar_fuente(hit.source)}"
        if hit.locator:
            cabecera += f" ({hit.locator})"
        bloques.append(f"{cabecera}\n{hit.text}")
    return "\n\n".join(bloques)


def filtrar_por_umbral(resultados, umbral: float):
    """Descarta los pares (documento, score) que no superan el umbral.

    Funcion pura, sin fallback: si nada supera `umbral`, devuelve `[]`. El
    sistema anterior, ante esa misma lista vacia, devolvia los resultados SIN
    filtrar -- el defecto central que esta tarea existe para eliminar. Que no
    haya nada relevante es un resultado legitimo, no un caso a disimular
    devolviendo el listado original.
    """
    return [(d, s) for d, s in resultados if s > umbral]


def fusionar_resultados_por_corpus(recuperador, pregunta: str, corpus: list, k: int = None) -> RetrievalResult:
    """Busca `pregunta` en cada uno de `corpus` via `recuperador.recuperar`,
    funde los hits de todos ellos por score descendente y trunca a los `k`
    mejores. Comun a la pestaña Chatear (main.py) y al tool RAG del agente
    (agent_service.py) -- antes cada uno reimplementaba el mismo merge/sort/
    truncate en linea, sin test posible porque vivia dentro de un script de
    Streamlit.

    El campo `degradado` del resultado fusionado es OR logico de los
    `degradado` de cada corpus: dice "al menos un corpus fallo el calculo de
    relevancia", util para avisar UNA vez de que algo se degrado. NO sirve
    para decidir si un HIT concreto lleva un score real o el centinela 0.0 --
    si `codigo` degrada mientras `notas` responde con normalidad, el
    resultado fusionado puede llevar hits con score real de `notas` junto a
    hits centinela de `codigo`, y ambos comparten el mismo `degradado=True`
    global. Quien presente los resultados debe decidir por HIT
    (`hit.score == 0.0`, ver Recuperador.recuperar: filtrar_por_umbral exige
    score > umbral y el umbral calibrado es 0.03, asi que un hit que supero
    el filtro real nunca puede tener score exactamente 0.0), no por el flag
    global.
    """
    k = k or cfg.RAG_N_RESULTS
    hits = []
    degradado = False
    for c in corpus:
        resultado = recuperador.recuperar(pregunta, c, k)
        hits.extend(resultado.hits)
        degradado = degradado or resultado.degradado

    hits.sort(key=lambda h: h.score, reverse=True)
    hits = hits[:k]

    if hits:
        return RetrievalResult(hits=hits, empty_reason=None, degradado=degradado)
    return RetrievalResult(
        hits=[], empty_reason="nada relevante en los corpus buscados", degradado=degradado
    )


class Recuperador:
    """Recuperacion densa. La hibrida (Tasks 7-8) se descarto: vease §2b del
    spec -- el corpus `codigo` ya mide MRR=1.0 con densa sola.
    """

    def __init__(self, managers: dict):
        self._managers = managers

    def recuperar(self, pregunta: str, corpus: str, k: int = None) -> RetrievalResult:
        k = k or cfg.RAG_N_RESULTS
        vs = self._managers[corpus].vectorstore
        degradado = False

        try:
            resultados = vs.similarity_search_with_relevance_scores(pregunta, k=k)
            relevantes = filtrar_por_umbral(resultados, cfg.RAG_SCORE_THRESHOLD)
        except Exception as e:
            # Fallback de excepcion: se CONSERVA (Ruling K) porque maneja un
            # fallo real -- si el calculo de score revienta, degradar a
            # busqueda sin score es mejor que propagar la excepcion. Lo unico
            # que se corrige es que ahora es visible via `degradado`, en vez
            # de silencioso. El score=0.0 de abajo es un centinela que
            # significa "sin puntuar porque el scoring fallo", no "puntuado
            # con cero" -- no confundir con un score real de 0.0.
            print(f"Error en busqueda de similitud: {e}")
            resultados = [(d, 0.0) for d in vs.similarity_search(pregunta, k=k)]
            relevantes = resultados
            degradado = True

        if not relevantes:
            if degradado:
                motivo = "fallo el calculo de relevancia y la busqueda de respaldo no encontro nada"
            elif not resultados:
                motivo = "el indice no devolvio nada"
            else:
                motivo = "ningun fragmento supero el umbral de relevancia"
            return RetrievalResult(hits=[], empty_reason=motivo, degradado=degradado)

        hits = [
            Hit(
                text=d.page_content,
                source=d.metadata.get("source", "?"),
                locator=localizador(d.metadata),
                score=float(s),
            )
            for d, s in relevantes
        ]
        return RetrievalResult(hits=hits, empty_reason=None, degradado=degradado)
