"""Retirar el fallback silencioso del umbral, sin perder el modo degradado.

`Recuperador.recuperar` hereda del sistema actual DOS fallbacks de naturaleza
distinta (ver Ruling K en progress.md):

- El del umbral MIENTE sobre la relevancia: si nada supera
  `cfg.RAG_SCORE_THRESHOLD`, el sistema actual devuelve los resultados sin
  filtrar de todas formas. El LLM recibe fragmentos irrelevantes creyendolos
  buenos. Se retira aqui sin sustituto: "no hay nada relevante" pasa a ser un
  `RetrievalResult` vacio con `empty_reason` legible.
- El de excepcion maneja un fallo real (el calculo de score revienta) y
  degrada a `similarity_search` sin puntuar. Degradar ahi es correcto; lo
  unico que hacia mal el sistema actual es hacerlo en silencio. Se conserva,
  pero pasa a ser visible mediante el campo `degradado` de `RetrievalResult`.
"""
import dataclasses

from langchain_core.documents import Document

import src.config as cfg
from src.services.retrieval import Recuperador, RetrievalResult, filtrar_por_umbral


class _VectorstoreFalso:
    """Doble de prueba de `Chroma().vectorstore` con las dos formas de busqueda
    que usa `Recuperador.recuperar`.
    """

    def __init__(self, resultados_con_score=None, excepcion=None, resultados_sin_score=None):
        self._resultados_con_score = resultados_con_score or []
        self._excepcion = excepcion
        self._resultados_sin_score = resultados_sin_score or []

    def similarity_search_with_relevance_scores(self, pregunta, k):
        if self._excepcion is not None:
            raise self._excepcion
        return self._resultados_con_score

    def similarity_search(self, pregunta, k):
        return self._resultados_sin_score


class _ManagerFalso:
    def __init__(self, vectorstore):
        self.vectorstore = vectorstore


def _doc(source, texto="contenido"):
    return Document(page_content=texto, metadata={"source": source})


# ─── filtrar_por_umbral: funcion pura ──────────────────────────────────────


def test_filtrar_por_umbral_descarta_lo_que_no_lo_supera():
    resultados = [(_doc("a.md"), 0.5), (_doc("b.md"), 0.05), (_doc("c.md"), 0.2)]
    filtrados = filtrar_por_umbral(resultados, umbral=0.1)
    assert [d.metadata["source"] for d, _ in filtrados] == ["a.md", "c.md"]


def test_filtrar_por_umbral_no_hace_fallback_a_todo_si_nada_supera():
    """Este es el defecto central del plan: si nada supera el umbral, el
    resultado es vacio, NUNCA la lista original sin filtrar."""
    resultados = [(_doc("a.md"), 0.01), (_doc("b.md"), 0.02)]
    filtrados = filtrar_por_umbral(resultados, umbral=0.1)
    assert filtrados == []


# ─── Recuperador.recuperar: el umbral honesto ──────────────────────────────


def test_recuperar_sin_nada_relevante_devuelve_vacio_con_motivo(monkeypatch):
    monkeypatch.setattr(cfg, "RAG_SCORE_THRESHOLD", 0.1)
    vs = _VectorstoreFalso(resultados_con_score=[(_doc("a.md"), 0.01), (_doc("b.md"), 0.02)])
    recuperador = Recuperador({"notas": _ManagerFalso(vs)})

    resultado = recuperador.recuperar("pregunta cualquiera", "notas", k=5)

    assert resultado.hits == []
    assert resultado.empty_reason is not None and resultado.empty_reason != ""


def test_recuperar_no_devuelve_fragmentos_irrelevantes_como_si_fueran_buenos(monkeypatch):
    """El fallback retirado: hoy 'a.md' y 'b.md' se colarian en el contexto
    aunque ninguno supere el umbral. No debe pasar."""
    monkeypatch.setattr(cfg, "RAG_SCORE_THRESHOLD", 0.1)
    vs = _VectorstoreFalso(resultados_con_score=[(_doc("a.md"), 0.01), (_doc("b.md"), 0.02)])
    recuperador = Recuperador({"notas": _ManagerFalso(vs)})

    resultado = recuperador.recuperar("pregunta cualquiera", "notas", k=5)

    fuentes = [h.source for h in resultado.hits]
    assert "a.md" not in fuentes
    assert "b.md" not in fuentes


def test_recuperar_con_resultados_relevantes_los_conserva(monkeypatch):
    monkeypatch.setattr(cfg, "RAG_SCORE_THRESHOLD", 0.1)
    vs = _VectorstoreFalso(resultados_con_score=[(_doc("a.md"), 0.5), (_doc("b.md"), 0.02)])
    recuperador = Recuperador({"notas": _ManagerFalso(vs)})

    resultado = recuperador.recuperar("pregunta cualquiera", "notas", k=5)

    assert resultado.empty_reason is None
    assert [h.source for h in resultado.hits] == ["a.md"]


def test_recuperar_vacio_por_umbral_no_esta_marcado_como_degradado(monkeypatch):
    """Distincion clave: 'no encontre nada relevante' NO es lo mismo que
    'algo fallo y degrade'. El primero no debe activar la senal de degradado."""
    monkeypatch.setattr(cfg, "RAG_SCORE_THRESHOLD", 0.1)
    vs = _VectorstoreFalso(resultados_con_score=[(_doc("a.md"), 0.01)])
    recuperador = Recuperador({"notas": _ManagerFalso(vs)})

    resultado = recuperador.recuperar("pregunta cualquiera", "notas", k=5)

    assert resultado.degradado is False


# ─── Recuperador.recuperar: el fallback de excepcion, ahora visible ────────


def test_recuperar_degrada_de_forma_visible_si_falla_el_scoring(monkeypatch):
    monkeypatch.setattr(cfg, "RAG_SCORE_THRESHOLD", 0.1)
    vs = _VectorstoreFalso(
        excepcion=RuntimeError("el calculo de score revento"),
        resultados_sin_score=[_doc("a.md")],
    )
    recuperador = Recuperador({"notas": _ManagerFalso(vs)})

    resultado = recuperador.recuperar("pregunta cualquiera", "notas", k=5)

    assert resultado.degradado is True
    assert [h.source for h in resultado.hits] == ["a.md"]
    assert resultado.hits[0].score == 0.0


def test_recuperar_degradado_vacio_tambien_declara_el_motivo(monkeypatch):
    """Si degrada Y la busqueda de respaldo tampoco encuentra nada, sigue
    siendo un RetrievalResult vacio con motivo legible, no una excepcion sin
    capturar ni un vacio silencioso."""
    monkeypatch.setattr(cfg, "RAG_SCORE_THRESHOLD", 0.1)
    vs = _VectorstoreFalso(excepcion=RuntimeError("boom"), resultados_sin_score=[])
    recuperador = Recuperador({"notas": _ManagerFalso(vs)})

    resultado = recuperador.recuperar("pregunta cualquiera", "notas", k=5)

    assert resultado.hits == []
    assert resultado.degradado is True
    assert resultado.empty_reason is not None and resultado.empty_reason != ""


def test_vacio_normal_y_degradado_son_distinguibles_para_quien_llama():
    """El punto central del campo nuevo: un caller debe poder distinguir
    'nada relevante' de 'degrade' sin adivinar a partir del texto de
    empty_reason."""
    vacio_normal = RetrievalResult(hits=[], empty_reason="ningun fragmento supero el umbral")
    vacio_degradado = RetrievalResult(hits=[], empty_reason="fallo el scoring", degradado=True)

    assert vacio_normal.degradado is False
    assert vacio_degradado.degradado is True
    assert vacio_normal != vacio_degradado


# ─── RetrievalResult: el campo nuevo no rompe construcciones existentes ────


def test_retrievalresult_sigue_construyendose_sin_pasar_degradado():
    """El dataclass es frozen; el campo nuevo debe tener un default para que
    los sitios de construccion existentes (anteriores a esta tarea) sigan
    funcionando sin tocarlos."""
    r = RetrievalResult(hits=[], empty_reason=None)
    assert r.degradado is False


def test_retrievalresult_sigue_siendo_inmutable():
    r = RetrievalResult(hits=[], empty_reason=None)
    try:
        r.degradado = True
        assert False, "se esperaba FrozenInstanceError"
    except dataclasses.FrozenInstanceError:
        pass
