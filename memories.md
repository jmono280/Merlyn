# Merlyn — registro de trabajo

> Lo de arriba es el estado actual. Lo de abajo, a partir de
> **"Histórico"**, son notas del origen del proyecto: se conservan como registro,
> pero sus comandos e instrucciones están caducados. No los sigas.

---

## 2026-09-03 / 09-05 — Reconstrucción de la recuperación y del agente

Dos planes completos, 38 commits, de 3 scripts sin asserts a **117 tests**.

### El problema de partida

Dos quejas concretas: las respuestas del RAG eran malas, y el agente no era de fiar.

### Lo que se encontró al medir

El defecto central no era el modelo ni los embeddings. Era que
`ChromaManager.get_context_from_query()` tenía un fallback silencioso: cuando el umbral de
relevancia descartaba todos los fragmentos, **devolvía los descartados igualmente**. El LLM
recibía contexto irrelevante creyendo que había pasado un filtro.

Medido sobre los documentos reales: **el fallback saltaba en 3 de cada 5 consultas
típicas**. El sistema funcionaba, de hecho, sin ningún filtro de relevancia, aparentando
filtrar.

Además, ese método pegaba los textos con un `join` que descartaba origen, página y score,
de modo que era imposible citar nada o diagnosticar por qué una respuesta había salido mal.

### Lo que se construyó

**Recuperación**
- Dos corpus (`notas`, `codigo`) con troceado propio; el código se trocea respetando la
  sintaxis del lenguaje.
- `Recuperador` / `Hit` / `RetrievalResult` conservan fuente, localizador y score.
- Estado vacío explícito: si nada supera el umbral, se dice, no se rellena con lo menos malo.
- Modo degradado visible: si la puntuación falla, se degrada y **se avisa**, en vez de
  presentar un `0.0` como si fuera una medida.
- Citas numeradas `[1]`, `[2]` en el prompt y en la UI.
- Umbral calibrado a `0.03` contra un conjunto de preguntas de referencia.

**Agente**
- Filtro por capacidad `tools` (metadatos, gratis) + sonda en tiempo de ejecución (una
  llamada real) antes de cargar. Dos capas, porque declarar la capacidad no basta.
- Timeout en `fetch_webpage`, que podía colgar el agente indefinidamente.
- Retirado el parche que disfrazaba el JSON crudo, y tres controles de UI que el código
  ignoraba.

**Instrumento de medida**
- Corpus fijo de 26 documentos + 15 preguntas doradas.
- `tests/eval/medir.py` → MRR@5, recall@1, recall@5.
- `tests/eval/calibrar.py` → barrido de umbrales.
- Almacén de evaluación separado (`chroma_db_eval/`) del de producción.

### Resultados medidos

| | antes | después |
|---|---|---|
| Fallback silencioso | 3 de 5 consultas | eliminado |
| Umbral | `0.1`, heredado a ojo | `0.03`, calibrado |
| MRR@5 | no había forma de medirlo | **0.9222** |
| Preguntas sin respuesta | 2 de 15 (tras quitar el fallback) | 0 de 15 |
| Tests | 3 scripts con `print()`, 0 asserts | **117** (116 rápidos + 1 integración) |
| Interfaces | 2, divergiendo | 1 |

Sobre los modelos, medido y no supuesto:

| Modelo | Declara `tools` | Emite `tool_call` |
|---|---|---|
| `llama3.2` | sí | **sí** |
| `qwen2.5-coder:7b` | sí | no — JSON como texto |
| `.gguf` Qwen3.5-9B | sin metadatos | no — XML `<tool_call>` |

---

## Decisiones que conviene recordar

**Se descartó la búsqueda híbrida (RRF + BM25).** El argumento original era que los
embeddings densos fallan con identificadores exactos. Medido: el corpus de código puntúa
**MRR = 1.0000 con búsqueda densa sola**, incluidas las cuatro preguntas de identificador
exacto. La híbrida no tenía nada que mejorar.

*Condición de reversión, documentada en el spec §2b:* el corpus de evaluación son 10
ficheros con nombres deliberadamente distintos. Un repo real tiene cientos de funciones con
nombres parecidos, que es donde la densa se degrada. Si la recuperación sobre código
resulta pobre en uso real, el camino es endurecer el corpus con identificadores similares,
confirmar que el MRR de `codigo` baja de 1.0, y entonces construirla **con una métrica
capaz de demostrar que aporta**.

**La confirmación manual de código es obligatoria y no configurable.** Había un flag que se
leía, se mostraba y se guardaba, pero nunca se consultaba. Se retiró en vez de conectarlo:
el valor seguro era el comportamiento real.

**`chroma_db_eval/` está separado de `chroma_db/` a propósito.** Durante el trabajo, el
arnés de evaluación escribía en el almacén de producción del usuario. Se separó.

---

## Lo que se aprendió (vale más que el código)

**El instrumento de medida estuvo mal cuatro veces**, y las cuatro el síntoma fue un número
de aspecto perfectamente razonable:

1. El corpus era más pequeño que `k` → recall@5 = 100% por aritmética, no por calidad.
2. La métrica estaba en su techo → no podía mostrar mejora aunque la hubiera.
3. Los rangos contaban fragmentos en vez de documentos → el troceado los habría movido sin
   que cambiara la calidad.
4. `medir.py` medía una réplica del código viejo, no el `Recuperador` real → reportaba
   0.9222 mientras el sistema puntuaba 0.7889.

Ninguno se detectó mirando el número. Todos, preguntando *qué mide exactamente*.

**Cuatro defectos de la misma familia en el código del agente**: una comprobación que
parecía defensiva y dejaba pasar un caso. Lo que los cerró no fue parchear cada caso nuevo,
sino cambiar la pregunta:

- **Lista negra** — *"he visto que falla con X, blindo X"*. Se pudre: la siguiente forma
  rara vuelve a colarse.
- **Lista blanca** — *"acepto exactamente esto, todo lo demás degrada"*. No se pudre.

**Una corrección puede ser peor que el fallo.** `declara_tools` primero lanzaba una
excepción (ruidoso, visible). La primera corrección la hizo devolver `True` para
`"sin-tools"` — silenciosa y falsa. Sustituir un fallo que grita por uno que miente es un
retroceso.

**Un test estructural no es malo; usarlo para verificar comportamiento sí.** Un test que
buscaba cadenas en `main.py` fallaba ante un refactor que preservaba el comportamiento y
pasaba ante uno que lo rompía. Se sustituyó por tests con dobles, y se comprobó rompiendo
el código a propósito: cada mutación tumbó su test.

**Reconocer formas de fallo conocidas no escala.** El parche buscaba respuestas que
empezaran por `{`. De los tres modelos medidos, cazaba uno. La sonda, que solo pregunta
*"¿llegó un `tool_call` estructurado?"*, los caza todos.

---

## Trabajo futuro

### Merecería la pena

- **Visor de rendimiento por modelo cargado.** Pedido el 2026-09-13. Ver, para el
  modelo que esté cargado en cada momento, las métricas de velocidad:

  ```
  total duration:     14.159994002s
  load duration:       8.827827827s
  prompt eval rate:  103.64 tokens/s
  eval rate:          22.32 tokens/s
  ```

  Ese formato concreto es el de `ollama run --verbose`. La pregunta abierta es qué
  expone cada proveedor y si se pueden presentar juntos:
  - **Ollama** las da nativas: la respuesta de `/api/generate` y `/api/chat` trae
    `total_duration`, `load_duration`, `prompt_eval_count`, `prompt_eval_duration`,
    `eval_count`, `eval_duration` (nanosegundos; las tasas se derivan). Hay que
    comprobar si LangChain (`ChatOllama`) las deja llegar o las descarta al envolver
    la respuesta — puede que haya que llamar al API directamente.
  - **HuggingFace / LlamaCpp local**: no hay nada equivalente de serie; habría que
    cronometrar y contar tokens a mano.
  - **OpenRouter**: devuelve uso de tokens y coste, no tasas. La latencia hay que
    medirla desde el cliente. `load duration` no tiene sentido ahí.

  Encaja con el visor de RAM que ya existe (`src/utils/recursos.py`), y sería la
  base para decidir con datos lo de la GPU en vez de a ojo. Ojo al diseño: medir no
  puede añadir una llamada extra ni ralentizar la respuesta.

- **Conectar `num_ctx`.** El control *Context Size* se retiró porque no llegaba al modelo.
  Conectarlo de verdad es funcionalidad nueva, no un arreglo.
- **"Max History" no hace nada en la pestaña Agente.** Se renderiza pero el agente pasa el
  historial completo. Es la misma clase de control muerto que ya se limpió en otro sitio.
- **La sonda no tiene timeout propio.** Es una llamada bloqueante en la ruta de carga,
  añadida por el mismo trabajo cuya tesis es que nada debe colgar el agente. Un Ollama
  atascado dejaría el spinner girando.
- **La limpieza del test de integración no limpia.** `ChromaManager.delete()` borra y
  reinicializa la colección, así que en `chroma_db_eval/` se acumulan colecciones
  `agente_*` huérfanas. Inofensivo para los datos reales, pero crece sin límite.
- **`WEB_SEARCH_PROVIDER` sigue en `config.py` sin que nadie lo lea.** Es la misma
  configuración muerta que se limpió; se escapó porque el test solo prohíbe la palabra
  "tavily".

### Si el uso real lo pide

- **GPU: Vulkan sí detecta la Radeon 760M.** Medido el 2026-09-06. Ollama descarta la
  GPU por ROCm (`dropping ROCm device — no rocblas support for gfx target`,
  `gfx1103` no está en su lista), pero con `OLLAMA_IGPU_ENABLE=1` la reconoce por
  Vulkan: `library=Vulkan name=Vulkan0 description="AMD Radeon"`. **No se llegó a
  medir la velocidad** — hace falta `sudo` para levantar un segundo Ollama contra
  `/usr/share/ollama/.ollama/models`. Línea base en CPU con `llama3.1:8b`: 8.9 s
  carga+inferencia, 3.4 s inferencia sola.

  Para probarlo:
  ```bash
  sudo mkdir -p /etc/systemd/system/ollama.service.d
  echo -e '[Service]\nEnvironment="OLLAMA_IGPU_ENABLE=1"' | sudo tee /etc/systemd/system/ollama.service.d/gpu.conf
  sudo systemctl daemon-reload && sudo systemctl restart ollama
  ```
  Se deshace borrando ese fichero. Decisión de 2026-09-06: **se deja en CPU**, se
  comprará una GPU dedicada. Con una dedicada esto deja de importar; el interés de
  la nota es que la vía Vulkan existe si alguna vez hace falta exprimir la integrada.

- Búsqueda híbrida, bajo la condición de reversión descrita arriba.
- Reranking con cross-encoder. Rinde cuando ya hay buena recuperación base; hoy no habría
  cómo demostrar que aporta.
- Autenticación y aislamiento por usuario.
- Resumen automático de mensajes antiguos del historial.

### Deudas menores anotadas

- `sonda.py` llama a `__str__`/`__repr__` fuera del `try` en tres sitios. Solo alcanzable
  con objetos patológicos; aparcado a conciencia.
- `TAVILY_API_KEY` y `AGENT_CODE_REQUIRE_CONFIRM` siguen en `src/.env` como claves
  huérfanas. Inertes; se pueden borrar cuando quieras.
- El mensaje del commit `b9f1b15` contiene una afirmación que después se corrigió en el
  código. No se reescribió la historia.

---

## Dónde está la documentación

- `docs/superpowers/specs/` — diseño y decisiones, con sus porqués.
- `docs/superpowers/plans/` — los dos planes de implementación, tarea a tarea.
- `docs/superpowers/evals/` — histórico de mediciones de calidad, con la tabla de
  calibración del umbral.

---
---

# Histórico

> A partir de aquí, notas del origen del proyecto. **Caducadas**: mencionan Chainlit y
> NiceGUI (retiradas), comandos que ya no existen y una estructura anterior. Se conservan
> como registro de cómo empezó esto.

# Python + Ollama + Streamlit -> Interactuar con modelos de IA locales

Si estás buscando una solución para interactuar directamente con modelos de IA locales con Ollama, Te voy a mostrar una forma facil y eficaz de dar los primeros pasos para tu proyecto.

**Objetivo del Proyecto:**

Una aplicación Streamlit que permite a los usuarios interactuar con modelos de IA locales atendidos por Ollama, con una base construida para el futuro entrenamiento RAG (Recuperación-Generación Aumentada).

**1. Estructura del Proyecto:**

```
local_ollama_streamlit/
├── src/
│   ├── models/                 # Directory for model-specific code
│   │   ├── models.py           # Class to handle model-specific logic
│   │   └── query.py            # Class to handle Ollama interactions
│   ├── services/               # Directory for model-specific code
│   │   ├── call_enginer.py     # Class to handle model-specific logic
│   │   └── llm_service.py      # Class to handle Ollama interactions
│   ├── ui/                     # Directory for model-specific code
│   │   └── view.py             # Class to handle Ollama interactions
│   └── utils/                  # Utility functions
│   │   └── print_in_color.py   # Class to handle Ollama interactions
│   ├── .env                    # Environment variables
│   └── config.py               # Environment variables initialization
├── main.py                     # Main Streamlit application logic
├── README.md                   # Project description and setup instructions
└── requirements.txt            # Python dependencies
```

**2. Explicación:**

- **langchain:** Framework para construir aplicaciones basadas en IA.
- **streamlit:** Para crear la interfaz de la aplicación.
- **ollama:** Para obtener los modeles de AI de forma local.
- **python 3.9+:** Para ejecutar el proyecto.

**3. Requerimientos:**

```markdown
- Python 3.9+
- Ollama installed and a model downloaded (ollama pull llama3.2)
```

## Setup

1.  Clona el repositorio: `git clone <repository_url>`
2.  Ingresa por linea de comandos dentro del repositorio..
3.  Install dependencies: `pip install -r requirements.txt`

## Futura actualizacion

- Implementar Autenticación de usuarios.
- Implementación de chat con historial de conversación para el modelo.
- Implementacion de RAG. con chroma y postgressql.


He modernizado el sistema RAG para que sea compatible con las versiones actuales de LangChain (v0.2/v0.3) y he mejorado la arquitectura general:


   1. Dependencias Actualizadas: He actualizado requirements.txt con los nuevos paquetes modulares de LangChain (langchain-ollama, langchain-chroma, langchain-community, etc.) y he
      cambiado PyPDF2 por pypdf, que es el estándar actual.
   2. Gestión de Vectores (vectors.py):
       * Ahora utiliza una instancia persistente de Chroma vinculada correctamente a los embeddings de Ollama.
       * Se corrigió el método load_retriever que antes intentaba llamarse como método de clase, lo cual causaba errores.
       * El proceso de filtrado de duplicados es ahora más eficiente al manejar objetos Document de LangChain directamente.
   3. Carga de Documentos Local (local_rag.py):
       * He implementado cargadores estándar de LangChain para múltiples tipos de archivos: PDF, TXT, CSV, DOCX, MD y JSON.
       * El sistema ahora preserva los metadatos correctamente durante la carga.
   4. Servicio de LLM (llm_service.py):
       * Migrado de OllamaLLM a ChatOllama para un mejor manejo de conversaciones.
       * Implementado el uso de LCEL (prompt | model | parser) para una cadena de ejecución más limpia.
       * Añadido un sistema de prompts basado en roles (System/Human) para mejorar la precisión y el tono de las respuestas.
   5. Interfaz y Orquestación (main.py):
       * Se habilitó la generación real de respuestas (estaba comentada).
       * Se añadió caché de Streamlit (@st.cache_resource) para el gestor de vectores, lo que evita recargar la base de datos en cada interacción.
       * Se mejoró la pestaña de gestión de documentos para permitir re-indexar y resetear la base de datos desde la interfaz.


  El sistema ahora es mucho más robusto, rápido y fácil de mantener con las mejores prácticas actuales de LangChain.

  Cambios realizados:


   1. src/utils/local_rag.py:
       * La función add_documents ahora acepta un parámetro opcional uploaded_files.
       * Si se proporcionan archivos, se guardan físicamente en el directorio documents.
       * Se asegura de que el directorio documents exista antes de intentar guardar o leer.


   2. src/ui/view.py:
       * Actualizada la función show_docs_rag para incluir un componente st.file_uploader.
       * Ahora permite subir múltiples archivos (.pdf, .docx, .txt, .md).
       * Al hacer clic en "Index Documents", guarda los archivos nuevos y actualiza la base de datos vectorial.


   3. main.py:
       * Se integró la nueva vista de carga de documentos en la pestaña correspondiente.
       * Se movió el botón "Reset Database" a la barra lateral para una mejor organización.

  Resumen de Mejoras Arquitectónicas:


   1. Refactorización de ModelManager (src/models/model.py):
       * Ahora maneja múltiples proveedores (ollama y huggingface).
       * Sigue el principio de responsabilidad única, encargándose de listar los modelos disponibles para cada plataforma.
       * Para Hugging Face, proporciona una lista de modelos recomendados (Gemma, Llama 3, Mistral, etc.) optimizados para la API de inferencia.


   2. Evolución de LLMService (src/services/llm_service.py):
       * Se ha convertido en una clase flexible que puede instanciar el modelo correcto basándose en el proveedor seleccionado.
       * Utiliza HuggingFaceEndpoint y ChatHuggingFace para una integración nativa con el ecosistema de LangChain.


   3. Interfaz de Usuario Dinámica (src/ui/view.py):
       * Se añadió un selector de proveedor en la barra lateral.
       * La lista de modelos se actualiza automáticamente según el proveedor elegido.
       * Para Hugging Face, se permite elegir de una lista predefinida o ingresar manualmente cualquier Repo ID de la comunidad.


   4. Gestión de Configuración:
       * Actualizado src/config.py y src/.env para incluir LLM_PROVIDER y HUGGINGFACE_API_TOKEN.
       * Añadidas las dependencias necesarias (langchain-huggingface, huggingface_hub) en requirements.txt.

  Nota importante: Para usar Hugging Face, asegúrate de poner tu token en el archivo src/.env:
   1 HUGGINGFACE_API_TOKEN="tu_token_aqui"


  ¿Deseas que te ayude con alguna otra mejora en la estructura o funcionalidad?

   Cambios realizados:


   1. Dependencias: Se han añadido torch, transformers y accelerate al archivo requirements.txt. Estas son las librerías base para ejecutar modelos de IA localmente.
   2. Lógica del Servicio (llm_service.py):
       * He sustituido la conexión por API (HuggingFaceEndpoint) por una carga local (HuggingFacePipeline).
       * Detección de Hardware: El código ahora detecta automáticamente si tienes una GPU (CUDA) disponible. Si la tienes, la usará para que las respuestas sean mucho más rápidas. Si
         no, usará la CPU.
       * Descarga Automática: La primera vez que elijas un modelo de Hugging Face (ej. google/gemma-2-2b), Merlyn lo descargará automáticamente a tu disco local. Las siguientes veces ya
         estará disponible instantáneamente.


  Consideraciones:
   * Almacenamiento: Los modelos se guardarán en tu carpeta de usuario (normalmente en ~/.cache/huggingface). Asegúrate de tener espacio en disco (unos 5-10GB por modelo).
   * RAM: Al ser local, el consumo de RAM de tu PC subirá dependiendo del tamaño del modelo que elijas.


  ¿Hay algún modelo específico de Hugging Face que te gustaría probar primero? Si es así, puedes escribir su nombre (Repo ID) directamente en la interfaz de Merlyn.


  ✦ He realizado los cambios para usar llama-cpp-python en lugar de Transformers para el proveedor "huggingface":


   1. Instalación: He instalado llama-cpp-python y langchain-community.
   2. requirements.txt: Actualizado con las nuevas dependencias.
   3. llm_service.py: He reemplazado la lógica de carga. Ahora:
       * Utiliza LlamaCpp de LangChain.
       * Busca automáticamente archivos .gguf dentro de la ruta configurada en HF_MODELS_PATH.
       * Detecta si tienes GPU disponible para acelerar la ejecución (usando n_gpu_layers).
       * Configura el contexto dinámicamente basándose en tu CHUNK_SIZE.


  Nota: Cuando selecciones un modelo de la carpeta hugging_models en la UI, el sistema intentará cargarlo directamente
  como un archivo GGUF. ¡Ya puedes probar tus modelos locales!

  ✦ He actualizado la interfaz para que muestre la lista de documentos cargados en la base de datos:


   1. src/services/vectors.py: He añadido el método get_unique_sources() que recupera los nombres únicos de los archivos almacenados en ChromaDB.
   2. src/ui/view.py: He modificado show_docs_rag() para que llame a este método y muestre cada documento con un icono de página (📄) en la sección de "Upload New Data To Agent".


  Ahora, cuando entres en esa pestaña, verás el número total de fragmentos (chunks) y la lista detallada de los archivos que Merlyn ya conoce.

  ✦ Listo. He implementado la funcionalidad de eliminación manual:


   1. Lógica del Servidor: He añadido el método delete_source en ChromaManager para que elimine todos los vectores asociados al nombre del archivo (source) en ChromaDB.
   2. Interfaz de Usuario: He actualizado la vista para incluir un botón de papelera (🗑️) junto a cada documento. Al pulsarlo, el documento se borra de la base de datos y la página se
      recarga automáticamente para reflejar el cambio.


  Ya puedes gestionar tus documentos uno a uno desde la pestaña "Upload New Data To Agent".


  ✦ He completado las mejoras solicitadas para optimizar la carga de documentos:


   1. Velocidad (Batching): En src/services/vectors.py, ahora los fragmentos se envían a la base de datos en lotes de 50. Esto evita que Ollama se sobrecargue y mejora
      significativamente la estabilidad y velocidad del proceso de embeddings.
   2. Interfaz Clara (Feedback):
       * He implementado st.status en la pestaña de carga. Ahora verás un registro desplegable que dice exactamente qué está pasando (Leyendo archivo: Merlyn.pdf, Generando
         fragmentos..., etc.).
       * He añadido una barra de progreso real (st.progress) que se actualiza conforme se generan los embeddings de cada lote.
   3. Transparencia: El sistema ahora informa cuántos archivos está procesando y qué fase del proceso (lectura, filtrado o indexación) se está ejecutando en cada momento.


  Con estos cambios, la experiencia de alimentar a Merlyn con nueva información es mucho más rápida y visualmente informativa.


3 self._current_temperature: float = 0.7
4 self._max_tokens: int = 512          # Limita longitud para ganar velocidad
5 self._top_p: float = 0.9             # Estabilidad en la selección
6 self._stream: bool = True            # Mejora la percepción de velocidad
7 self._context_size: int = 2048       # Evita sobrecarga de memoria
8 self._gpu_layers: int = 32           # Si tienes GPU, acelera mucho la respuesta


 ¿Cuál es tu objetivo principal?
  Si lo que buscas es que el modelo empiece a escribir antes, activa stream. Si quieres que termine antes, reduce max_tokens y ajusta el context_size.


  ¿Te gustaría que investigue en tu código actual (llm_service.py) cómo están implementadas estas variables para ajustarlas?

▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀▀
 > muestrame como se podria implementar el chat_history si se usa redis para persistir la informacion y cada vez que s einicie el software pueda tener historial de conversacion y poder 
   borrar el chat. muestrame antes de hacer algo.                                                                                                                                        
▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄▄
✦ Para implementar la persistencia del historial con Redis, el flujo cambia de una lista en memoria (st.session_state) a una base de datos externa rápida.

  Aquí tienes la propuesta de arquitectura y código antes de realizar cambios:


  1. Requisito previo
  Necesitarías instalar la librería de Redis: pip install redis.

  2. Estructura de la Implementación

  La idea es usar una Lista en Redis (LPUSH/RPUSH) para almacenar los mensajes como objetos JSON.


  A. Clase de Servicio para Redis (src/services/history_service.py)
  Crearíamos un pequeño servicio para no ensuciar la lógica del LLM:


    1 import redis
    2 import json
    3
    4 class ChatHistoryRedis:
    5     def __init__(self, session_id: str, host='localhost', port=6379):
    6         self.r = redis.Redis(host=host, port=port, decode_responses=True)
    7         self.session_key = f"chat:{session_id}"
    8
    9     def add_message(self, role: str, content: str):
   10         message = json.dumps({"role": role, "content": content})
   11         self.r.rpush(self.session_key, message)
   12
   13     def get_history(self):
   14         # Recupera todos los mensajes de la lista
   15         messages = self.r.lrange(self.session_key, 0, -1)
   16         return [json.loads(m) for m in messages]
   17
   18     def clear_history(self):
   19         self.r.delete(self.session_key)


  B. Integración en main.py (Streamlit)
  En el inicio de tu aplicación, cargarías los mensajes desde Redis en lugar de inicializar una lista vacía:


    1 # main.py
    2 from src.services.history_service import ChatHistoryRedis
    3
    4 # Usamos un ID de sesión (puede ser fijo o por usuario)
    5 history_db = ChatHistoryRedis(session_id="user_01")
    6
    7 # 1. CARGAR AL INICIO
    8 if "messages" not in st.session_state:
    9     st.session_state.messages = history_db.get_history()
   10
   11 # 2. CUANDO EL USUARIO ENVÍA UN MENSAJE
   12 if prompt := st.chat_input():
   13     st.session_state.messages.append({"role": "user", "content": prompt})
   14     history_db.add_message("user", prompt) # Persistir en Redis
   15
   16     # ... obtener respuesta del LLM ...
   17
   18     st.session_state.messages.append({"role": "assistant", "content": response})
   19     history_db.add_message("assistant", response) # Persistir en Redis
   20
   21 # 3. BOTÓN PARA BORRAR EL CHAT
   22 if st.sidebar.button("Limpiar Historial"):
   23     history_db.clear_history()
   24     st.session_state.messages = []
  Ventajas de este enfoque:
   1. Persistencia: Si cierras la aplicación o se cae el servidor, el chat sigue ahí.
   2. Velocidad: Redis trabaja en RAM, por lo que la latencia es casi nula (ideal para no retrasar la respuesta del modelo).
   3. Escalabilidad: Si en el futuro tienes múltiples usuarios, solo necesitas cambiar el session_id.


    ✦ He completado la implementación de la persistencia del historial utilizando SQLite3.


  Cambios realizados:
   1. Nuevo Servicio (src/services/history_db.py): He creado la clase HistoryManager que gestiona una base de datos SQLite (chat_history.db) para almacenar los mensajes de forma
      permanente.
   2. Utilidades (src/utils/local_rag.py): He actualizado la función on_message para que acepte el gestor de historial y guarde cada interacción (usuario y asistente) en la base de
      datos.
   3. Flujo Principal (main.py):
       * Al iniciar la aplicación, el historial se carga automáticamente desde SQLite a la sesión de Streamlit.
       * Se utiliza @st.cache_resource para mantener una única conexión a la base de datos.
       * El botón "Limpiar chat" ahora también vacía la base de datos SQLite, permitiendo un reinicio completo.


  Ahora, aunque cierres y abras la aplicación, el historial de tus conversaciones se mantendrá intacto hasta que decidas borrarlo manualmente.

# Plan: Implementación de descarga de modelos y gestión de estado de carga

Este plan describe los cambios necesarios para añadir un botón de descarga de modelos de memoria y deshabilitar el botón de carga cuando un modelo ya está activo en la interfaz de Streamlit.

## Objetivos
1. Permitir al usuario liberar memoria (RAM/VRAM) descargando el modelo actual.
2. Mejorar la UX deshabilitando el botón de carga cuando no es necesario (modelo ya cargado).
3. Asegurar que la liberación de memoria sea efectiva mediante `gc.collect()` y `torch.cuda.empty_cache()`.

## Cambios Propuestos

### 1. `src/services/llm_service.py`
- Almacenar `model_name` en la instancia de `LLMService` para poder identificar qué modelo está cargado.

### 2. `src/ui/view.py`
- Actualizar `show_model_selection` para aceptar parámetros que indiquen si hay un modelo cargado y cuál es.
- Usar el parámetro `disabled` en `st.button` para el botón de carga.
- Añadir un nuevo botón "Descargar Modelo de Memoria" que se visualice solo si hay un modelo cargado.

### 3. `main.py`
- Pasar el estado actual del modelo a la vista.
- Implementar la lógica de descarga: poner `st.session_state.llm_service` a `None` y forzar la limpieza de memoria.

## Pasos de Implementación

1. **Modificar `src/services/llm_service.py`**:
    - Añadir `self.model_name = model_name` en el `__init__`.

2. **Modificar `src/ui/view.py`**:
    - Cambiar la firma de `show_model_selection(self, is_model_loaded: bool = False, loaded_model_name: str = None)`.
    - Lógica de deshabilitación: `load_disabled = is_model_loaded and (selected_model == loaded_model_name)`.
    - Retornar un diccionario con los estados de ambos botones.

3. **Modificar `main.py`**:
    - Capturar las acciones de la vista.
    - Implementar el bloque para `actions["unload"]`.

## Verificación
1. Iniciar la aplicación.
2. Seleccionar un modelo y cargarlo.
3. Verificar que el botón "Cargar Modelo" se deshabilita para ese modelo.
4. Pulsar "Descargar Modelo" y verificar que la advertencia de "Modelo no cargado" reaparece y el botón de carga se habilita de nuevo.
5. (Opcional) Monitorear el consumo de RAM/VRAM durante la descarga.


     Ideas para implementar mañana 18_03_2026
    -   Implementar redis para el manejo del historial del chat o revisar si se hace mejor con chroma db para no tener mas manejadores. (OK-sqlite3)
    -   Agregar funcion que permita por medio del flag(true, false) resumir los ultimos 10 mensajes del chat y borrarlos del redis y el chat history y guardar el resumen, siempre mantener el resumen cpn fecha y hora de realizado.-> Ya se maneja la fecha y el timepo, falta el resto.
    -   Se activara por medio de un flag(true, false).

    Comandos de lanzamiento para probar

cd /home/gutidev/Documents/Dev/Merlyn_2.0.1

# 1. Recrear entorno con una versión compatible (recomendado: 3.10/3.11)
python3.11 -m venv venv        # o el intérprete 3.10 que tengas
source venv/bin/activate
pip install -r requirements.txt
pip install chainlit            # falta en requirements.txt

# 2. Traer los modelos de Ollama que espera .env (o edítalo para usar qwen2.5-coder:7b)
ollama pull llama3.2
ollama pull nomic-embed-text-v2-moe

# 3a. Probar la app Streamlit (la más completa/mantenida por el Readme)
streamlit run main.py

# 3b. Probar la app Chainlit
chainlit run app.py -w

# 3c. Probar la app NiceGUI
python nicegui_app.py

# 4. Smoke test de la capa RAG/Chroma sin levantar UI
python -m src.test.test_chroma