"""fusionar_resultados_por_corpus: merge/sort/truncate de varios corpus.

Extraida en el round 1 de revision de la Task 10 (defecto Importante): esta
logica vivia en linea dentro del script de Streamlit (main.py) y en una
copia casi identica dentro de agent_service.py, sin ningun test posible
porque ninguna de las dos vivia en una funcion invocable de forma aislada.
El bug que motivo la extraccion: el flag `degradado` se calculaba con OR
sobre todos los corpus buscados y esa UNICA bandera global se usaba para
etiquetar el score de CADA hit fusionado -- si un corpus degradaba y el
otro no, hits con score real (de un corpus sano) terminaban etiquetados
como "sin puntuar" solo por venir mezclados con hits centinela (de un
corpus degradado). El fix es que `degradado` siga siendo un OR global (util
para avisar una vez de que algo fallo), pero que la decision de que hit
lleva un score real se tome POR HIT via `hit.score == 0.0` (ver
etiqueta_score en src.ui.chat), nunca via el flag agregado.
"""
from src.services.retrieval import Hit, RetrievalResult, fusionar_resultados_por_corpus
from src.ui.chat import etiqueta_score


class _RecuperadorFalso:
    """Doble de prueba de src.services.retrieval.Recuperador: un
    RetrievalResult fijo por corpus, indexado por nombre de corpus."""

    def __init__(self, resultados_por_corpus):
        self._resultados_por_corpus = resultados_por_corpus

    def recuperar(self, pregunta, corpus, k=None):
        return self._resultados_por_corpus[corpus]


def test_un_corpus_degradado_y_otro_sano_no_contamina_los_scores_reales():
    """El caso central del defecto: 'codigo' degrada (hit centinela, score
    0.0), 'notas' responde con normalidad (score real). El resultado
    fusionado debe declarar degradado=True (algo fallo en algun lado), pero
    cada hit debe seguir siendo identificable individualmente: el de notas
    NO es un centinela solo porque codigo si lo sea."""
    recuperador = _RecuperadorFalso({
        "notas": RetrievalResult(
            hits=[Hit("contenido real", "reunion.md", "", 0.83)],
            empty_reason=None,
            degradado=False,
        ),
        "codigo": RetrievalResult(
            hits=[Hit("contenido sin puntuar", "cache.py", "", 0.0)],
            empty_reason=None,
            degradado=True,
        ),
    })

    resultado = fusionar_resultados_por_corpus(recuperador, "pregunta", ["notas", "codigo"], k=5)

    assert resultado.degradado is True

    por_fuente = {h.source: h for h in resultado.hits}
    assert etiqueta_score(por_fuente["reunion.md"].score) == "score 0.8300"
    assert etiqueta_score(por_fuente["cache.py"].score) == "sin puntuar (modo degradado)"


def test_ambos_corpus_sanos_no_se_marcan_como_degradados():
    recuperador = _RecuperadorFalso({
        "notas": RetrievalResult(hits=[Hit("t1", "a.md", "", 0.7)], empty_reason=None, degradado=False),
        "codigo": RetrievalResult(hits=[Hit("t2", "b.py", "", 0.6)], empty_reason=None, degradado=False),
    })

    resultado = fusionar_resultados_por_corpus(recuperador, "pregunta", ["notas", "codigo"], k=5)

    assert resultado.degradado is False
    assert all(etiqueta_score(h.score).startswith("score ") for h in resultado.hits)


def test_un_corpus_vacio_y_otro_con_hits_conserva_los_hits_sin_marcar_vacio():
    recuperador = _RecuperadorFalso({
        "notas": RetrievalResult(hits=[Hit("t1", "a.md", "", 0.7)], empty_reason=None, degradado=False),
        "codigo": RetrievalResult(hits=[], empty_reason="ningun fragmento supero el umbral", degradado=False),
    })

    resultado = fusionar_resultados_por_corpus(recuperador, "pregunta", ["notas", "codigo"], k=5)

    assert resultado.empty_reason is None
    assert [h.source for h in resultado.hits] == ["a.md"]


def test_ambos_corpus_vacios_da_un_vacio_explicito_con_motivo_legible():
    recuperador = _RecuperadorFalso({
        "notas": RetrievalResult(hits=[], empty_reason="nada en notas", degradado=False),
        "codigo": RetrievalResult(hits=[], empty_reason="nada en codigo", degradado=False),
    })

    resultado = fusionar_resultados_por_corpus(recuperador, "pregunta", ["notas", "codigo"], k=5)

    assert resultado.hits == []
    assert resultado.empty_reason is not None and resultado.empty_reason != ""


def test_el_resultado_fusionado_queda_ordenado_por_score_y_truncado_a_k():
    recuperador = _RecuperadorFalso({
        "notas": RetrievalResult(
            hits=[Hit("t1", "bajo.md", "", 0.1), Hit("t2", "alto.md", "", 0.9)],
            empty_reason=None,
            degradado=False,
        ),
        "codigo": RetrievalResult(
            hits=[Hit("t3", "medio.py", "", 0.5)],
            empty_reason=None,
            degradado=False,
        ),
    })

    resultado = fusionar_resultados_por_corpus(recuperador, "pregunta", ["notas", "codigo"], k=2)

    assert [h.source for h in resultado.hits] == ["alto.md", "medio.py"]


# ─── etiqueta_score: la comprobacion es exacta, no aproximada ─────────────


def test_etiqueta_score_distingue_el_centinela_exacto_de_un_score_real_bajo():
    """Un score real puede ser bajo, pero nunca exactamente 0.0 porque
    filtrar_por_umbral exige score > umbral (0.03 calibrado). Un score de
    0.031, aunque casi indistinguible de "cero" a ojo, no es el centinela y
    debe mostrarse como medicion real."""
    assert etiqueta_score(0.031) == "score 0.0310"
    assert etiqueta_score(0.0) == "sin puntuar (modo degradado)"
