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


def assemble_context(resultado: RetrievalResult) -> str:
    """Convierte el resultado en el bloque de contexto numerado del prompt."""
    if not resultado.hits:
        motivo = resultado.empty_reason or "sin resultados"
        return f"No se encontro contexto en los documentos indexados ({motivo})."

    bloques = []
    for i, hit in enumerate(resultado.hits, start=1):
        cabecera = f"[{i}] {hit.source}"
        if hit.locator:
            cabecera += f" ({hit.locator})"
        bloques.append(f"{cabecera}\n{hit.text}")
    return "\n\n".join(bloques)


class Recuperador:
    """Recuperacion densa. La hibrida entra en la Task 8."""

    def __init__(self, managers: dict):
        self._managers = managers

    def recuperar(self, pregunta: str, corpus: str, k: int = None) -> RetrievalResult:
        k = k or cfg.RAG_N_RESULTS
        vs = self._managers[corpus].vectorstore

        try:
            resultados = vs.similarity_search_with_relevance_scores(pregunta, k=k)
            relevantes = [(d, s) for d, s in resultados if s > cfg.RAG_SCORE_THRESHOLD]
            # NOTA: fallback del sistema actual, conservado a proposito para que esta
            # tarea sea refactor puro. Se retira en la Task 9.
            if not relevantes:
                relevantes = resultados
        except Exception as e:
            # NOTA: segundo fallback del sistema actual (get_context_from_query lo
            # tenia y se habia perdido al portar este metodo). Conservado a
            # proposito igual que el de arriba: Task 9 decide sobre ambos. Si el
            # calculo de score falla, se degrada a busqueda sin score en vez de
            # propagar la excepcion. El score=0.0 de abajo es un centinela que
            # significa "sin puntuar porque el scoring fallo", no "puntuado con
            # cero" -- no confundir con un score real de 0.0.
            print(f"Error en busqueda de similitud: {e}")
            relevantes = [(d, 0.0) for d in vs.similarity_search(pregunta, k=k)]

        if not relevantes:
            return RetrievalResult(hits=[], empty_reason="el indice no devolvio nada")

        hits = [
            Hit(
                text=d.page_content,
                source=d.metadata.get("source", "?"),
                locator=localizador(d.metadata),
                score=float(s),
            )
            for d, s in relevantes
        ]
        return RetrievalResult(hits=hits, empty_reason=None)
