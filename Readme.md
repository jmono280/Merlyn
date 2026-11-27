# Merlyn 🤖

Asistente de IA local con RAG (Retrieval-Augmented Generation), construido en Python.
Chatea con modelos locales o en la nube y dales contexto propio indexando tus documentos
en una base vectorial.

Interfaz única: **Streamlit** (`main.py`), con cuatro pestañas — Chatear, Agente,
Gestionar documentos y Configuración.

---

## Cómo funciona la recuperación

Esta es la parte que más ha cambiado y la que conviene entender antes de usar la app.

### Dos corpus, cada uno con su troceado

Los documentos no van todos al mismo sitio. Se enrutan por extensión a dos colecciones
Chroma distintas, porque las notas y el código tienen necesidades opuestas:

| | `notas` | `codigo` |
|---|---|---|
| Colección | `merlyn_notas` | `merlyn_codigo` |
| Extensiones | todo lo demás (PDF, DOCX, MD, TXT, CSV, JSON) | `.py .js .ts .java .go .rs .rb .php .cpp .c .cs` |
| Troceado | recursivo por caracteres | consciente de la sintaxis del lenguaje |
| Tamaño / solapamiento | 800 / 150 | 1500 / 200 |

El troceado del código respeta la estructura del lenguaje, así que no parte una función
por la mitad. En la barra lateral eliges sobre qué corpus preguntas.

### Qué recibe el modelo

El contexto llega **numerado y con su origen**:

```
[1] documents/CV_ESP_2025.pdf (p. 1)
<texto del fragmento>

[2] documents/Streamlit.pdf (p. 3)
<texto del fragmento>
```

El modelo tiene instrucciones de citar `[1]`, `[2]` cuando use un fragmento, y la UI
muestra un desplegable con los fragmentos recuperados, su fuente, su localizador y su
score. Eso te permite distinguir **"recuperó mal"** de **"recuperó bien y el modelo
respondió mal"**, que son dos problemas con soluciones opuestas.

### Cuando no encuentra nada, lo dice

Si ningún fragmento supera el umbral de relevancia, el sistema **no** entrega los menos
malos. Devuelve un estado vacío explícito y el modelo recibe:

```
No se encontro contexto en los documentos indexados (ningun fragmento supero el umbral).
```

El modelo puede entonces responder con conocimiento general, pero tiene instrucciones de
marcar que eso no sale de tus documentos.

El umbral (`RAG_SCORE_THRESHOLD`, hoy `0.03`) está calibrado contra un conjunto de
preguntas de referencia, no elegido a ojo. El histórico de esas mediciones está en
`docs/superpowers/evals/`.

### Modo degradado

Si el cálculo de relevancia falla, la recuperación degrada a una búsqueda sin puntuación
en lugar de romperse — y **te lo dice**. Los fragmentos afectados aparecen marcados como
`sin puntuar (modo degradado)` en vez de mostrar un score falso.

---

## Agente (LangGraph)

La pestaña **Agente** añade un agente con herramientas, para tareas que van más allá de
un chat con RAG:

- **`search_documents`** — busca en tus documentos indexados, por el mismo camino que usa
  la pestaña Chatear.
- **`web_search`** / **`fetch_webpage`** — búsqueda web (`ddgs`, sin API key) y lectura de
  páginas completas. Ambas acotadas por `AGENT_TOOL_TIMEOUT`.
- **`code_exec`** (desactivado por defecto vía `AGENT_CODE_TOOL_MODE=disabled`) — el agente
  solo *propone* código Python. La ejecución real corre en un subproceso aparte, con un
  entorno restringido sin tus claves y un timeout, y **siempre exige tu confirmación
  manual** en la UI. No es configurable: es obligatoria.

### Dos comprobaciones antes de cargar un modelo

No todos los modelos saben usar herramientas, y **declarar que saben no basta**. Medido en
este proyecto:

| Modelo | Declara `tools` | Emite `tool_call` real |
|---|---|---|
| `llama3.2` | sí | **sí** |
| `qwen2.5-coder:7b` | sí | no — devuelve `{"name": ...}` como texto |
| `.gguf` local (Qwen3.5-9B) | sin metadatos | no — devuelve `<tool_call><function=...>` |

Por eso hay dos filtros en cascada:

1. **Filtro por capacidad** (gratis, sobre metadatos). La lista de modelos del agente solo
   ofrece los que declaran la capacidad `tools` en Ollama. Los modelos de embeddings
   desaparecen de ahí.
2. **Sonda en tiempo de ejecución** (una llamada real, al pulsar *Cargar Modelo*). Pide al
   modelo que use una herramienta trivial y comprueba que llega un `tool_call`
   estructurado. Si no llega, **bloquea la carga** y te enseña qué devolvió en su lugar.

La sonda corre para **todos** los proveedores, no solo Ollama — es la única defensa para
HuggingFace y OpenRouter, que no exponen metadatos de capacidades.

**Lo que la sonda no garantiza:** es una comprobación de una sola llamada. Prueba que el
modelo *puede* emitir un `tool_call` ante un encargo trivial, no que lo haga de forma
fiable durante toda una conversación. Un modelo capaz podría fallar puntualmente en una
respuesta concreta; en ese caso verías el texto crudo como respuesta. Es una limitación
conocida y aceptada, no un fallo desconocido.

### Ajustes del agente

En *Configuración → 🤖 Agente*: `AGENT_MAX_ITERATIONS`, `AGENT_TOOL_TIMEOUT` (por
herramienta), `AGENT_RUN_TIMEOUT` (ejecución completa), `AGENT_MAX_OUTPUT_CHARS` y
`AGENT_CODE_TOOL_MODE`.

El timeout de ejecución se comprueba **entre** pasos del grafo, así que la protección real
contra cuelgues viene de acotar cada herramienta por separado. Python no puede matar un
hilo: una llamada colgada a nivel C no es interrumpible por ningún timeout.

---

## Ollama local o remoto

Con el proveedor `ollama` aparece el selector **Servidor Ollama: Local / Remoto**.

- **Local** (por defecto, y siempre al empezar una sesión): igual que siempre.
- **Remoto**: escribe la IP del servidor (`192.168.1.50`, con o sin puerto; por
  defecto `11434`). Se guarda en `OLLAMA_REMOTE_HOST` para la próxima vez, pero el
  modo no: cada sesión vuelve a empezar en Local. **Probar conexión** comprueba que
  el servidor responde.

Chat, embeddings, listado de modelos y descarga van al servidor elegido. El modelo
de embeddings (`MODEL_EMBEDDINGS`) tiene que estar descargado también allí, y ser el
mismo con el que indexaste. Al cambiar de servidor se descarta el modelo cargado.

Ollama no tiene autenticación: en el servidor, `OLLAMA_HOST=0.0.0.0` lo abre a toda
la red. Limítalo con firewall a tu equipo, o accede por túnel SSH o VPN.

## Proveedores de modelos soportados

Configurables desde *Configuración* o en `src/.env` (`LLM_PROVIDER`):

- **`ollama`** — modelos locales servidos por [Ollama](https://ollama.com). Recomendado.
- **`huggingface`** — modelos `.gguf` locales vía `llama-cpp-python`, buscados en
  `HF_MODELS_PATH`. Ojo: si `torch.cuda.is_available()` es `False`, corren enteros en CPU.
- **`openrouter`** — modelos en la nube (requiere `OPENROUTER_API_KEY`).

---

## Estructura del proyecto

```
Merlyn_2.0.1/
├── main.py                       # App Streamlit: las cuatro pestañas
├── requirements.txt              # Dependencias, todas con version fijada
├── pytest.ini                    # testpaths y el marcador `ollama`
├── documents/                    # Documentos fuente para indexar
├── chroma_db/                    # Base vectorial de produccion + historial SQLite
├── chroma_db_eval/               # Almacen SEPARADO para la evaluacion
├── hugging_models/               # Modelos .gguf locales
├── docs/superpowers/
│   ├── specs/                    # Documentos de diseno
│   ├── plans/                    # Planes de implementacion
│   └── evals/                    # Historico de mediciones de calidad
└── src/
    ├── config.py                 # Variables de entorno y CORPORA
    ├── .env                      # Configuracion local (NO versionar)
    ├── models/
    │   ├── model.py              # ModelManager: lista modelos por proveedor
    │   ├── capacidades.py        # Filtro: que modelos declaran la capacidad 'tools'
    │   └── query.py
    ├── services/
    │   ├── llm_service.py        # build_chat_model() + LLMService (chat con RAG)
    │   ├── agent_service.py      # AgentService: agente LangGraph con herramientas
    │   ├── sonda.py              # Sonda: comprueba que el modelo emite tool_calls
    │   ├── retrieval.py          # Recuperador, Hit, RetrievalResult, assemble_context
    │   ├── troceado.py           # Enrutado a corpus y troceado por tipo
    │   ├── ingest.py             # Carga e indexado de documentos
    │   ├── vectors.py            # ChromaManager: administracion del almacen
    │   └── history_db.py         # HistoryManager: conversaciones en SQLite
    ├── tools/
    │   ├── web_tools.py          # web_search / fetch_webpage
    │   └── system_tools.py       # run_python_sandboxed + propose_python_code
    ├── ui/
    │   ├── view.py               # Componentes de UI reutilizables
    │   └── chat.py               # Presentacion del historial de chat
    └── utils/
        ├── web_extractor.py      # Descarga de paginas, con timeout
        └── print_in_color.py
```

---

## Requisitos

- Python 3.14 (ver `.python-version`)
- [Ollama](https://ollama.com) si vas a usar el proveedor `ollama` (recomendado)

## Setup

```bash
git clone <repository_url>
cd Merlyn_2.0.1

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Configura `src/.env`:

```
OLLAMA_MODEL="llama3.2"
MODEL_EMBEDDINGS="nomic-embed-text-v2-moe"
IA_NAME="Merlyn"
SYSTEM_PROMPT="..."
LLM_PROVIDER="ollama"
HF_MODELS_PATH="hugging_models"

RAG_SCORE_THRESHOLD=0.03

# Solo si usas openrouter/huggingface
OPENROUTER_API_KEY=""
HUGGINGFACE_API_TOKEN=""
```

Descarga los modelos que definas:

```bash
ollama pull llama3.2                 # confirmado: emite tool_calls reales
ollama pull nomic-embed-text-v2-moe  # embeddings
```

## Ejecutar

```bash
streamlit run main.py
```

---

## Pruebas

La batería está partida en dos por una razón práctica: la mayoría no necesita ningún
servicio y corre en segundos, así que puedes ejecutarla constantemente mientras trabajas.

### Rápida — sin Ollama, sin red

```bash
.venv/bin/python -m pytest tests/ -m "not ollama" -q
```

**116 tests en ~3 segundos.** Aritmética pura, contratos, dobles y comprobaciones
estructurales. Ninguno abre una conexión ni carga un modelo.

### Completa — necesita Ollama en marcha

```bash
.venv/bin/python -m pytest tests/ -q
```

Añade la prueba de integración del agente (`tests/integracion/`), marcada con
`@pytest.mark.ollama`. Indexa un documento con una marca UUID única de esa ejecución y
comprueba que el agente la referencia en su respuesta — lo que solo puede ocurrir si de
verdad usó la herramienta de búsqueda. Escribe en `chroma_db_eval/`, nunca en tu almacén
de producción.

### Qué cubre cada fichero

| Fichero | Tests | Qué comprueba |
|---|---|---|
| `tests/test_entorno.py` | 4 | Dependencias, versión de Python, umbral > 0 |
| `unit/test_capacidades.py` | 12 | El filtro falla cerrado ante metadatos raros |
| `unit/test_sonda.py` | 12 | La sonda degrada en vez de lanzar |
| `unit/test_capas.py` | 12 | Los servicios no importan la UI; código retirado no vuelve |
| `unit/test_estado_vacio.py` | 11 | Nada devuelve resultados sin filtrar como si estuvieran filtrados |
| `unit/test_contrato_recuperacion.py` | 10 | `Hit`/`RetrievalResult`, citas, localizadores |
| `unit/test_metricas.py` | 10 | Aritmética de MRR y recall |
| `unit/test_view.py` | 8 | Filtro y avisos de la barra lateral |
| `unit/test_documentacion.py` | 8 | Este Readme no describe lo que ya no existe |
| `unit/test_troceado.py` | 7 | Enrutado por extensión y troceado por lenguaje |
| `unit/test_fusion_resultados.py` | 6 | Fusión multi-corpus y etiquetado por fragmento |
| `unit/test_set_dorado.py` | 4 | El set de preguntas es válido y sin ambigüedad |
| `unit/test_timeouts_herramientas.py` | 3 | Las herramientas de red llevan timeout |
| `unit/test_config_viva.py` | 3 | La UI no ofrece controles que el código ignora |
| `unit/test_corpus_fijo.py` | 2 | El corpus de evaluación no ha derivado |
| `unit/test_prompt_citas.py` | 2 | El prompt pide citar y prohíbe inventar |
| `unit/test_agent_rag_tool.py` | 2 | La herramienta RAG del agente devuelve texto útil |
| `integracion/test_agente_rag.py` | 1 | El agente usa la herramienta de verdad |

### Medir la calidad de la recuperación

```bash
.venv/bin/python -m tests.eval.medir
```

No es un test que pase o falle: imprime **MRR@5** sobre un conjunto fijo de 15 preguntas
con respuesta conocida, más `recall@1` y `recall@5`. Es el número contra el que se compara
cualquier cambio en la recuperación.

El corpus de evaluación (`tests/fixtures/corpus/`) está congelado a propósito: si cambiara,
los números dejarían de ser comparables entre ejecuciones, que es lo único que les da
valor. Un test lo vigila.

Para calibrar el umbral de relevancia:

```bash
.venv/bin/python -m tests.eval.calibrar
```

Barre varios valores e imprime, por cada uno, MRR@5, recall, cuántas preguntas quedan sin
respuesta y cuántos fragmentos devuelve de media.

---

## Gestión de documentos

Desde la pestaña *Gestionar documentos*:

- Subir archivos (PDF, DOCX, TXT, MD) para indexarlos. Se enrutan solos al corpus que les
  corresponde según su extensión.
- Ver las fuentes indexadas en cada corpus y su número de fragmentos.
- Eliminar una fuente concreta.

Si tenías documentos indexados con el esquema anterior de colección única, necesitan
reindexarse: la app ya no lee esa colección.

## Historial de conversación

Se persiste en SQLite (`chroma_db/chat_history.db`), soporta varias conversaciones
(crear, renombrar, eliminar, cambiar) y sobrevive a reinicios. Las conversaciones del
agente se guardan aparte (`kind='agent'`), con su traza de herramientas.

---

## Seguridad

Merlyn está pensado para **uso personal en tu propia máquina**. Antes de exponerlo:

- **No tiene autenticación.** Quien llegue a la interfaz de Streamlit puede usar tus
  modelos, tus documentos indexados y las herramientas del agente. No lo publiques en
  internet ni en una red que no controles.
- **Ollama tampoco la tiene.** Con un servidor remoto, `OLLAMA_HOST=0.0.0.0` lo abre a
  toda la red; limítalo con firewall, túnel SSH o VPN.
- **`fetch_webpage` no restringe destinos.** El agente puede pedir cualquier URL, también
  direcciones internas (`127.0.0.1`, tu red local). Un contenido web malicioso podría
  intentar dirigirlo ahí. No actives el agente con páginas de las que no te fíes.
- **`code_exec` está desactivado por defecto** (`AGENT_CODE_TOOL_MODE=disabled`). Actívalo
  solo si entiendes que ejecuta código generado por un modelo.
- **Tus datos no se versionan:** `src/.env` (claves de API), `chroma_db/` (vectores e
  historial de conversaciones) y `documents/` están en `.gitignore`. Revisa
  `git status` antes de publicar un fork.

## Roadmap / ideas pendientes

- Autenticación de usuarios y aislamiento por usuario.
- Resumen automático de mensajes antiguos del historial.
- Conectar el tamaño de contexto del modelo (`num_ctx`), hoy no configurable.
- Reranking con cross-encoder, si la métrica llega a justificarlo.
- Búsqueda híbrida densa + léxica: descartada con datos (ver
  `docs/superpowers/specs/2026-09-03-merlyn-rag-agente-design.md`, §2b). El camino de
  vuelta está documentado ahí por si el uso real lo justifica.

---

## Licencia

[MIT](LICENSE) © 2026 Juan P. Gutiérrez
