# Merlyn 🤖

Asistente de IA local con RAG (Retrieval-Augmented Generation), construido en Python. Permite chatear con modelos de IA (locales o en la nube) y darles contexto propio indexando tus documentos (PDF, DOCX, TXT, MD, CSV, JSON) en una base de datos vectorial.

Tiene **dos interfaces** disponibles, ambas sobre la misma lógica de negocio:

| Interfaz | Archivo | Descripción |
|---|---|---|
| **Streamlit** | `main.py` | Chat multi-conversación con historial persistente, gestión de documentos, **agente con herramientas** y panel de configuración editable desde la UI. |
| **NiceGUI** | `nicegui_app.py` | UI propia (web/escritorio), chat, documentos y configuración (sin la pestaña de agente todavía). |

## Agente (LangGraph) — solo en Streamlit por ahora

La pestaña **"Agente"** de `main.py` añade un agente con herramientas (LangGraph `create_react_agent`), pensado para tareas repetitivas más allá de un chat con RAG simple:

- **`search_documents`** (RAG) — busca en tus documentos indexados, misma ruta confiable que usa la pestaña Chatear.
- **`web_search`** / **`fetch_webpage`** — búsqueda web (`ddgs`, sin API key) y lectura de páginas completas.
- **`code_exec`** (opt-in, desactivado por defecto vía `AGENT_CODE_TOOL_MODE=disabled`) — el agente solo *propone* código Python; nunca lo ejecuta por su cuenta. La ejecución real corre en un subproceso aparte, con un `env` restringido (sin tus API keys) y un timeout, y **solo se dispara si confirmas manualmente en la UI** (botón "▶️ Ejecutar" / "✖️ Cancelar").

**Importante — no todos los modelos de Ollama soportan tool-calling estructurado.** Se confirmó que `llama3.2` funciona correctamente; `qwen2.5-coder:7b` no dispara `tool_calls` reales en este entorno (devuelve el JSON como texto plano). Si el agente "no usa" sus herramientas, prueba con otro modelo.

Ajustes disponibles en "Configuración → 🤖 Agente": `AGENT_MAX_ITERATIONS`, `AGENT_TOOL_TIMEOUT` (por herramienta), `AGENT_RUN_TIMEOUT` (ejecución completa), `AGENT_MAX_OUTPUT_CHARS`, `WEB_SEARCH_PROVIDER`, `AGENT_CODE_TOOL_MODE`, `AGENT_CODE_REQUIRE_CONFIRM`.

## Proveedores de modelos soportados

Configurables desde el panel de "Configuración" o directamente en `src/.env` (`LLM_PROVIDER`):

- **`ollama`** — modelos locales servidos por [Ollama](https://ollama.com) (ej. `llama3.2`, `qwen2.5-coder`).
- **`huggingface`** — modelos `.gguf` locales (vía `llama-cpp-python`), buscados en la carpeta configurada en `HF_MODELS_PATH`.
- **`openrouter`** — modelos en la nube vía la API de [OpenRouter](https://openrouter.ai) (requiere `OPENROUTER_API_KEY`).

## Estructura del proyecto

```
Merlyn_2.0.1/
├── main.py                     # App Streamlit
├── nicegui_app.py               # App NiceGUI
├── requirements.txt
├── documents/                   # PDFs/DOCX/TXT fuente para indexar en el RAG
├── chroma_db/                   # Base vectorial (Chroma) + historial de chat (SQLite)
├── hugging_models/               # Modelos .gguf locales (proveedor huggingface)
└── src/
    ├── config.py                 # Carga variables de entorno (src/.env)
    ├── .env                      # Configuración local (no versionar)
    ├── assets/                   # Avatares del chat
    ├── models/
    │   ├── model.py               # ModelManager: lista modelos por proveedor
    │   └── query.py
    ├── services/
    │   ├── llm_service.py         # build_chat_model() + LLMService (chat con RAG)
    │   ├── agent_service.py       # AgentService: agente LangGraph con herramientas
    │   ├── vectors.py             # ChromaManager: RAG (embeddings, búsqueda, borrado)
    │   └── history_db.py          # HistoryManager: conversaciones en SQLite
    ├── tools/
    │   ├── web_tools.py            # web_search / fetch_webpage para el agente
    │   └── system_tools.py         # run_python_sandboxed + propose_python_code
    ├── ui/
    │   ├── view.py                 # Componentes de UI reutilizables (Streamlit)
    │   └── theme.py                # Tema/estilos (NiceGUI)
    ├── utils/
    │   ├── local_rag.py            # Carga e indexado de documentos
    │   ├── web_extractor.py
    │   └── print_in_color.py
    └── test/
        ├── test_chroma.py         # Smoke test de la capa RAG/Chroma
        └── test_agent_service.py  # Smoke test del agente (RAG tool)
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
# Interfaz Streamlit
streamlit run main.py

# Interfaz NiceGUI
python nicegui_app.py
```

## Pruebas

Smoke test de la capa RAG/ChromaDB (sin levantar ninguna UI):

```bash
python -m src.test.test_chroma
```

Smoke test del agente (usa `AGENT_TEST_MODEL`, por defecto `llama3.2`):

```bash
python -m src.test.test_agent_service
```

## Gestión de documentos (RAG)

Desde la pestaña "Gestionar documentos" de cualquiera de las dos interfaces puedes:

- Subir archivos (PDF, DOCX, TXT, MD, CSV, JSON) para indexarlos en ChromaDB.
- Ver el listado de fuentes ya indexadas y el número de fragmentos (chunks).
- Eliminar una fuente individual de la base vectorial.
- Reindexar o resetear la base de datos completa.

## Historial de conversación

El historial se persiste en SQLite (`chroma_db/chat_history.db`), soporta múltiples conversaciones (crear, renombrar, eliminar, cambiar entre ellas) y sobrevive a reinicios de la app.

## Roadmap / ideas pendientes

- Autenticación de usuarios.
- Resumen automático de mensajes antiguos del historial (activable por flag), conservando fecha/hora del resumen.

pkill -f "streamlit run main.py"