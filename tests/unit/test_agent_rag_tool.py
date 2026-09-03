"""El tool RAG del agente debe apoyarse en Recuperador/assemble_context
(Task 10), no en ChromaManager.get_context_from_query -- retirado porque
tiraba fuente, pagina y score.

Se usa un Recuperador falso (no una instancia real contra Chroma) para
poder probar la logica de fusion y el string final sin depender de Ollama
ni de un almacen vectorial en disco.
"""
from src.services.agent_service import _build_rag_tool
from src.services.retrieval import Hit, RetrievalResult


class _RecuperadorFalso:
    """Doble de prueba de src.services.retrieval.Recuperador."""

    def __init__(self, hits_por_corpus):
        self._hits_por_corpus = hits_por_corpus

    def recuperar(self, pregunta, corpus, k=None):
        hits = self._hits_por_corpus.get(corpus, [])
        return RetrievalResult(hits=hits, empty_reason=None if hits else "sin resultados en este corpus")


def test_el_tool_rag_cita_la_fuente_de_cada_corpus_buscado():
    recuperador = _RecuperadorFalso({
        "notas": [Hit("contenido de notas", "reunion.md", "", 0.8)],
        "codigo": [Hit("def foo(): pass", "modulo.py", "", 0.6)],
    })
    tool_fn = _build_rag_tool(recuperador, ["notas", "codigo"])

    resultado = tool_fn.invoke({"query": "cualquier cosa"})

    assert "reunion.md" in resultado
    assert "modulo.py" in resultado
    assert "[1]" in resultado and "[2]" in resultado


def test_el_tool_rag_declara_explicitamente_cuando_no_hay_nada():
    recuperador = _RecuperadorFalso({})
    tool_fn = _build_rag_tool(recuperador, ["notas", "codigo"])

    resultado = tool_fn.invoke({"query": "algo que no esta indexado en ningun corpus"})

    assert "No se encontro" in resultado
