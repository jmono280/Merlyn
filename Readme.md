# Merlyn 🤖

Asistente de IA local con RAG (Retrieval-Augmented Generation), construido en Python. Permite chatear con modelos de IA (locales o en la nube) y darles contexto propio indexando tus documentos y tu código en una base de datos vectorial.

Interfaz única: **Streamlit** (`main.py`) — chat multi-conversación con historial persistente, gestión de documentos, agente con herramientas, citas de las fuentes recuperadas y panel de configuración editable desde la UI.

## Agente (LangGraph)

La pestaña **"Agente"** de `main.py` añade un agente con herramientas (LangGraph `create_react_agent`), pensado para tareas repetitivas más allá de un chat con RAG simple:

- **`search_documents`** (RAG) — busca en tus documentos indexados, misma ruta confiable que usa la pestaña Chatear.
- **`web_search`** / **`fetch_webpage`** — búsqueda web (`ddgs`, sin API key) y lectura de páginas completas.
- **`code_exec`** (opt-in, desactivado por defecto vía `AGENT_CODE_TOOL_MODE=disabled`) — el agente solo *propone* código Python; nunca lo ejecuta por su cuenta. La ejecución real corre en un subproceso aparte, con un `env` restringido (sin tus API keys) y un timeout, y **solo se dispara si confirmas manualmente en la UI** (botón "▶️ Ejecutar" / "✖️ Cancelar").

**Importante — no todos los modelos de Ollama soportan tool-calling estructurado.** Se confirmó que `llama3.2` funciona correctamente; `qwen2.5-coder:7b` no dispara `tool_calls` reales en este entorno (devuelve el JSON como texto plano). La pestaña Agente ya filtra la lista de modelos a los que declaran la capacidad `tools` y, al cargar uno, hace una sonda en tiempo de ejecución que comprueba que emite un `tool_call` de verdad — un modelo que falla de forma sistemática ya no llega a cargarse. Eso no cubre un fallo ocasional de un modelo por lo demás capaz en medio de una conversación real: si lo notas, prueba con otro modelo.

Ajustes disponibles en "Configuración → 🤖 Agente": `AGENT_MAX_ITERATIONS`, `AGENT_TOOL_TIMEOUT` (por herramienta), `AGENT_RUN_TIMEOUT` (ejecución completa), `AGENT_MAX_OUTPUT_CHARS`, `AGENT_CODE_TOOL_MODE`.

## Proveedores de modelos soportados

Configurables desde el panel de "Configuración" o directamente en `src/.env` (`LLM_PROVIDER`):

- **`ollama`** — modelos locales servidos por [Ollama](https://ollama.com) (ej. `llama3.2`, `qwen2.5-coder`).
- **`huggingface`** — modelos `.gguf` locales (vía `llama-cpp-python`), buscados en la carpeta configurada en `HF_MODELS_PATH`.
- **`openrouter`** — modelos en la nube vía la API de [OpenRouter](https://openrouter.ai) (requiere `OPENROUTER_API_KEY`).

## Corpus

Los documentos se enrutan a dos colecciones Chroma según la extensión del fichero (`src/services/troceado.py`):

- **`codigo`** — `.py`, `.js`, `.ts`, `.java`, `.go`, `.rs`, `.rb`, `.php`, `.cpp`, `.c`, `.cs`. Colección `merlyn_codigo`. Troceado con `RecursiveCharacterTextSplitter.from_language(...)`, que respeta la sintaxis del lenguaje (`chunk_size=1500`, `chunk_overlap=200`).
- **`notas`** — todo lo demás (PDF, DOCX, MD, TXT, CSV, JSON). Colección `merlyn_notas`. Troceado con `RecursiveCharacterTextSplitter` genérico (`chunk_size=800`, `chunk_overlap=150`).

La recuperación es **densa únicamente** (por embeddings). Se consideró una alternativa que combinaba varias señales de búsqueda y se descartó: en el corpus de evaluación de código, la búsqueda densa sola ya alcanza MRR@5 = 1.0, sin margen que esa alternativa pudiera mejorar. Detalle y condiciones de esa decisión en `docs/superpowers/specs/2026-09-03-merlyn-rag-agente-design.md` (sección 2b).

En la barra lateral de la pestaña Chatear eliges sobre qué corpus (uno o ambos) preguntas.

**Nota sobre datos existentes.** Si ya tenías documentos indexados en la colección única anterior (`personal_asystant`), esos fragmentos no se migran automáticamente a `merlyn_notas`/`merlyn_codigo` — la migración requiere tu autorización explícita y todavía no se ha hecho. Con un `chroma_db/` heredado, las colecciones nuevas empiezan vacías: vuelve a subir tus documentos desde "Gestionar documentos" para que queden indexados en el esquema de dos corpus.

## Recuperación y citas

Cada respuesta del chat muestra, en un desplegable "📄 N fragmentos recuperados", la fuente y la ubicación (página del PDF o rango de caracteres) de cada fragmento usado como contexto — así se puede distinguir "recuperó mal" de "recuperó bien y el modelo respondió mal". Si nada supera el umbral de relevancia (`RAG_SCORE_THRESHOLD`), no se inventa contexto: la UI dice explícitamente que no encontró nada relevante, en vez de colar fragmentos sin filtrar como si fueran buenos.

## Estructura del proyecto

```
Merlyn_2.0.1/
├── main.py                     # App Streamlit (única interfaz)
├── requirements.txt
├── documents/                   # PDFs/DOCX/TXT fuente para indexar en el RAG
├── chroma_db/                   # Base vectorial (Chroma) + historial de chat (SQLite)
├── hugging_models/               # Modelos .gguf locales (proveedor huggingface)
├── tests/                        # Unitarias + evaluación de recuperación (ver "Pruebas")
└── src/
    ├── config.py                 # Carga variables de entorno (src/.env) + CORPORA
    ├── .env                      # Configuración local (no versionar)
    ├── assets/                   # Avatares del chat
    ├── models/
    │   ├── model.py               # ModelManager: lista modelos por proveedor
    │   ├── capacidades.py         # declara_tools()/filtrar_por_tools(): filtro por capacidad 'tools' (Ollama)
    │   └── query.py
    ├── services/
    │   ├── llm_service.py         # build_chat_model() + LLMService (chat con RAG)
    │   ├── agent_service.py       # AgentService: agente LangGraph con herramientas
    │   ├── sonda.py                # probar_tool_calling(): sonda en tiempo de ejecución de tool_calls reales
    │   ├── vectors.py             # ChromaManager: almacén (colecciones, alta, borrado)
    │   ├── retrieval.py           # Recuperador, Hit, RetrievalResult, assemble_context
    │   ├── ingest.py               # Carga, enrutado por extensión y troceado de documentos
    │   ├── troceado.py             # corpus_para() / trocear(): enrutado y splitter por corpus
    │   └── history_db.py          # HistoryManager: conversaciones en SQLite
    ├── tools/
    │   ├── web_tools.py            # web_search / fetch_webpage para el agente
    │   └── system_tools.py         # run_python_sandboxed + propose_python_code
    ├── ui/
    │   ├── view.py                 # Componentes de UI reutilizables (Streamlit)
    │   └── chat.py                 # on_message, show_chat_history
    └── utils/
        ├── web_extractor.py
        └── print_in_color.py
```

## Requisitos

- Python 3.10+
- [Ollama](https://ollama.com) instalado si vas a usar el proveedor `ollama` (recomendado para empezar).

## Setup

```bash
git clone <repository_url>
cd Merlyn_2.0.1

# Crear y activar entorno virtual
python3 -m venv .venv
source .venv/bin/activate

# Instalar dependencias
pip install -r requirements.txt
```

Configura `src/.env` (copia/edita las claves necesarias):

```
OLLAMA_API_URL="http://localhost:11434/api/generate"
OLLAMA_MODEL="llama3.2"
MODEL_EMBEDDINGS="nomic-embed-text-v2-moe"
IA_NAME="Merlyn"
SYSTEM_PROMPT="..."
LLM_PROVIDER="ollama"
HF_MODELS_PATH="hugging_models"

# Solo si usas openrouter/huggingface
OPENROUTER_API_KEY=""
HUGGINGFACE_API_TOKEN=""
```

Si usas Ollama, descarga los modelos de chat y de embeddings que definas en `.env`:

```bash
ollama pull llama3.2
ollama pull nomic-embed-text-v2-moe
```

## Comandos de ejecución

```bash
streamlit run main.py
```

## Pruebas

Batería rápida, no necesita Ollama en marcha (marca `ollama` excluida):

    .venv/bin/python -m pytest tests/ -m "not ollama" -q

Batería completa, incluye una prueba de integración marcada `@pytest.mark.ollama`
que sí necesita un servidor Ollama accesible:

    .venv/bin/python -m pytest tests/ -v

Evaluación de calidad de recuperación (requiere Ollama en marcha):

    .venv/bin/python -m tests.eval.medir

Imprime `MRR@5` (métrica primaria), `recall@1` y `recall@5` (guardia de
regresión) sobre un corpus fijo de 15 preguntas (`tests/golden/retrieval.yaml`).
Los resultados históricos están en `docs/superpowers/evals/`: cualquier cambio
en la recuperación debe compararse contra ellos.

## Gestión de documentos (RAG)

Desde la pestaña "Gestionar documentos" puedes:

- Subir archivos (código o notas: PDF, DOCX, TXT, MD, CSV, JSON) para indexarlos en el corpus correspondiente.
- Ver el listado de fuentes ya indexadas y el número de fragmentos (chunks).
- Eliminar una fuente individual de la base vectorial.
- Reindexar o resetear la base de datos completa.

## Historial de conversación

El historial se persiste en SQLite (`chroma_db/chat_history.db`), soporta múltiples conversaciones (crear, renombrar, eliminar, cambiar entre ellas) y sobrevive a reinicios de la app.

## Roadmap / ideas pendientes

- Autenticación de usuarios.
- Resumen automático de mensajes antiguos del historial (activable por flag), conservando fecha/hora del resumen.
