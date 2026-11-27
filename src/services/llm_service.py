from langchain_ollama import ChatOllama
from langchain_community.chat_models import ChatLlamaCpp
from langchain_openai import ChatOpenAI
import time

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
import src.config as cfg
from src.services.metricas_modelo import extraer
from src.utils.ollama_host import host_activo
import os


"""Clase encargada de generar la consulta y obtener la respuesta del modelo"""

# Task 10: el contexto que ahora construye assemble_context() llega numerado
# ("[1] fuente ...", "[2] fuente ..."), pero el system prompt configurable
# por el usuario (cfg.SYSTEM_PROMPT) no sabe nada de ese formato ni de que
# hacer cuando no hay contexto. Se concatena siempre, en vez de dejarlo a
# merced de lo que el usuario escriba en Configuracion.
PROMPT_CITAS = (
    "El contexto llega numerado como [1], [2], etc., con su fichero de origen. "
    "Cita el numero entre corchetes cuando uses un fragmento. "
    "Si el contexto dice que no se encontro nada, dilo claramente y no inventes: "
    "puedes ofrecer conocimiento general, pero marcando que no sale de los documentos."
)


def build_chat_model(provider="ollama", model_name="", temperature=0.7):
    """Instancia un BaseChatModel de LangChain para el proveedor dado, sin ninguna
    cadena/prompt asociado. Reutilizado por LLMService (chat con RAG) y AgentService
    (agente con herramientas) para no duplicar la lógica por proveedor."""
    if provider == "ollama":
        return ChatOllama(model=model_name, temperature=temperature, base_url=host_activo())
    elif provider == "huggingface":
        try:
            import torch
            n_gpu_layers = cfg.LLAMACPP_N_GPU_LAYERS if torch.cuda.is_available() else 0
        except ImportError:
            raise ImportError(
                "El proveedor 'huggingface' requiere torch. "
                "Instálalo con: pip install torch"
            )

        # Construir la ruta completa al modelo .gguf
        model_path = os.path.join(cfg.HF_MODELS_PATH, model_name)

        # Si model_path es un directorio, buscar el primer .gguf dentro
        if os.path.isdir(model_path):
            gguf_files = [f for f in os.listdir(model_path) if f.endswith(".gguf")]
            if not gguf_files:
                raise FileNotFoundError(
                    f"No se encontró ningún archivo .gguf en: {model_path}"
                )
            model_path = os.path.join(model_path, gguf_files[0])

        if not os.path.isfile(model_path):
            raise FileNotFoundError(f"Modelo no encontrado en: {model_path}")

        print(f"max_tokens: {cfg.LLAMACPP_MAX_TOKENS}, n_gpu_layers: {n_gpu_layers}, n_ctx: {cfg.LLAMACPP_N_CTX}")

        # Cargar el modelo .gguf usando ChatLlamaCpp para mejor soporte de chat prompts
        return ChatLlamaCpp(
            model_path=model_path,
            temperature=temperature,
            max_tokens=cfg.LLAMACPP_MAX_TOKENS,
            n_gpu_layers=n_gpu_layers,
            n_ctx=cfg.LLAMACPP_N_CTX,
            num_batch=cfg.LLAMACPP_NUM_BATCH,
            max_new_tokens=cfg.LLAMACPP_MAX_NEW_TOKENS,
        )
    elif provider == "openrouter":
        if not cfg.OPENROUTER_API_KEY:
            raise ValueError(
                "OPENROUTER_API_KEY no configurada. Añádela en src/.env"
            )
        return ChatOpenAI(
            model=model_name,
            temperature=temperature,
            openai_api_key=cfg.OPENROUTER_API_KEY,
            openai_api_base=cfg.OPENROUTER_BASE_URL,
        )
    else:
        raise ValueError(f"Proveedor no soportado: {provider}")


class LLMService:
    def __init__(self, provider="ollama", model_name="", temperature=0.7):
        self.provider = provider
        self.model_name = model_name
        self.model = build_chat_model(provider, model_name, temperature)

        self.prompt = ChatPromptTemplate.from_messages([
            ("system", (cfg.SYSTEM_PROMPT or "") + "\n\n" + PROMPT_CITAS),
            ("human", "Context: {context}\n\nChat History: {chat_history}\n\nQuestion: {question}"),
        ])
        
        self.chain = self.prompt | self.model | StrOutputParser()
        # La misma cadena sin el parser de texto. Hace falta porque
        # StrOutputParser convierte los trozos en str y con ellos se van los
        # metadatos: para cuando el stream llega a main.py, las metricas de
        # velocidad ya no existen. Medido el 2026-09-13.
        self._cadena_cruda = self.prompt | self.model

        # Metricas de la ultima llamada, para el visor de rendimiento.
        # None hasta que haya una, y se limpia al empezar cada llamada.
        self.ultimas_metricas = None

    def answer_question(self, question, chat_history: str = "", context: str = ""):
        #print(f"LLMService ({self.provider}): Generating response for question: {question}")
        try:
            return self.chain.invoke({
                "context": context,
                "chat_history": chat_history,
                "question": question
            })
        except Exception as e:
            print(f"Error generating response with {self.provider}: {e}")
            return f"Lo siento, ocurrió un error al generar la respuesta con {self.provider}: {str(e)}"

    def generate_response(
        self, query_text: str, chat_history: str = "", context: str = ""
    ) -> str:
        return self.answer_question(
            question=query_text,
            chat_history=chat_history,
            context=context,
        )

    def stream_response(self, query_text: str, chat_history: str = "", context: str = ""):
        """Genera la respuesta trozo a trozo y, de paso, mide la llamada.

        Sigue devolviendo texto -- es lo que espera st.write_stream -- pero
        recorre la cadena cruda para poder quedarse con los metadatos, que
        el parser de texto descartaria. Las metricas quedan en
        `ultimas_metricas` cuando el stream se agota.
        """
        self.ultimas_metricas = None
        inicio = time.perf_counter()
        acumulado = None

        for trozo in self._cadena_cruda.stream({
            "context": context,
            "chat_history": chat_history,
            "question": query_text,
        }):
            acumulado = trozo if acumulado is None else acumulado + trozo
            yield getattr(trozo, "content", trozo)

        if acumulado is None:
            return
        try:
            self.ultimas_metricas = extraer(
                acumulado, self.provider, self.model_name,
                segundos_cliente=time.perf_counter() - inicio,
            )
        except Exception:  # noqa: BLE001 -- medir no puede tumbar el chat
            self.ultimas_metricas = None

    async def stream_response_async(self, query_text: str, chat_history: str = "", context: str = ""):
        async for chunk in self.chain.astream({
            "context": context,
            "chat_history": chat_history,
            "question": query_text,
        }):
            yield chunk
