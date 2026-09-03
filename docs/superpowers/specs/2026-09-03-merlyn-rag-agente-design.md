# Merlyn — Rediseño de recuperación y fiabilidad del agente

**Fecha:** 2026-09-03
**Estado:** aprobado, pendiente de plan de implementación

## 1. Objetivo

Convertir Merlyn en una **herramienta personal sólida**: que las respuestas del
RAG sean buenas y verificables, y que el agente sea fiable. No es un producto
multiusuario, no se despliega para terceros y no necesita autenticación por el momento, esto sera otra etapa.

Los dos dolores concretos que motivan el trabajo, en palabras del usuario:

1. La calidad de las respuestas del RAG.
2. El agente no es de fiar.

Todo lo demás en este documento existe únicamente para servir a esos dos puntos.

## 2. Decisiones cerradas

| Decisión | Valor |
|---|---|
| Destino | Herramienta personal sólida (fiabilidad y mantenibilidad) |
| Interfaz | **Solo Streamlit**. NiceGUI se retira |
| Corpus | Dos: notas/documentos personales **y** código/repos |
| Enfoque | Reparar recuperación y agente donde están rotos, sin reescribir la capa |

## 2b. Cambio de alcance — 2026-09-03, decidido por el usuario durante la ejecucion

**Las Tasks 7 y 8 (fusion por rango RRF + indice lexico BM25) se retiran del alcance.**

Motivo, con datos medidos y no supuestos: el instrumento de evaluacion da
**MRR = 1.0000 en el corpus `codigo`** con busqueda densa sola — las 8 preguntas,
incluidas las 4 de identificador exacto (`obtener_si_vigente`, `CacheExpirable`,
`aplicar_descuento_por_volumen`, `calcular_total_con_iva`), salen en primera
posicion. La justificacion original de la hibrida era que la densa falla con
identificadores exactos y BM25 los rescata. En este corpus, no falla.

Limitacion que se asume conscientemente: el corpus de evaluacion son 10 ficheros
de codigo con nombres deliberadamente distintos, construidos para que no hubiera
ambiguedad. Un repositorio real tiene cientos de ficheros con funciones de nombre
parecido, que es donde la busqueda densa se degrada y la lexica gana. **El
instrumento no representa ese caso.** La decision de retirar la hibrida se toma
sabiendolo, prefiriendo no construir complejidad que no se puede validar.

Si en el uso real la recuperacion sobre codigo resulta pobre, la via de vuelta
esta abierta y documentada: endurecer el corpus de evaluacion con identificadores
parecidos entre ficheros, confirmar que el MRR de `codigo` baja de 1.0, y
entonces implementar la hibrida con una metrica capaz de demostrar que aporta.

Queda sin efecto en consecuencia:
- La restriccion global sobre `BM25Retriever` / `EnsembleRetriever` (§ constraints).
- El §6.2 (fusion por rango) y el §6.3 (indice lexico) completos.
- Las claves `peso_denso` y `peso_lexico` de `CORPORA` (§5), sin consumidor.
- La dependencia `rank_bm25`.

El §6.4 (retirar el fallback silencioso) y el §6.5 (visibilidad y citas) **siguen
en pie y sin cambios**: son independientes de la hibrida y son los que atacan
directamente la queja de calidad que motivo el proyecto.

## 3. Fuera de alcance

Se descartan explícitamente para que el plan no derive:

- Autenticación, multiusuario, aislamiento de datos por usuario, se deja para despues.
- Docker, despliegue, separación cliente/servidor, API HTTP propia, se deja para despues.
- Reranking con cross-encoder. Rinde cuando ya hay buena recuperación base;
  hoy no la hay. Se reconsidera cuando la métrica de la sección 8 lo justifique.
- Implementar el proveedor de búsqueda Tavily.
- Extraer un núcleo `merlyn/` sin UI como proyecto propio. Solo se desenreda
  el acoplamiento que queda expuesto al retirar NiceGUI.
- Migrar los 39 fragmentos ya indexados. Son 2 PDFs: se reindexan.

## 4. Estructura objetivo

Movimientos mínimos. No se reorganiza nada que no lo pida el trabajo.

**Se retira**

- `nicegui_app.py`
- `src/ui/theme.py` (solo servía a NiceGUI)

**Se desenreda**

`src/utils/local_rag.py` hace hoy dos trabajos que no se hablan: ingesta de
documentos y pintar el chat en Streamlit. Además obliga a que la app NiceGUI
importe Streamlit entero sin usarlo. Se parte en:

- `src/services/ingest.py` — carga, enrutado y troceado. **Sin `import streamlit`.**
- `src/ui/chat.py` — `on_message`, `show_chat_history`.

**Se añade**

`src/services/retrieval.py`. Hoy `src/services/vectors.py` mezcla administrar el
índice (añadir, contar, borrar fuentes) con buscar en él. La búsqueda es justo la
parte que va a crecer — híbrida, con fusión y citas — y no cabe sana dentro del
gestor del almacén.

- `vectors.py` → el almacén: colecciones, alta, recuento, borrado por fuente.
- `retrieval.py` → dada una consulta, qué fragmentos y de dónde.

## 5. Corpus y troceado

Una colección Chroma por tipo de corpus, en lugar del saco único
`personal_asystant`:

| | `notas` | `codigo` |
|---|---|---|
| Troceado | `RecursiveCharacterTextSplitter` | `RecursiveCharacterTextSplitter.from_language(...)` |
| `chunk_size` | 800 | 1500 |
| `chunk_overlap` | 150 | 200 |
| Peso denso (RRF) | 0.7 | 0.4 |
| Peso léxico (RRF) | 0.3 | 0.6 |

**Enrutado en la ingesta, por extensión de fichero.** Las extensiones de código
(`.py`, `.js`, `.ts`, `.java`, `.go`, `.rs`, `.rb`, `.php`, `.cpp`, `.c`, `.cs`)
van a `codigo` con el splitter del lenguaje correspondiente; el resto va a
`notas`. El mapa extensión → `Language` es una tabla explícita, no inferencia.

**Selección de corpus en la UI.** Se elige sobre qué corpus se pregunta (uno o
ambos). Con un saco único, un `top-5` gastado en fragmentos del CV al preguntar
por código es contexto desperdiciado.

**Datos existentes.** La colección `personal_asystant` se descarta. Los 2 PDFs de
`documents/` se reindexan hacia `notas`.

## 6. Recuperación

### 6.1 Cambio de contrato

`ChromaManager.get_context_from_query()` devuelve hoy un `str` con los textos
pegados por `"\n\n".join(...)`. En ese `join` se pierden origen, página y score,
y con ellos toda posibilidad de citar o de diagnosticar.

El nuevo `retrieve()` devuelve fragmentos estructurados:

```python
@dataclass(frozen=True)
class Hit:
    text: str
    source: str        # ruta del fichero de origen
    locator: str       # página del PDF o rango de líneas
    score: float       # score fusionado (RRF)

@dataclass(frozen=True)
class RetrievalResult:
    hits: list[Hit]
    empty_reason: str | None   # None si hay hits; motivo legible si no
```

Ensamblar eso en un prompt numerado (`[1]`, `[2]`, ...) es una función aparte,
`assemble_context(result) -> str`. El system prompt instruye al modelo a citar
por número.

### 6.2 Fusión por rango (RRF), no por score

`ChromaManager.load_retriever()` usa `search_type="similarity_score_threshold"` y
está roto: los embeddings de Ollama no producen scores normalizados a `[0,1]`, el
filtro descarta todo. El propio código lo documenta en
`src/services/agent_service.py`.

Ese problema reaparecería, peor, al mezclar denso con BM25: son escalas
incomparables. La *reciprocal rank fusion* usa solo posiciones, no valores, así
que es inmune por construcción:

```
score(d) = Σ_r  peso_r / (60 + rango_r(d))
```

Los pesos por corpus están en la tabla de la sección 5.

### 6.3 Índice léxico

Dependencia directa de `rank_bm25`, **no** de `BM25Retriever`/`EnsembleRetriever`
de LangChain. Motivo verificado contra el entorno instalado: `BM25Retriever` vive
en `langchain_community`, oficialmente *sunset*, y `EnsembleRetriever` solo existe
ya en `langchain_classic`, el shim de compatibilidad deprecado. La fusión es
~20 líneas propias que no caducan.

El índice se reconstruye en memoria al arrancar, leyendo los fragmentos de Chroma.
**Límite conocido:** válido hasta el orden de decenas de miles de fragmentos; más
allá habría que persistirlo.

### 6.4 Estado "no encontré nada"

`ChromaManager.get_context_from_query()` tiene hoy un fallback que, cuando el
filtro de score descarta todos los resultados, **devuelve igualmente todos los
resultados sin filtrar**. El LLM recibe fragmentos irrelevantes creyéndolos
buenos. Este fallback se elimina: si no hay nada relevante, `RetrievalResult`
vuelve vacío con motivo, la UI lo dice y el prompt declara explícitamente que no
hay contexto.

**Limitación asumida y declarada:** decidir "esto no es relevante" con embeddings
sin normalizar es genuinamente difícil. Cualquier umbral fijado hoy sería
arbitrario. El umbral se conserva pero **se calibra contra el set de evaluación
de la sección 8**, no a ojo.

### 6.5 Visibilidad

La UI muestra los fragmentos recuperados con su fuente. Esto es lo que ataca de
verdad la queja de calidad: permite distinguir *"recuperó mal"* de *"recuperó
bien y el modelo respondió mal"*. Son dos problemas con soluciones opuestas y hoy
son indistinguibles desde fuera.

## 7. Fiabilidad del agente

### 7.1 Filtro de capacidades

Ollama expone en `/api/show` un campo `capabilities`. La pestaña Agente solo
lista modelos que declaran `tools`.

### 7.2 Sonda al cargar

El filtro es necesario pero **no suficiente**: `qwen2.5-coder:7b` declara `tools`
y aun así no dispara `tool_calls` reales en este entorno (documentado en el
Readme y verificado). Por eso, al cargar el agente se hace una llamada mínima con
una herramienta trivial y se comprueba que llega un `tool_calls` estructurado. Si
no llega, se avisa antes de gastar una conversación descubriéndolo.

Con el filtro y la sonda en su sitio, **se retira el parche cosmético** de
`main.py` que detecta JSON crudo en la respuesta y lo disfraza de mensaje de
error. Trataba el síntoma.

### 7.3 Timeouts

Agujero real: `fetch_webpage` → `src/utils/web_extractor.py:extrac_from_website`
llama a `WebBaseLoader.load()` **sin timeout**; una web lenta cuelga el agente
indefinidamente. `AGENT_RUN_TIMEOUT` no lo salva porque solo se comprueba *entre*
pasos del grafo.

Arreglo: acotar cada herramienta individualmente (incluida `fetch_webpage`), y
mantener el deadline entre pasos como red de seguridad.

**Límite declarado:** Python no puede matar un hilo. Una llamada colgada a nivel
C sigue sin ser interrumpible. Se acotan las causas reales; no se promete un
timeout absoluto.

### 7.4 Configuración muerta

Se retiran de la UI de Configuración:

- La opción `tavily` de `WEB_SEARCH_PROVIDER`. Solo hay implementación de `ddgs`;
  hoy la UI ofrece una opción que no hace nada.
- `AGENT_CODE_REQUIRE_CONFIRM`. Se lee, se muestra y se guarda, pero **nunca se
  consulta**. La confirmación manual queda siempre activa, que es el
  comportamiento real y el valor seguro.

También se retira `Context Size` de la barra lateral. Hoy se guarda en
`View._context_size` y nunca llega al modelo: es un control que no controla nada.
Conectarlo a `num_ctx` sería una funcionalidad nueva, no un arreglo, y queda
fuera de este ciclo.

## 8. Medición y pruebas

Dos niveles, y la distinción es deliberada.

### Nivel 1 — unitarias, sin Ollama

Funciones puras, rápidas y deterministas. Aquí aplica TDD:

- Fusión RRF: orden correcto, pesos aplicados, estabilidad ante empates.
- Enrutado fichero → corpus por extensión.
- Selección de splitter por lenguaje.
- Contrato de `RetrievalResult` vacío (que `empty_reason` se puebla y `hits`
  queda vacío, sin fallback a resultados sin filtrar).
- Ensamblado de contexto numerado y sus citas.

### Nivel 2 — evaluación de recuperación, requiere Ollama

- **Corpus fijo y versionado** en `tests/fixtures/corpus/`: unas notas y unos
  `.py` pequeños. **No** los documentos reales del usuario: son personales y, si
  el corpus cambia bajo los pies, los números dejan de ser comparables entre sí,
  que es lo único que les da valor.
- **Set dorado** en `tests/golden/retrieval.yaml`: ~15 preguntas con la fuente
  que debería recuperarse.
- **Métrica: recall@5** — ¿aparece el fragmento correcto entre los 5 recuperados?
- **No necesita LLM.** Evaluar recuperación no exige generar respuestas: es más
  rápido, determinista y gratis, y aísla lo que se quiere medir del ruido de la
  generación.

### Estado actual de los tests

`src/test/test_chroma.py` y `src/test/test_agent_service.py` son scripts con
`print()` y sin un solo assert: no fallan aunque el comportamiento se rompa.
Pasan a pytest, que se añade a `requirements.txt`.

## 9. Fases

Cada fase termina con un criterio de aceptación verificable.

| # | Fase | Criterio de aceptación |
|---|---|---|
| 0 | `git init`, fijar versiones en `requirements.txt`, unificar la version de Python | Repo con commit base; `pip install -r requirements.txt` reproduce el entorno; una sola version de Python declarada |
| 1 | Instrumento de medida + **baseline** | recall@5 del sistema actual, medido y anotado |
| 2 | Estructura: retirar NiceGUI, partir `local_rag.py`, crear `retrieval.py` | **El baseline no se mueve.** Unitarias en verde |
| 3 | Colecciones + troceado por tipo | recall@5 medido y comparado con el baseline |
| 4 | Híbrida + RRF + citas + fin del fallback silencioso | recall@5 medido; citas visibles en la UI |
| 5 | Agente: filtro, sonda, timeouts, config muerta | Modelo sin `tools` no seleccionable; sonda avisa; `fetch_webpage` acotado |
| 6 | Limpieza final y Readme | Readme refleja una sola UI y el flujo real |

La fase 2 es la única que se juzga por **no** cambiar nada. Un refactor que mueve
la métrica no es un refactor: es un cambio de comportamiento no declarado.

Las fases 3 y 4 son secuenciales. La fase 5 es independiente del RAG y puede ir
en paralelo.

## 10. Riesgos y límites conocidos

| Riesgo | Mitigación |
|---|---|
| El umbral de relevancia sigue siendo un número elegido | Se calibra contra el set dorado (§6.4), no a ojo |
| BM25 en memoria no escala indefinidamente | Límite declarado (§6.3); persistir si se supera |
| Un modelo que declara `tools` puede aun así fallar | Sonda en tiempo de ejecución además del filtro (§7.2) |
| Una llamada colgada a nivel C no es interrumpible | Límite declarado (§7.3); se acotan las causas reales |
| El entorno corre LangChain 1.x con código escrito para 0.3 | Fijar versiones en fase 0 antes de tocar nada más |
| Tres versiones de Python en conflicto: `.python-version` dice 3.10.11, `setup_poyect.sh` instala 3.12.0, el `.venv` real corre 3.14.7 | Unificar en fase 0 y corregir `setup_poyect.sh` en consecuencia |
| Ollama es obligatorio incluso usando OpenRouter | `ChromaManager` fija `OllamaEmbeddings`. Se documenta; no se aborda en este ciclo |

## 11. Verificado contra el entorno

Comprobado en el `.venv` real antes de cerrar el diseño, no asumido:

- `RecursiveCharacterTextSplitter.from_language` disponible, 28 lenguajes, Python incluido.
- `BM25Retriever` solo en `langchain_community` (*sunset*) y `langchain_classic` (deprecado).
- `EnsembleRetriever` solo en `langchain_classic`. **Motivo de no usar LangChain para la fusión.**
- `rank_bm25` **no** instalado: hay que añadirlo a `requirements.txt`.
- `/api/show` de Ollama devuelve `capabilities: ['completion', 'tools']` para `llama3.2`.
- `qwen2.5-coder:7b` declara `tools` pese a no dispararlas. **Motivo de la sonda.**
- Entorno actual: Python 3.14.7, langchain 1.3.13, langgraph 1.2.9, chromadb 1.5.9.
- Estado de datos: 39 fragmentos, 2 fuentes; 2 conversaciones, 6 mensajes.
