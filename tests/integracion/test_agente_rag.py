"""Prueba de integracion del agente con la herramienta RAG.

Requiere Ollama en marcha y escribe en el almacen de EVALUACION, nunca en el
de produccion del usuario. Se excluye del recorrido normal:

    .venv/bin/python -m pytest tests/ -m "not ollama"
"""
import uuid

import pytest
from langchain_core.documents import Document

from src.services.agent_service import AgentService
from src.services.troceado import trocear
from src.services.vectors import ChromaManager
from tests.eval.arnes import CHROMA_EVAL_PATH

MODELO = "llama3.2"  # confirmado: emite tool_calls reales


@pytest.mark.ollama
def test_el_agente_usa_la_herramienta_rag_y_cita_el_contenido():
    marca = uuid.uuid4().hex[:8]
    fuente = f"prueba_agente_{marca}.md"
    contenido = (
        f"Documento de prueba {marca}. El color favorito del equipo es "
        f"MerlynColor-{marca} y no aparece en ningun otro documento."
    )

    manager = ChromaManager(path=CHROMA_EVAL_PATH, collection_name=f"agente_{marca}")
    try:
        manager.add_documents(
            trocear([Document(page_content=contenido, metadata={"source": fuente})], fuente),
            ya_troceado=True,
        )

        agente = AgentService(
            provider="ollama",
            model_name=MODELO,
            temperature=0.0,
            managers={"notas": manager},
            enabled_tools=["rag"],
        )
        assert [h.name for h in agente.tools] == ["search_documents"]

        respuesta = agente.invoke(
            f"Busca en mis documentos el color favorito del equipo con la marca {marca} "
            "y dime cual es.",
            [],
        )
        assert marca in respuesta, (
            f"El agente no referencio el contenido recuperado. Respondio: {respuesta[:300]}"
        )
    finally:
        manager.delete()
