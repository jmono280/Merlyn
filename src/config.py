import os
from dotenv import load_dotenv
from pathlib import Path

# Cargar .env desde la misma carpeta que este archivo
env_path = Path(__file__).parent / ".env"
load_dotenv(dotenv_path=env_path)

OLLAMA_API_URL = os.getenv("OLLAMA_API_URL")  # en desuso: ver OLLAMA_REMOTE_HOST
# Ultima IP/URL de servidor Ollama remoto que se guardo. Solo la direccion: que se
# use o no lo decide OLLAMA_HOST_ACTIVO, que cada sesion arranca en local.
OLLAMA_REMOTE_HOST = os.getenv("OLLAMA_REMOTE_HOST", "")
# URL base del servidor remoto en uso, o None (local). No se persiste a proposito.
OLLAMA_HOST_ACTIVO = None
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL")
MODEL = os.getenv("OLLAMA_MODEL")
IA_NAME = os.getenv("IA_NAME")
SYSTEM_PROMPT = os.getenv("SYSTEM_PROMPT")
MODEL_EMBEDDINGS = os.getenv("MODEL_EMBEDDINGS")

# Nuevas configuraciones
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama")
HUGGINGFACE_API_TOKEN = os.getenv("HUGGINGFACE_API_TOKEN")
#HF_MODELS_PATH = Path(__file__).parent.parent / os.getenv("HF_MODELS_PATH", "hugging_models")
HF_MODELS_PATH = os.getenv("HF_MODELS_PATH", "hugging_models")

CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", 1000))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", 200))

# RAG — recuperación de contexto
RAG_N_RESULTS       = int(os.getenv("RAG_N_RESULTS", 5))
# 0.03 calibrado contra el set dorado (Ruling M, ver
# docs/superpowers/evals/2026-09-03-fallback-retirado.md); el default de
# aqui debe quedar en el valor calibrado -- src/.env esta gitignored, asi
# que un clon nuevo, un CI o un contenedor sin ese fichero deben arrancar
# ya calibrados, no en el 0.1 heredado y nunca elegido contra la escala
# real de estos embeddings.
RAG_SCORE_THRESHOLD = float(os.getenv("RAG_SCORE_THRESHOLD", 0.03))
RAG_BATCH_SIZE      = int(os.getenv("RAG_BATCH_SIZE", 50))

# LlamaCpp — modelos HuggingFace locales (.gguf)
LLAMACPP_MAX_TOKENS     = int(os.getenv("LLAMACPP_MAX_TOKENS", 1024))
LLAMACPP_N_CTX          = int(os.getenv("LLAMACPP_N_CTX", 2048))
LLAMACPP_MAX_NEW_TOKENS = int(os.getenv("LLAMACPP_MAX_NEW_TOKENS", 256))
LLAMACPP_NUM_BATCH      = int(os.getenv("LLAMACPP_NUM_BATCH", 4))
LLAMACPP_N_GPU_LAYERS   = int(os.getenv("LLAMACPP_N_GPU_LAYERS", 35))

# UI — valores por defecto del sidebar
DEFAULT_TEMPERATURE  = float(os.getenv("DEFAULT_TEMPERATURE", 0.8))
DEFAULT_MAX_HISTORY  = int(os.getenv("DEFAULT_MAX_HISTORY", 2))

# OpenRouter
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
# NOTA: esta lista ya NO es la fuente de verdad. src.models.openrouter
# consulta el catalogo en vivo de OpenRouter (publico, sin autenticacion)
# y esto solo se usa como fallback cuando esa consulta falla (red caida,
# timeout, respuesta malformada) -- ver ModelManager._get_openrouter_models.
# Comprobado a mano contra la API el 2026-09-05: de los 7 ids que llevaba
# antes esta lista, 5 ya no existian en el catalogo real. Un listado
# fijo se pudre solo; que sea solo el fallback no evita que se pudra,
# asi que si algun dia deja de existir alguno de estos, el sintoma sera
# "el fallback tambien falla al cargar modelo", no un test que lo detecte
# en CI.
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
OPENROUTER_MODELS = [
    "google/gemma-4-31b-it:free",
    "meta-llama/llama-3.3-70b-instruct",
    "deepseek/deepseek-chat-v3-0324",
    "mistralai/mistral-large",
    "openai/gpt-4o-mini",
    "google/gemini-2.5-flash",
    "anthropic/claude-haiku-4.5",
]

# OpenAI directo (distinto del acceso a OpenRouter vía ChatOpenAI)
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")

# Agente (LangGraph)
AGENT_MAX_ITERATIONS   = int(os.getenv("AGENT_MAX_ITERATIONS", 10))
AGENT_TOOL_TIMEOUT     = int(os.getenv("AGENT_TOOL_TIMEOUT", 30))       # por-tool, segundos
AGENT_RUN_TIMEOUT      = int(os.getenv("AGENT_RUN_TIMEOUT", 120))       # pared completa, segundos
AGENT_MAX_OUTPUT_CHARS = int(os.getenv("AGENT_MAX_OUTPUT_CHARS", 8000))
# NOTA: la variable de config para elegir proveedor de busqueda web se
# retiro de aqui. src.tools.web_tools usa `ddgs` fijo (unico proveedor
# implementado); el control de la UI para elegirlo ya se habia retirado
# antes, y esa variable sobrevivio en este fichero sin que nadie la
# leyera -- exactamente la "configuracion muerta" que el spec Sec. 7.4
# pide eliminar (ver tests/unit/test_config_viva.py).
# python_subprocess | disabled — desactivado por defecto, opt-in real (ver Readme/riesgos)
AGENT_CODE_TOOL_MODE   = os.getenv("AGENT_CODE_TOOL_MODE", "disabled")
# La confirmacion manual antes de ejecutar codigo es siempre obligatoria y
# no es configurable (ver el aviso junto a code_exec en la barra lateral).

# Raiz para la tool leer_fichero: vacio ("") por defecto -- sin raiz
# configurada, la tool no se ofrece en absoluto (ver
# src.tools.file_tools.build_read_file_tool y su guardia en
# AgentService._build_tools). Nunca un valor por defecto que apunte a
# algun sitio "razonable": el unico valor seguro sin decision explicita
# del usuario es ninguno.
AGENT_FILES_ROOT = os.getenv("AGENT_FILES_ROOT", "")

# ── Corpus ─────────────────────────────────────────────────────────────────────
# Dos corpus con necesidades opuestas: las notas piden troceado semantico y
# consultas vagas; el codigo pide respetar la sintaxis y acertar en tokens
# exactos.
# NOTA: hasta la Task 6 este diccionario tambien llevaba "peso_denso" y
# "peso_lexico" para la fusion RRF hibrida. Las Tasks 7-8 que la implementaban
# se descartaron (spec Sec. 2b): el corpus `codigo` ya mide MRR=1.0 con
# busqueda densa sola, sin margen que la hibrida pudiera mejorar. Esas claves
# se retiran aqui por ser exactamente la "configuracion muerta" que el spec
# Sec. 7.4 pide eliminar: nada las leia.
CORPORA = {
    "notas": {
        "coleccion": "merlyn_notas",
        "chunk_size": 800,
        "chunk_overlap": 150,
    },
    "codigo": {
        "coleccion": "merlyn_codigo",
        "chunk_size": 1500,
        "chunk_overlap": 200,
    },
}

# --- Tutor de ingles ---
# Base propia y separada de chat_history.db: el historial dice que se dijo,
# el progreso dice que sabes y que fallas. Borrar una conversacion no puede
# costar meses de aprendizaje.
INGLES_DB = Path.home() / ".merlyn" / "ingles" / "progreso.db"

# Por debajo de esta confianza, una correccion se le enseña al alumno como
# "posible mejora" pero NO entra en las estadisticas. Un dato falso acumulado
# durante meses es peor que no tener la funcion.
INGLES_CONFIANZA_MINIMA = float(os.getenv("INGLES_CONFIANZA_MINIMA", 0.7))

# El modelo que corrige. Un modelo pequeño corrige mal ingles y te enseña
# reglas falsas, que es el fallo mas caro que puede tener esta funcion: un
# dato equivocado guardado meses es peor que no tener la funcion.
INGLES_MODELO_CORRECTOR = os.getenv("INGLES_MODELO_CORRECTOR", "")

# El modelo que conversa. Separado del corrector aunque hoy los dos salgan
# de OpenRouter: deja abierto el hibrido -- charla local barata, correccion
# remota buena -- sin coste alguno hoy.
INGLES_MODELO_CONVERSACION = os.getenv("INGLES_MODELO_CONVERSACION", "")

# Cuantos turnos del historial se le reinyectan al tutor. Sin limite, el
# prompt crece hasta reventar la ventana de contexto.
INGLES_MAX_TURNOS_CTX = int(os.getenv("INGLES_MAX_TURNOS_CTX", 12))

# La plantilla del tutor, editable desde Configuracion. Vacia por defecto:
# asi, mientras no se toque, una mejora futura de la plantilla por defecto
# llega sola en vez de quedarse congelada en el .env.
INGLES_PROMPT_CONVERSACION = os.getenv("INGLES_PROMPT_CONVERSACION", "")

# Tope del modo "texto pegado". Por encima se rechaza diciendo cuanto sobra,
# nunca se trunca: corregir medio texto haria creer al alumno que la otra
# mitad estaba bien.
INGLES_MAX_CARACTERES = int(os.getenv("INGLES_MAX_CARACTERES", 4000))

# Medidas de velocidad por modelo. Base propia y pequeña: una fila por
# llamada, para poder comparar un modelo de hoy con otro de mañana sin
# tener que evaluarlos todos de una sentada.
RENDIMIENTO_DB = Path.home() / ".merlyn" / "rendimiento.db"
