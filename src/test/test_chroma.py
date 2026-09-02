import sys
import os
import uuid
from langchain_core.documents import Document

# Añadir el directorio raíz al path para poder importar src
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from src.services.vectors import ChromaManager

def test_chroma_integration():
    print("🚀 Iniciando pruebas de integración de ChromaDB...")
    
    # 1. Inicializar el Manager
    try:
        manager = ChromaManager()
        print("✅ ChromaManager inicializado correctamente.")
    except Exception as e:
        print(f"❌ Error al inicializar ChromaManager: {e}")
        return

    # 2. Verificar estado inicial
    count_inicial = manager.count_documents()
    print(f"📊 Documentos iniciales: {count_inicial}")

    # 3. Añadir un documento de prueba
    test_id = str(uuid.uuid4())[:8]
    test_source = f"test_document_{test_id}.txt"
    test_content = f"Este es un documento de prueba generado el {test_id}. Merlyn es un asistente inteligente."
    
    test_doc = Document(
        page_content=test_content,
        metadata={"source": test_source, "type": "test"}
    )

    print(f"📝 Añadiendo documento de prueba: {test_source}...")
    try:
        manager.add_documents([test_doc])
        print("✅ Documento añadido con éxito.")
    except Exception as e:
        print(f"❌ Error al añadir documento: {e}")
        return

    # 4. Verificar que el conteo aumentó
    count_nuevo = manager.count_documents()
    print(f"📊 Documentos tras inserción: {count_nuevo}")
    if count_nuevo > count_inicial:
        print("✅ El contador de documentos ha aumentado.")
    else:
        print("❌ El contador de documentos no aumentó.")

    # 5. Probar búsqueda/recuperación
    print(f"🔍 Probando búsqueda con: 'asistente inteligente'...")
    try:
        contexto = manager.get_context_from_query("¿Quién es Merlyn?", n_results=1)
        if "Merlyn" in contexto:
            print("✅ Búsqueda exitosa: Se recuperó el contexto esperado.")
        else:
            print(f"⚠️ Búsqueda completada pero no se encontró el texto esperado. Contexto: {contexto[:50]}...")
    except Exception as e:
        print(f"❌ Error durante la búsqueda: {e}")

    # 6. Listar fuentes únicas
    sources = manager.get_unique_sources()
    if test_source in sources:
        print(f"✅ La fuente '{test_source}' está presente en la lista de fuentes.")
    else:
        print(f"❌ La fuente '{test_source}' no se encuentra en la lista.")

    # 7. Borrar el documento de prueba
    print(f"🗑️ Eliminando documento de prueba: {test_source}...")
    try:
        success = manager.delete_source(test_source)
        if success:
            count_final = manager.count_documents()
            print(f"📊 Documentos finales: {count_final}")
            if count_final < count_nuevo:
                print("✅ El documento fue eliminado correctamente.")
            else:
                print("❌ El contador no disminuyó tras la eliminación.")
        else:
            print("❌ El método delete_source devolvió False.")
    except Exception as e:
        print(f"❌ Error al eliminar documento: {e}")

    print("\n🏁 Pruebas finalizadas.")

#Test get existent database chroma_db and get data
def test_chroma_existing_data():
    print("🚀 Probando recuperación de datos existentes en ChromaDB...")
    
    try:
        manager = ChromaManager()
        print("✅ ChromaManager inicializado correctamente.")
    except Exception as e:
        print(f"❌ Error al inicializar ChromaManager: {e}")
        return

    count_docs = manager.count_documents()
    print(f"📊 Embeddings en la base de datos: {count_docs}")
    #muestra el nombre de los documentos en lista
    sources = manager.get_unique_sources()
    if sources:
        print("📂 Fuentes disponibles en la base de datos:")
        for source in sources:
            print(f"  - {source}")

        print("✅ Hay documentos en la base de datos para probar la recuperación.")
        try:
            contexto = manager.get_context_from_query("Streamlit", n_results=1)
            print(f"🔍 Contexto recuperado: {contexto[:100]}...")
        except Exception as e:
            print(f"❌ Error durante la recuperación: {e}")
    else:        
        print("⚠️ No se encontraron fuentes en la base de datos.")


if __name__ == "__main__":
    #test_chroma_integration()
    test_chroma_existing_data()