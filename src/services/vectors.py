import json
import chromadb
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_ollama.embeddings import OllamaEmbeddings
from langchain_chroma import Chroma
from langchain_core.documents import Document
import src.config as cfg
import os
import uuid

class ChromaManager:

    chunk_size = cfg.CHUNK_SIZE
    chunk_overlap = cfg.CHUNK_OVERLAP
    model = cfg.MODEL_EMBEDDINGS

    def __init__(self, path=None, collection_name="personal_asystant"):
        if path is None:
            # Siempre usar la carpeta chroma_db en la raíz del proyecto
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            path = os.path.join(project_root, "chroma_db")
        self.path = path
        self.collection_name = collection_name
        
        # Initialize embeddings early
        self.embeddings = OllamaEmbeddings(model=self.model)
        
        # Initialize the LangChain Chroma vectorstore
        self.vectorstore = Chroma(
            collection_name=self.collection_name,
            embedding_function=self.embeddings,
            persist_directory=self.path
        )
        
        # Direct client access for administrative tasks like collection management
        self.client = chromadb.PersistentClient(path=path)
        self.collection = self.client.get_or_create_collection(collection_name)

    # def create_ids(self, n):
    #     return [str(uuid.uuid4()) for _ in range(n)]

    def load_retriever(self, score_threshold=None):
        threshold = score_threshold if score_threshold is not None else cfg.RAG_SCORE_THRESHOLD
        return self.vectorstore.as_retriever(
            search_type="similarity_score_threshold",
            search_kwargs={"score_threshold": threshold},
        )

    def add_documents(self, docs, metadatas=None, progress_callback=None, ya_troceado=False):
        """
        Añade documentos a Chroma con procesamiento por lotes para mejorar la velocidad y estabilidad.
        progress_callback: función que recibe (mensaje, progreso_float)
        ya_troceado: si True, `docs` ya llega troceado (p.ej. via src.services.troceado.trocear)
        y este método NO vuelve a dividirlo — evita trocear dos veces con splitters distintos.
        """
        if progress_callback: progress_callback("[1/4] Preparando documentos...", 0.1)
        
        # Si docs ya son objetos Document de LangChain
        if len(docs) > 0 and isinstance(docs[0], Document):
            document_objs = docs
        else:
            if metadatas is None:
                metadatas = [{} for _ in docs]
            document_objs = [Document(page_content=doc, metadata=meta) for doc, meta in zip(docs, metadatas)]

        if progress_callback: progress_callback("[2/4] Filtrando duplicados...", 0.2)
        
        existing_sources = set()
        try:
            results = self.collection.get(include=["metadatas"])
            if 'metadatas' in results:
                for meta in results['metadatas']:
                    if meta and 'source' in meta:
                        existing_sources.add(meta['source'])
        except Exception as e:
            print(f"[Filtro] Error: {e}")

        filtered_docs = [d for d in document_objs if d.metadata.get('source') not in existing_sources]

        if not filtered_docs:
            if progress_callback: progress_callback("Todos los documentos ya existen.", 1.0)
            return

        if ya_troceado:
            if progress_callback: progress_callback(f"[3/4] Fragmentos ya troceados, sin re-dividir...", 0.3)
            split_documents = filtered_docs
        else:
            if progress_callback: progress_callback(f"[3/4] Dividiendo en fragmentos...", 0.3)
            text_splitter = RecursiveCharacterTextSplitter(
                chunk_size=self.chunk_size,
                chunk_overlap=self.chunk_overlap,
                add_start_index=True,
            )
            split_documents = text_splitter.split_documents(filtered_docs)

        total_chunks = len(split_documents)
        if progress_callback: progress_callback(f"[4/4] Generando embeddings para {total_chunks} fragmentos...", 0.4)

        # PROCESAMIENTO POR LOTES (BATCHING)
        batch_size = cfg.RAG_BATCH_SIZE
        for i in range(0, total_chunks, batch_size):
            batch = split_documents[i:i + batch_size]
            self.vectorstore.add_documents(batch)
            
            # Actualizar progreso
            if progress_callback:
                progreso = 0.4 + (0.6 * (min(i + batch_size, total_chunks) / total_chunks))
                progress_callback(f"Procesando fragmentos: {min(i + batch_size, total_chunks)}/{total_chunks}", progreso)

        if progress_callback: progress_callback("¡Indexación completada con éxito!", 1.0)

    def count_documents(self):
        return self.collection.count()

    def get_unique_sources(self):
        """Obtiene la lista de archivos únicos (sources) en la base de datos"""
        try:
            results = self.collection.get(include=["metadatas"])
            if 'metadatas' in results:
                sources = set()
                for meta in results['metadatas']:
                    if meta and 'source' in meta:
                        sources.add(meta['source'])
                return sorted(list(sources))
        except Exception as e:
            print(f"[Error] No se pudo obtener la lista de documentos: {e}")
        return []

    def delete_source(self, source_name):
        """Elimina todos los fragmentos asociados a una fuente específica"""
        try:
            self.collection.delete(where={"source": source_name})
            print(f"Documento '{source_name}' eliminado de la base de datos.")
            return True
        except Exception as e:
            print(f"[Error] No se pudo eliminar el documento {source_name}: {e}")
            return False

    def delete(self):
        self.client.delete_collection(self.collection_name)
        # Re-initialize to ensure state is consistent
        self.__init__(path=self.path, collection_name=self.collection_name)
        print(f"Colección '{self.collection_name}' eliminada y reiniciada.")

    def query(self, query_text, n_results=1):
        # Prefer using the LangChain wrapper for queries if possible, 
        # but the collection.query is fine for raw metadata access
        return self.collection.query(
            query_texts=[query_text],
            n_results=n_results,
        )

    def get_context_from_query(self, query_text, n_results=5):
        try:
            results = self.vectorstore.similarity_search_with_relevance_scores(
                query_text, k=n_results
            )
            relevant_docs = [doc for doc, score in results if score > cfg.RAG_SCORE_THRESHOLD]
            # Si el filtro deja todo vacío, devolver todos los resultados sin filtrar
            if not relevant_docs and results:
                relevant_docs = [doc for doc, _ in results]
        except Exception as e:
            print(f"Error en búsqueda de similitud: {e}")
            relevant_docs = self.vectorstore.similarity_search(query_text, k=n_results)

        print(f"Contexto recuperado ({len(relevant_docs)} fragmentos).")
        return "\n\n".join(doc.page_content for doc in relevant_docs)

