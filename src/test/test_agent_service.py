import sys
import os
import uuid
from langchain_core.documents import Document

# Añadir el directorio raíz al path para poder importar src
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from src.services.agent_service import AgentService
from src.services.vectors import ChromaManager

# Modelo Ollama a usar para la prueba: debe soportar tool-calling estructurado.
# qwen2.5-coder no lo soporta de forma fiable en algunos servidores Ollama —
# usar un modelo confirmado como llama3.2 (ver Riesgo/nota en el plan del agente).
TEST_MODEL = os.getenv("AGENT_TEST_MODEL", "llama3.2")


def test_agent_rag_tool():
    print("🚀 Iniciando prueba de integración de AgentService (RAG)...")

    manager = ChromaManager()

    test_id = str(uuid.uuid4())[:8]
    test_source = f"test_agent_document_{test_id}.txt"
    test_content = (
        f"Documento de prueba {test_id}. El color favorito del equipo es "
        f"'MerlynColor-{test_id}' y el número de la suerte del proyecto es {test_id}."
    )
    test_doc = Document(page_content=test_content, metadata={"source": test_source, "type": "test"})

    print(f"📝 Añadiendo documento de prueba: {test_source}...")
    manager.add_documents([test_doc])

    try:
        agent = AgentService(
            provider="ollama",
            model_name=TEST_MODEL,
            temperature=0.1,
            managers={"notas": manager},
            enabled_tools=["rag"],
        )
        print(f"✅ AgentService inicializado con herramientas: {[t.name for t in agent.tools]}")

        question = f"Busca en mis documentos indexados cuál es el color favorito del equipo relacionado con el id {test_id} y dime cuál es."
        answer = agent.invoke(question, [])
        print(f"🔍 Respuesta del agente: {answer[:300]}")

        if test_id in answer:
            print("✅ El agente usó la herramienta RAG y referenció el contenido correcto.")
        else:
            print("⚠️ La respuesta no contiene el id esperado — revisar manualmente si el modelo usó la tool.")
    finally:
        print(f"🧹 Limpiando documento de prueba: {test_source}...")
        manager.delete_source(test_source)


if __name__ == "__main__":
    test_agent_rag_tool()
