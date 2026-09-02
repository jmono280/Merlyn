# Plan de implementación — Recuperación RAG

> **Para agentes ejecutores:** SUB-SKILL REQUERIDA: usa `superpowers:subagent-driven-development` (recomendado) o `superpowers:executing-plans` para implementar este plan tarea a tarea. Los pasos usan casillas (`- [ ]`) para seguimiento.

**Goal:** Que las respuestas del RAG de Merlyn sean buenas y verificables: dos corpus con troceado propio, recuperación híbrida fusionada por rango, citas visibles y un número que diga si cada cambio mejoró o empeoró.

**Architecture:** Se conserva Chroma y la forma general del proyecto. Se parte `vectors.py` en almacén (`vectors.py`) y búsqueda (`retrieval.py`), se aísla la fusión (`fusion.py`) y el índice léxico (`lexical.py`) como unidades puras y testeables sin servicios. La ingesta enruta cada fichero a la colección `notas` o `codigo` según su extensión, con un splitter distinto para cada una. La recuperación consulta ambos índices y los fusiona por posición, nunca por score.

**Tech Stack:** Python, Streamlit, LangChain 1.x, ChromaDB, Ollama (embeddings `nomic-embed-text-v2-moe`), `rank_bm25`, pytest.

**Spec:** `docs/superpowers/specs/2026-09-03-merlyn-rag-agente-design.md`

## Global Constraints

- **Solo Streamlit.** Ningún fichero nuevo o modificado bajo `src/services/` puede importar `streamlit`.
- **La fusión no usa LangChain.** `BM25Retriever` (`langchain_community`, *sunset*) y `EnsembleRetriever` (`langchain_classic`, deprecado) están prohibidos. Se depende de `rank_bm25` directamente.
- **Fusión por rango, nunca por score.** Los scores de relevancia de Chroma con embeddings de Ollama son incoherentes: medidos en este proyecto van de `-0.0003` a `0.39`, y Chroma emite `UserWarning: Relevance scores must be between 0 and 1`.
- **Nunca devolver resultados sin filtrar como si estuvieran filtrados.** Es el defecto central que se viene a corregir.
- **Corpus de evaluación fijo y versionado.** Nunca se evalúa contra `documents/`, que es personal y cambiante.
- **Nombres de corpus:** exactamente `notas` y `codigo` (sin tilde), en `src/config.py:CORPORA`.
- **Idioma del código:** identificadores y docstrings en español, como el resto del proyecto.

## Contexto medido antes de empezar

Verificado contra el entorno real, no asumido:

| Dato | Valor |
|---|---|
| `RAG_SCORE_THRESHOLD` configurado | `0.1` |
| Consultas típicas donde el umbral descarta **todo** | **3 de 5** |
| Rango real de scores observado | `-0.0003` a `0.3921` |
| Estado actual del índice | 39 fragmentos, 2 fuentes |
| `rank_bm25` instalado | **No.** Hay que añadirlo |

Consecuencia: hoy el fallback de `get_context_from_query` se dispara en la mayoría de consultas, así que el sistema entrega los `top-k` **sin filtrar** creyendo que filtró. La percepción de "mala calidad" tiene aquí su causa principal.

---

### Task 1: Fundación reproducible

**Files:**
- Modify: `requirements.txt`
- Modify: `.python-version`
- Modify: `setup_poyect.sh`
- Create: `pytest.ini`
- Test: `tests/test_entorno.py`

**Interfaces:**
- Consumes: nada.
- Produces: `pytest` ejecutable desde la raíz; `rank_bm25` y `pyyaml` disponibles para tareas posteriores.

- [ ] **Step 1: Escribir el test que falla**

Crear `tests/test_entorno.py`:

```python
"""Verifica que el entorno declarado es el entorno real."""
import sys


def test_dependencias_de_recuperacion_disponibles():
    """rank_bm25 y pyyaml son necesarios para la busqueda hibrida y el set dorado."""
    import rank_bm25  # noqa: F401
    import yaml       # noqa: F401


def test_version_de_python_coincide_con_la_declarada():
    declarada = open(".python-version").read().strip()
    real = f"{sys.version_info.major}.{sys.version_info.minor}"
    assert declarada.startswith(real), (
        f".python-version declara {declarada} pero el interprete es {real}"
    )


def test_fusion_no_depende_de_langchain_deprecado():
    """Las piezas sunset/deprecadas no deben acabar en el arbol de imports."""
    import src.services  # noqa: F401
    assert "langchain_classic" not in sys.modules
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/test_entorno.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'rank_bm25'`, y el test de versión falla porque `.python-version` dice `3.10.11` mientras el intérprete es `3.14`.

- [ ] **Step 3: Crear la configuración de pytest**

Crear `pytest.ini`:

```ini
[pytest]
testpaths = tests
python_files = test_*.py
markers =
    ollama: requiere un servidor Ollama en marcha con los modelos del .env
filterwarnings =
    ignore::DeprecationWarning
```

- [ ] **Step 4: Fijar las dependencias**

Regenerar `requirements.txt` con versiones exactas del entorno que funciona, y añadir lo que falta:

```bash
.venv/bin/pip install rank_bm25 pyyaml pytest
.venv/bin/pip freeze > requirements.txt
```

Después, revisar `requirements.txt` a mano y **eliminar** las líneas de `nicegui`, `pywebview`, `PyQt5` y `PyQtWebEngine`: la UI de NiceGUI se retira en la Task 4 y arrastrarlas obligaría a instalar Qt sin motivo.

- [ ] **Step 5: Unificar la versión de Python**

Escribir en `.python-version` la versión real del intérprete (`3.14`), y corregir `setup_poyect.sh`, que hoy instala `3.12.0` y contradice tanto a `.python-version` como al `.venv` real:

```bash
sed -i 's/3\.12\.0/3.14/g' setup_poyect.sh
```

- [ ] **Step 6: Ejecutar los tests y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/test_entorno.py -v`
Expected: 3 passed.

- [ ] **Step 7: Commit**

```bash
git add requirements.txt .python-version setup_poyect.sh pytest.ini tests/test_entorno.py
git commit -m "chore: fijar dependencias y unificar version de Python

Anade rank_bm25 y pyyaml, retira las dependencias de NiceGUI/Qt y
resuelve el conflicto de tres versiones de Python declaradas."
```

---

### Task 2: Corpus de evaluación fijo y set dorado

**Files:**
- Create: `tests/fixtures/corpus/notas/reunion-abril.md`
- Create: `tests/fixtures/corpus/notas/gastos-viaje.md`
- Create: `tests/fixtures/corpus/codigo/cache.py`
- Create: `tests/fixtures/corpus/codigo/facturacion.py`
- Create: `tests/golden/retrieval.yaml`
- Test: `tests/unit/test_set_dorado.py`

**Interfaces:**
- Consumes: `pyyaml` (Task 1).
- Produces: `tests/golden/retrieval.yaml` con entradas `{pregunta, corpus, fuente_esperada}`; consumido por el arnés de la Task 3.

- [ ] **Step 1: Crear el corpus de notas**

`tests/fixtures/corpus/notas/reunion-abril.md`:

```markdown
# Reunion de planificacion — 14 de abril

Asistentes: Ana, Bruno, Carla.

Se acordo posponer el lanzamiento del portal de clientes hasta septiembre
porque la integracion con el proveedor de pagos no estara lista antes.

Carla queda como responsable de la migracion de la base de datos.
El presupuesto aprobado para la migracion es de 12.000 euros.
```

`tests/fixtures/corpus/notas/gastos-viaje.md`:

```markdown
# Gastos del viaje a Lisboa

Vuelos: 240 euros. Hotel tres noches: 310 euros.
Dietas: 90 euros. Taxis y transporte publico: 45 euros.

El total reembolsable asciende a 685 euros.
La politica de la empresa exige guardar los tickets durante cinco anos.
```

- [ ] **Step 2: Crear el corpus de código**

`tests/fixtures/corpus/codigo/cache.py`:

```python
"""Cache en memoria con expiracion por tiempo."""
import time


class CacheExpirable:
    def __init__(self, ttl_segundos=300):
        self._ttl = ttl_segundos
        self._datos = {}

    def guardar(self, clave, valor):
        self._datos[clave] = (valor, time.time())

    def obtener_si_vigente(self, clave):
        """Devuelve el valor si no ha expirado, o None si expiro o no existe."""
        if clave not in self._datos:
            return None
        valor, guardado_en = self._datos[clave]
        if time.time() - guardado_en > self._ttl:
            del self._datos[clave]
            return None
        return valor

    def invalidar_todo(self):
        self._datos.clear()
```

`tests/fixtures/corpus/codigo/facturacion.py`:

```python
"""Calculo de importes de factura con impuestos y descuentos."""


def aplicar_descuento_por_volumen(importe, unidades):
    """Descuento del 5% a partir de 50 unidades, 12% a partir de 200."""
    if unidades >= 200:
        return importe * 0.88
    if unidades >= 50:
        return importe * 0.95
    return importe


def calcular_total_con_iva(base_imponible, tipo_iva=0.21):
    return round(base_imponible * (1 + tipo_iva), 2)
```

- [ ] **Step 3: Crear el set dorado**

`tests/golden/retrieval.yaml`:

```yaml
# Cada entrada: una pregunta y la fuente que DEBERIA recuperarse.
# La fuente es el nombre de fichero, no la ruta completa.
preguntas:
  - pregunta: "hasta cuando se pospuso el lanzamiento del portal"
    corpus: notas
    fuente_esperada: reunion-abril.md
  - pregunta: "quien es responsable de la migracion de base de datos"
    corpus: notas
    fuente_esperada: reunion-abril.md
  - pregunta: "cual es el presupuesto aprobado para la migracion"
    corpus: notas
    fuente_esperada: reunion-abril.md
  - pregunta: "quienes asistieron a la reunion de planificacion"
    corpus: notas
    fuente_esperada: reunion-abril.md
  - pregunta: "cuanto costo el hotel en Lisboa"
    corpus: notas
    fuente_esperada: gastos-viaje.md
  - pregunta: "cual es el total reembolsable del viaje"
    corpus: notas
    fuente_esperada: gastos-viaje.md
  - pregunta: "cuantos anos hay que guardar los tickets"
    corpus: notas
    fuente_esperada: gastos-viaje.md
  - pregunta: "obtener_si_vigente"
    corpus: codigo
    fuente_esperada: cache.py
  - pregunta: "como se invalida la cache entera"
    corpus: codigo
    fuente_esperada: cache.py
  - pregunta: "cuanto dura por defecto el ttl de la cache"
    corpus: codigo
    fuente_esperada: cache.py
  - pregunta: "CacheExpirable"
    corpus: codigo
    fuente_esperada: cache.py
  - pregunta: "aplicar_descuento_por_volumen"
    corpus: codigo
    fuente_esperada: facturacion.py
  - pregunta: "descuento a partir de 200 unidades"
    corpus: codigo
    fuente_esperada: facturacion.py
  - pregunta: "que tipo de iva se aplica por defecto"
    corpus: codigo
    fuente_esperada: facturacion.py
  - pregunta: "calcular_total_con_iva"
    corpus: codigo
    fuente_esperada: facturacion.py
```

Nota de diseño: cuatro preguntas son **identificadores exactos** (`obtener_si_vigente`, `CacheExpirable`, `aplicar_descuento_por_volumen`, `calcular_total_con_iva`). Son las que la búsqueda densa falla y la léxica acierta: existen para que la mejora de la Task 8 sea visible en el número.

- [ ] **Step 4: Escribir el test que valida el set dorado**

Crear `tests/unit/test_set_dorado.py`:

```python
"""El set dorado es el instrumento de medida: si esta mal, todo lo demas miente."""
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[1]
GOLDEN = RAIZ / "golden" / "retrieval.yaml"
CORPUS = RAIZ / "fixtures" / "corpus"


def cargar_set_dorado():
    return yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["preguntas"]


def test_el_set_dorado_tiene_las_entradas_esperadas():
    assert len(cargar_set_dorado()) == 15


def test_toda_fuente_esperada_existe_en_el_corpus():
    """Una fuente_esperada mal escrita haria imposible acertar: recall 0 siempre."""
    ficheros = {p.name for p in CORPUS.rglob("*") if p.is_file()}
    for entrada in cargar_set_dorado():
        assert entrada["fuente_esperada"] in ficheros, (
            f"{entrada['fuente_esperada']} no existe en tests/fixtures/corpus/"
        )


def test_todo_corpus_declarado_es_valido():
    for entrada in cargar_set_dorado():
        assert entrada["corpus"] in {"notas", "codigo"}


def test_la_fuente_esperada_vive_en_el_corpus_declarado():
    for entrada in cargar_set_dorado():
        ruta = CORPUS / entrada["corpus"] / entrada["fuente_esperada"]
        assert ruta.is_file(), f"{ruta} no existe"
```

- [ ] **Step 5: Ejecutar y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_set_dorado.py -v`
Expected: 4 passed.

- [ ] **Step 6: Commit**

```bash
git add tests/fixtures tests/golden tests/unit/test_set_dorado.py
git commit -m "test: corpus de evaluacion fijo y set dorado de 15 preguntas

Cuatro preguntas son identificadores exactos, donde la busqueda densa
falla: existen para que la mejora de la hibrida sea medible."
```

---

### Task 3: Arnés de evaluación y baseline del sistema actual

**Files:**
- Create: `tests/eval/__init__.py`
- Create: `tests/eval/arnes.py`
- Create: `tests/eval/medir.py`
- Create: `docs/superpowers/evals/2026-09-03-baseline.md`

**Interfaces:**
- Consumes: set dorado (Task 2), `ChromaManager` actual.
- Produces:
  - `arnes.indexar_corpus_de_prueba() -> dict[str, ChromaManager]` — indexa las fixtures en colecciones `eval_notas` / `eval_codigo` y las devuelve por nombre de corpus.
  - `arnes.recall_en_k(recuperador, k=5) -> tuple[float, list[dict]]` — devuelve la fracción de aciertos y el detalle por pregunta.
  - `recuperador` es cualquier `Callable[[str, str, int], list[str]]` que recibe `(pregunta, corpus, k)` y devuelve **nombres de fichero fuente ordenados por relevancia**.

- [ ] **Step 1: Escribir el arnés**

Crear `tests/eval/__init__.py` vacío y `tests/eval/arnes.py`:

```python
"""Arnes de evaluacion de recuperacion. No necesita LLM: mide solo recuperacion."""
from pathlib import Path

import yaml
from langchain_core.documents import Document

from src.services.vectors import ChromaManager

RAIZ = Path(__file__).resolve().parents[1]
CORPUS = RAIZ / "fixtures" / "corpus"
GOLDEN = RAIZ / "golden" / "retrieval.yaml"

COLECCIONES_EVAL = {"notas": "eval_notas", "codigo": "eval_codigo"}


def cargar_set_dorado():
    return yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["preguntas"]


def indexar_corpus_de_prueba(chunk_size=500, chunk_overlap=50):
    """Indexa las fixtures en colecciones dedicadas y devuelve un manager por corpus.

    Los valores por defecto son los del sistema ACTUAL (cfg.CHUNK_SIZE=500,
    CHUNK_OVERLAP=50), para que el baseline mida lo que hay hoy.
    """
    managers = {}
    for corpus, coleccion in COLECCIONES_EVAL.items():
        manager = ChromaManager(collection_name=coleccion)
        try:
            manager.delete()  # arrancar siempre de cero: el numero debe ser reproducible
        except Exception:
            pass
        manager = ChromaManager(collection_name=coleccion)
        manager.chunk_size = chunk_size
        manager.chunk_overlap = chunk_overlap

        docs = []
        for ruta in sorted((CORPUS / corpus).iterdir()):
            docs.append(Document(
                page_content=ruta.read_text(encoding="utf-8"),
                metadata={"source": ruta.name},
            ))
        manager.add_documents(docs)
        managers[corpus] = manager
    return managers


def recall_en_k(recuperador, k=5):
    """Fraccion de preguntas cuya fuente esperada aparece entre las k recuperadas."""
    detalle = []
    aciertos = 0
    for entrada in cargar_set_dorado():
        fuentes = recuperador(entrada["pregunta"], entrada["corpus"], k)
        acerto = entrada["fuente_esperada"] in fuentes[:k]
        aciertos += int(acerto)
        detalle.append({
            "pregunta": entrada["pregunta"],
            "corpus": entrada["corpus"],
            "esperada": entrada["fuente_esperada"],
            "recuperadas": fuentes[:k],
            "acierto": acerto,
        })
    return aciertos / len(detalle), detalle
```

- [ ] **Step 2: Escribir el recuperador que replica el sistema actual**

Crear `tests/eval/medir.py`:

```python
"""Ejecuta la evaluacion e imprime recall@5. Requiere Ollama en marcha.

Uso: .venv/bin/python -m tests.eval.medir
"""
import warnings

warnings.filterwarnings("ignore")

from tests.eval.arnes import indexar_corpus_de_prueba, recall_en_k  # noqa: E402


def construir_recuperador_actual(managers):
    """Replica exactamente la ruta de recuperacion de hoy.

    ChromaManager.get_context_from_query() devuelve un str con los textos
    pegados y TIRA los metadatos, asi que no se puede medir a traves de el.
    Se llama al mismo similarity_search_with_relevance_scores subyacente y se
    leen las fuentes ANTES de que el join las descarte. Se replica tambien el
    fallback actual, para que el baseline mida el comportamiento real.
    """
    import src.config as cfg

    def recuperar(pregunta, corpus, k):
        vs = managers[corpus].vectorstore
        resultados = vs.similarity_search_with_relevance_scores(pregunta, k=k)
        relevantes = [d for d, s in resultados if s > cfg.RAG_SCORE_THRESHOLD]
        if not relevantes and resultados:          # el fallback silencioso actual
            relevantes = [d for d, _ in resultados]
        return [d.metadata.get("source", "?") for d in relevantes]

    return recuperar


def main():
    managers = indexar_corpus_de_prueba()
    recall, detalle = recall_en_k(construir_recuperador_actual(managers), k=5)

    for fila in detalle:
        marca = "OK  " if fila["acierto"] else "FALLO"
        print(f"{marca} [{fila['corpus']:>6}] {fila['pregunta'][:52]:<52} -> {fila['recuperadas'][:3]}")

    print()
    print(f"recall@5 = {recall:.2%}  ({sum(f['acierto'] for f in detalle)}/{len(detalle)})")


if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Ejecutar la medición**

Run: `.venv/bin/python -m tests.eval.medir`
Expected: imprime 15 filas y una línea `recall@5 = NN.NN%`. Debe completarse sin excepción. Si Ollama no está en marcha, falla con error de conexión: arrancarlo antes.

- [ ] **Step 4: Anotar el baseline**

Crear `docs/superpowers/evals/2026-09-03-baseline.md` con el número obtenido:

```markdown
# Baseline de recuperación — 2026-09-03

Medido con `.venv/bin/python -m tests.eval.medir` sobre el sistema **antes**
de cualquier cambio: colección única, troceado 500/50, búsqueda densa,
umbral 0.1 con fallback silencioso.

**recall@5 = <PEGAR EL NUMERO OBTENIDO>**

Este es el número contra el que se compara todo cambio posterior.
La fase de reestructuración (Task 4 y 5) **no debe moverlo**.

## Detalle por pregunta

<PEGAR LA SALIDA COMPLETA DEL COMANDO>
```

Sustituir ambos marcadores por la salida real. No dejar los marcadores en el fichero.

- [ ] **Step 5: Commit**

```bash
git add tests/eval docs/superpowers/evals
git commit -m "test: arnes de evaluacion recall@5 y baseline del sistema actual

El recuperador de baseline replica la ruta actual, incluido el fallback
silencioso, leyendo las fuentes antes de que el join las descarte."
```

---

### Task 4: Retirar NiceGUI y desenredar la ingesta de la UI

**Files:**
- Delete: `nicegui_app.py`
- Delete: `src/ui/theme.py`
- Delete: `src/utils/local_rag.py`
- Delete: `src/test/test_chroma.py` (su valor lo asume el arnes de la Task 3)
- **Conservar** `src/test/test_agent_service.py`: pertenece al plan de fiabilidad del agente
- Create: `src/services/ingest.py`
- Create: `src/ui/chat.py`
- Modify: `main.py` (imports de `local_rag`)
- Modify: `src/ui/view.py:7` (import de `add_documents`)
- Test: `tests/unit/test_capas.py`

**Interfaces:**
- Consumes: nada nuevo.
- Produces:
  - `src.services.ingest.add_documents(chroma=None, uploaded_files=None, progress_callback=None) -> None`
  - `src.services.ingest.load_document(file_path: str) -> list[Document]`
  - `src.services.ingest.reset_database(chroma=None) -> None`
  - `src.ui.chat.on_message(query_text, response, elapsed_time, history_manager=None, conversation_id=None) -> None`
  - `src.ui.chat.show_chat_history() -> None`

**Refactor puro: el baseline de la Task 3 no debe moverse.**

- [ ] **Step 1: Escribir el test que falla**

Crear `tests/unit/test_capas.py`:

```python
"""La capa de servicios no puede depender de la UI."""
import ast
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SERVICIOS = RAIZ / "src" / "services"


def imports_de(ruta):
    arbol = ast.parse(ruta.read_text(encoding="utf-8"))
    nombres = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            nombres.update(a.name.split(".")[0] for a in nodo.names)
        elif isinstance(nodo, ast.ImportFrom) and nodo.module:
            nombres.add(nodo.module.split(".")[0])
    return nombres


def test_ningun_servicio_importa_streamlit():
    for ruta in SERVICIOS.glob("*.py"):
        assert "streamlit" not in imports_de(ruta), f"{ruta.name} importa streamlit"


def test_existe_el_modulo_de_ingesta():
    import src.services.ingest as ingest
    assert hasattr(ingest, "add_documents")
    assert hasattr(ingest, "load_document")
    assert hasattr(ingest, "reset_database")


def test_los_helpers_de_chat_viven_en_la_capa_de_ui():
    import src.ui.chat as chat
    assert hasattr(chat, "on_message")
    assert hasattr(chat, "show_chat_history")


def test_local_rag_ya_no_existe():
    assert not (RAIZ / "src" / "utils" / "local_rag.py").exists()


def test_el_smoke_test_de_chroma_fue_sustituido_por_el_arnes():
    """test_chroma.py era un script con prints y sin asserts; lo sustituye tests/eval/."""
    assert not (RAIZ / "src" / "test" / "test_chroma.py").exists()
    assert (RAIZ / "tests" / "eval" / "arnes.py").exists()


def test_nicegui_retirado():
    assert not (RAIZ / "nicegui_app.py").exists()
    assert not (RAIZ / "src" / "ui" / "theme.py").exists()
    assert "nicegui" not in (RAIZ / "requirements.txt").read_text()
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_capas.py -v`
Expected: FAIL — `src.services.ingest` no existe todavía.

- [ ] **Step 3: Crear `src/services/ingest.py`**

Copiar de `src/utils/local_rag.py` todo **salvo** `on_message`, `show_chat_history` y el bloque `if __name__ == "__main__":`. Eliminar `import streamlit as st`. El resto (`LOADERS`, `load_document`, `add_documents`, `reset_database`, `docs_directory`) se conserva idéntico. Corregir la profundidad de la ruta raíz, que cambia al subir el fichero un nivel:

```python
# en local_rag.py estaba a tres dirname(); desde src/services/ basta con tres tambien:
_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
docs_directory = os.path.join(_project_root, "documents")
```

Verificar con: `.venv/bin/python -c "from src.services.ingest import docs_directory; print(docs_directory)"` — debe imprimir la ruta absoluta a `<raiz>/documents`.

- [ ] **Step 4: Crear `src/ui/chat.py`**

```python
"""Helpers de presentacion del chat en Streamlit."""
import streamlit as st


def on_message(query_text, response, elapsed_time, history_manager=None, conversation_id=None):
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    user_msg = {"role": "user", "content": query_text}
    assistant_msg = {"role": "assistant", "content": response, "elapsed_time": elapsed_time}

    st.session_state.chat_history.append(user_msg)
    st.session_state.chat_history.append(assistant_msg)

    if history_manager and conversation_id is not None:
        history_manager.save_message(conversation_id, user_msg["role"], user_msg["content"])
        history_manager.save_message(
            conversation_id, assistant_msg["role"], assistant_msg["content"], elapsed_time
        )


def show_chat_history():
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    for message in st.session_state.chat_history:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if message["role"] == "assistant" and message.get("elapsed_time"):
                st.caption(f"respondido en {message['elapsed_time']} segundos")
```

- [ ] **Step 5: Actualizar los importadores y borrar lo retirado**

En `main.py`, sustituir:

```python
from src.utils.local_rag import on_message, show_chat_history
```

por:

```python
from src.ui.chat import on_message, show_chat_history
```

En `src/ui/view.py` línea 7, sustituir `from src.utils.local_rag import add_documents` por `from src.services.ingest import add_documents`.

Después borrar lo retirado:

```bash
git rm nicegui_app.py src/ui/theme.py src/utils/local_rag.py
git rm src/test/test_chroma.py  # test_agent_service.py se conserva para el plan 2
```

- [ ] **Step 6: Ejecutar los tests y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: todo en verde. `test_capas.py` con 6 passed.

- [ ] **Step 7: Verificar que el baseline NO se movió**

Run: `.venv/bin/python -m tests.eval.medir`
Expected: **exactamente el mismo `recall@5`** que en `docs/superpowers/evals/2026-09-03-baseline.md`.

Si cambió, el refactor alteró comportamiento: parar e investigar antes de commitear. Un refactor que mueve la métrica no es un refactor.

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "refactor: retirar NiceGUI y separar ingesta de presentacion

local_rag.py hacia dos trabajos sin relacion (ingesta y pintar el chat en
Streamlit) y obligaba a la app NiceGUI a importar Streamlit sin usarlo.
Se parte en services/ingest.py y ui/chat.py. Sin cambio de comportamiento:
recall@5 identico al baseline."
```

---

### Task 5: Contrato de recuperación con fuentes y estado vacío

**Files:**
- Create: `src/services/retrieval.py`
- Test: `tests/unit/test_contrato_recuperacion.py`

**Interfaces:**
- Consumes: `ChromaManager` (`src/services/vectors.py`).
- Produces:
  - `Hit(text: str, source: str, locator: str, score: float)` — dataclass congelada.
  - `RetrievalResult(hits: list[Hit], empty_reason: str | None)` — dataclass congelada.
  - `localizador(metadata: dict) -> str`
  - `assemble_context(resultado: RetrievalResult) -> str`
  - `Recuperador(managers: dict[str, ChromaManager])` con `.recuperar(pregunta: str, corpus: str, k: int) -> RetrievalResult`

**Sigue siendo refactor: en esta tarea el fallback silencioso SE CONSERVA.** Se retira en la Task 9, como cambio de comportamiento deliberado y visible.

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/unit/test_contrato_recuperacion.py`:

```python
"""El contrato de recuperacion: fuentes preservadas y vacio explicito."""
import pytest

from src.services.retrieval import Hit, RetrievalResult, assemble_context, localizador


def test_localizador_de_pdf_usa_pagina_en_base_1():
    assert localizador({"page": 0, "source": "cv.pdf"}) == "p. 1"
    assert localizador({"page": 4, "source": "cv.pdf"}) == "p. 5"


def test_localizador_cae_a_indice_de_caracter_si_no_hay_pagina():
    assert localizador({"start_index": 928}) == "car. 928"


def test_localizador_vacio_si_no_hay_nada_util():
    assert localizador({}) == ""


def test_resultado_vacio_declara_el_motivo():
    r = RetrievalResult(hits=[], empty_reason="nada supero el umbral")
    assert r.hits == []
    assert r.empty_reason == "nada supero el umbral"


def test_resultado_con_hits_no_declara_motivo():
    r = RetrievalResult(hits=[Hit("texto", "a.md", "", 0.5)], empty_reason=None)
    assert r.empty_reason is None


def test_contexto_numerado_incluye_fuente_de_cada_fragmento():
    r = RetrievalResult(
        hits=[
            Hit("primer fragmento", "reunion.md", "", 0.9),
            Hit("segundo fragmento", "cv.pdf", "p. 2", 0.4),
        ],
        empty_reason=None,
    )
    contexto = assemble_context(r)
    assert "[1]" in contexto and "[2]" in contexto
    assert "reunion.md" in contexto
    assert "cv.pdf" in contexto and "p. 2" in contexto
    assert "primer fragmento" in contexto


def test_contexto_vacio_lo_dice_explicitamente():
    """El prompt NUNCA debe recibir un contexto vacio silencioso."""
    contexto = assemble_context(RetrievalResult(hits=[], empty_reason="sin resultados"))
    assert "sin resultados" in contexto or "No se encontro" in contexto
    assert contexto.strip() != ""


def test_hit_es_inmutable():
    h = Hit("t", "s", "l", 1.0)
    with pytest.raises(Exception):
        h.text = "otro"
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_contrato_recuperacion.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.services.retrieval'`.

- [ ] **Step 3: Implementar `src/services/retrieval.py`**

```python
"""Recuperacion: dada una consulta, que fragmentos y de donde.

Separado de vectors.py, que administra el almacen. Aqui vive lo que crece:
fusion, citas y el estado explicito de "no encontre nada".
"""
from dataclasses import dataclass

import src.config as cfg


@dataclass(frozen=True)
class Hit:
    text: str
    source: str
    locator: str
    score: float


@dataclass(frozen=True)
class RetrievalResult:
    hits: list
    empty_reason: str | None


def localizador(metadata: dict) -> str:
    """Ubicacion legible del fragmento dentro de su fuente."""
    if "page" in metadata:
        return f"p. {int(metadata['page']) + 1}"
    if "start_index" in metadata:
        return f"car. {metadata['start_index']}"
    return ""


def assemble_context(resultado: RetrievalResult) -> str:
    """Convierte el resultado en el bloque de contexto numerado del prompt."""
    if not resultado.hits:
        motivo = resultado.empty_reason or "sin resultados"
        return f"No se encontro contexto en los documentos indexados ({motivo})."

    bloques = []
    for i, hit in enumerate(resultado.hits, start=1):
        cabecera = f"[{i}] {hit.source}"
        if hit.locator:
            cabecera += f" ({hit.locator})"
        bloques.append(f"{cabecera}\n{hit.text}")
    return "\n\n".join(bloques)


class Recuperador:
    """Recuperacion densa. La hibrida entra en la Task 8."""

    def __init__(self, managers: dict):
        self._managers = managers

    def recuperar(self, pregunta: str, corpus: str, k: int = None) -> RetrievalResult:
        k = k or cfg.RAG_N_RESULTS
        vs = self._managers[corpus].vectorstore
        resultados = vs.similarity_search_with_relevance_scores(pregunta, k=k)

        if not resultados:
            return RetrievalResult(hits=[], empty_reason="el indice no devolvio nada")

        relevantes = [(d, s) for d, s in resultados if s > cfg.RAG_SCORE_THRESHOLD]
        # NOTA: fallback del sistema actual, conservado a proposito para que esta
        # tarea sea refactor puro. Se retira en la Task 9.
        if not relevantes:
            relevantes = resultados

        hits = [
            Hit(
                text=d.page_content,
                source=d.metadata.get("source", "?"),
                locator=localizador(d.metadata),
                score=float(s),
            )
            for d, s in relevantes
        ]
        return RetrievalResult(hits=hits, empty_reason=None)
```

- [ ] **Step 4: Ejecutar y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_contrato_recuperacion.py -v`
Expected: 8 passed.

- [ ] **Step 5: Verificar que el baseline sigue sin moverse**

Run: `.venv/bin/python -m tests.eval.medir`
Expected: el mismo `recall@5` del baseline. `retrieval.py` todavía no está conectado a la UI, así que no puede haber cambiado.

- [ ] **Step 6: Commit**

```bash
git add src/services/retrieval.py tests/unit/test_contrato_recuperacion.py
git commit -m "feat: contrato de recuperacion con fuentes, localizador y vacio explicito

get_context_from_query pegaba los textos con join y perdia origen, pagina
y score. Hit/RetrievalResult los preservan. El fallback silencioso se
conserva aqui a proposito; se retira en su propia tarea."
```

---

### Task 6: Dos corpus con troceado propio

**Files:**
- Modify: `src/config.py` (añadir `CORPORA`, `EXTENSIONES_CODIGO`)
- Create: `src/services/troceado.py`
- Modify: `src/services/ingest.py` (enrutado)
- Test: `tests/unit/test_troceado.py`

**Interfaces:**
- Consumes: `cfg.CORPORA`, `cfg.EXTENSIONES_CODIGO`.
- Produces:
  - `src.services.troceado.corpus_para(ruta: str) -> str` — `"codigo"` o `"notas"`.
  - `src.services.troceado.splitter_para(ruta: str)` — devuelve un `RecursiveCharacterTextSplitter` configurado.
  - `src.services.troceado.trocear(docs: list[Document], ruta: str) -> list[Document]`

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/unit/test_troceado.py`:

```python
"""Enrutado de fichero a corpus y eleccion de splitter. Funciones puras, sin Ollama."""
from langchain_core.documents import Document

from src.services.troceado import corpus_para, splitter_para, trocear


def test_las_extensiones_de_codigo_van_al_corpus_codigo():
    for ruta in ["a.py", "b.js", "c.ts", "d.java", "e.go", "f.rs", "g.rb",
                 "h.php", "i.cpp", "j.c", "k.cs"]:
        assert corpus_para(ruta) == "codigo", ruta


def test_el_resto_va_al_corpus_notas():
    for ruta in ["cv.pdf", "notas.md", "datos.csv", "info.txt", "contrato.docx"]:
        assert corpus_para(ruta) == "notas", ruta


def test_el_enrutado_ignora_mayusculas_en_la_extension():
    assert corpus_para("Modulo.PY") == "codigo"


def test_el_enrutado_funciona_con_rutas_completas():
    assert corpus_para("/home/u/proyecto/src/servicio.py") == "codigo"
    assert corpus_para("/home/u/docs/informe.pdf") == "notas"


def test_cada_corpus_usa_su_tamano_de_fragmento():
    assert splitter_para("a.py")._chunk_size == 1500
    assert splitter_para("a.md")._chunk_size == 800


def test_el_troceado_de_python_no_parte_la_cabecera_de_una_funcion():
    codigo = "\n\n".join(
        f"def funcion_{i}(a, b):\n    " + "\n    ".join([f"x{j} = a + b + {j}" for j in range(40)])
        for i in range(6)
    )
    trozos = trocear([Document(page_content=codigo, metadata={"source": "m.py"})], "m.py")
    assert len(trozos) > 1, "el fixture debe generar varios fragmentos"
    for t in trozos:
        # Ninguna linea 'def' puede quedar cortada a medias
        for linea in t.page_content.splitlines():
            if linea.startswith("def "):
                assert linea.rstrip().endswith(":"), f"cabecera partida: {linea!r}"


def test_el_troceado_conserva_los_metadatos_de_origen():
    doc = Document(page_content="hola " * 500, metadata={"source": "n.md", "extra": 1})
    for t in trocear([doc], "n.md"):
        assert t.metadata["source"] == "n.md"
        assert t.metadata["extra"] == 1
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_troceado.py -v`
Expected: FAIL — `No module named 'src.services.troceado'`.

- [ ] **Step 3: Añadir la configuración de corpus**

Añadir al final de `src/config.py`:

```python
# ── Corpus ─────────────────────────────────────────────────────────────────────
# Dos corpus con necesidades opuestas: las notas piden troceado semantico y
# consultas vagas; el codigo pide respetar la sintaxis y acertar en tokens
# exactos. Los pesos son los de la fusion por rango (ver services/fusion.py).
CORPORA = {
    "notas": {
        "coleccion": "merlyn_notas",
        "chunk_size": 800,
        "chunk_overlap": 150,
        "peso_denso": 0.7,
        "peso_lexico": 0.3,
    },
    "codigo": {
        "coleccion": "merlyn_codigo",
        "chunk_size": 1500,
        "chunk_overlap": 200,
        "peso_denso": 0.4,
        "peso_lexico": 0.6,
    },
}
```

- [ ] **Step 4: Implementar `src/services/troceado.py`**

```python
"""Enrutado de fichero a corpus y troceado consciente del tipo de contenido."""
import os

from langchain_text_splitters import Language, RecursiveCharacterTextSplitter

import src.config as cfg

# Tabla explicita: nada de inferir el lenguaje. Verificado contra
# langchain_text_splitters: los 11 miembros de Language existen.
EXTENSIONES_CODIGO = {
    ".py": Language.PYTHON,
    ".js": Language.JS,
    ".ts": Language.TS,
    ".java": Language.JAVA,
    ".go": Language.GO,
    ".rs": Language.RUST,
    ".rb": Language.RUBY,
    ".php": Language.PHP,
    ".cpp": Language.CPP,
    ".c": Language.C,
    ".cs": Language.CSHARP,
}


def corpus_para(ruta: str) -> str:
    """'codigo' si la extension es de un lenguaje conocido, 'notas' en caso contrario."""
    extension = os.path.splitext(ruta)[1].lower()
    return "codigo" if extension in EXTENSIONES_CODIGO else "notas"


def splitter_para(ruta: str):
    corpus = corpus_para(ruta)
    ajustes = cfg.CORPORA[corpus]
    comunes = {
        "chunk_size": ajustes["chunk_size"],
        "chunk_overlap": ajustes["chunk_overlap"],
        "add_start_index": True,
    }
    if corpus == "codigo":
        lenguaje = EXTENSIONES_CODIGO[os.path.splitext(ruta)[1].lower()]
        return RecursiveCharacterTextSplitter.from_language(lenguaje, **comunes)
    return RecursiveCharacterTextSplitter(**comunes)


def trocear(docs, ruta: str):
    return splitter_para(ruta).split_documents(docs)
```

- [ ] **Step 5: Ejecutar y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_troceado.py -v`
Expected: 7 passed.

- [ ] **Step 6: Enrutar en la ingesta**

En `src/services/ingest.py`, dentro de `add_documents`, agrupar por corpus antes de indexar. Sustituir el bloque que acumula `all_docs` y llama una sola vez a `chroma.add_documents(...)` por:

```python
from src.services.troceado import corpus_para, trocear
from src.services.vectors import ChromaManager
import src.config as cfg

# ... dentro de add_documents, tras leer los ficheros:
por_corpus = {}
for filename in files_to_process:
    file_path = os.path.join(docs_directory, filename)
    docs = load_document(file_path)
    for doc in docs:
        if "source" not in doc.metadata:
            doc.metadata["source"] = filename
    if not docs:
        continue
    corpus = corpus_para(filename)
    por_corpus.setdefault(corpus, []).extend(trocear(docs, filename))

for corpus, trozos in por_corpus.items():
    manager = ChromaManager(collection_name=cfg.CORPORA[corpus]["coleccion"])
    manager.add_documents(docs=trozos, progress_callback=progress_callback)
```

Como `trocear` ya devuelve fragmentos, `ChromaManager.add_documents` no debe volver a trocear: en `src/services/vectors.py`, extraer el troceado a un parámetro `ya_troceado=False` y saltarlo cuando sea `True`, pasando `ya_troceado=True` desde aquí.

- [ ] **Step 7: Descartar la colección antigua y reindexar**

El spec (§5) descarta la colección única `personal_asystant`. Son 2 PDFs: se
reindexan hacia `notas` en segundos, sin migración.

```bash
.venv/bin/python -c "
from src.services.vectors import ChromaManager
try:
    ChromaManager(collection_name='personal_asystant').delete()
    print('coleccion personal_asystant descartada')
except Exception as e:
    print('ya no existia:', e)
from src.services.ingest import add_documents
add_documents(progress_callback=lambda m, p: print(f'{p:5.0%} {m}'))
"
```

Verificar el reparto resultante:

```bash
.venv/bin/python -c "
import src.config as cfg
from src.services.vectors import ChromaManager
for nombre, a in cfg.CORPORA.items():
    print(nombre, '->', ChromaManager(collection_name=a['coleccion']).count_documents(), 'fragmentos')
"
```

Expected: `notas` con los fragmentos de los 2 PDFs, `codigo` a 0 (todavía no hay
fuentes de código en `documents/`).

- [ ] **Step 8: Medir**

```bash
.venv/bin/python -m tests.eval.medir
```

Actualizar `tests/eval/arnes.py` para que `indexar_corpus_de_prueba` use los tamaños de `cfg.CORPORA` por corpus en lugar de los valores 500/50 fijos, y `medir.py` para reportar también el desglose por corpus.

Anotar el resultado en `docs/superpowers/evals/2026-09-03-corpus-separados.md` con el mismo formato que el baseline, indicando la diferencia respecto a él.

- [ ] **Step 9: Commit**

```bash
git add src/config.py src/services/troceado.py src/services/ingest.py src/services/vectors.py tests/
git add docs/superpowers/evals
git commit -m "feat: dos corpus con troceado propio

Notas y codigo tienen necesidades opuestas: un unico saco con troceado
500/50 por caracteres los servia mal a ambos. El codigo pasa a trocearse
respetando la sintaxis del lenguaje."
```

---

### Task 7: Fusión por rango (RRF)

**Files:**
- Create: `src/services/fusion.py`
- Test: `tests/unit/test_fusion.py`

**Interfaces:**
- Consumes: nada. Función pura, sin Ollama, sin Chroma.
- Produces: `src.services.fusion.fusionar_por_rango(listas: list[list[str]], pesos: list[float], k: int = 60) -> list[tuple[str, float]]`

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/unit/test_fusion.py`:

```python
"""Fusion reciproca por rango. Pura: sin servicios, sin red, determinista."""
import pytest

from src.services.fusion import fusionar_por_rango


def test_una_sola_lista_conserva_el_orden():
    assert [d for d, _ in fusionar_por_rango([["a", "b", "c"]], [1.0])] == ["a", "b", "c"]


def test_un_documento_en_ambas_listas_sube_por_encima_de_los_exclusivos():
    """'b' es segundo en ambas; 'a' y 'c' son primeros solo en una."""
    orden = [d for d, _ in fusionar_por_rango([["a", "b"], ["c", "b"]], [1.0, 1.0])]
    assert orden[0] == "b"


def test_los_pesos_inclinan_el_resultado():
    # Misma estructura, pesos opuestos: gana el primero de la lista mas pesada.
    con_denso = fusionar_por_rango([["a"], ["b"]], [0.9, 0.1])
    con_lexico = fusionar_por_rango([["a"], ["b"]], [0.1, 0.9])
    assert con_denso[0][0] == "a"
    assert con_lexico[0][0] == "b"


def test_es_inmune_a_la_escala_de_los_scores():
    """Solo entran posiciones. No hay forma de pasar un score: es el punto."""
    a = fusionar_por_rango([["x", "y"], ["y", "x"]], [1.0, 1.0])
    b = fusionar_por_rango([["x", "y"], ["y", "x"]], [1.0, 1.0])
    assert a == b


def test_los_empates_se_rompen_de_forma_estable():
    """Mismo score -> orden alfabetico, para que la metrica sea reproducible."""
    resultado = fusionar_por_rango([["b", "a"], ["a", "b"]], [1.0, 1.0])
    assert [d for d, _ in resultado] == ["a", "b"]


def test_lista_vacia_devuelve_vacio():
    assert fusionar_por_rango([[], []], [1.0, 1.0]) == []


def test_numero_de_pesos_debe_coincidir_con_el_de_listas():
    with pytest.raises(ValueError):
        fusionar_por_rango([["a"], ["b"]], [1.0])


def test_la_constante_k_amortigua_las_primeras_posiciones():
    """Con k grande las diferencias de posicion pesan menos."""
    ajustada = fusionar_por_rango([["a", "b"]], [1.0], k=1)
    plana = fusionar_por_rango([["a", "b"]], [1.0], k=1000)
    brecha_ajustada = ajustada[0][1] - ajustada[1][1]
    brecha_plana = plana[0][1] - plana[1][1]
    assert brecha_ajustada > brecha_plana
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_fusion.py -v`
Expected: FAIL — `No module named 'src.services.fusion'`.

- [ ] **Step 3: Implementar `src/services/fusion.py`**

```python
"""Fusion reciproca por rango (RRF).

Combina varias listas de resultados usando SOLO la posicion de cada documento,
nunca su score. Es deliberado: los scores de relevancia de Chroma con embeddings
de Ollama no estan normalizados a [0,1] -- medidos en este proyecto van de
-0.0003 a 0.39 -- y los de BM25 estan en otra escala distinta por completo.
Cualquier combinacion por valor heredaria ese problema; la combinacion por
posicion es inmune a el por construccion.
"""


def fusionar_por_rango(listas, pesos, k: int = 60):
    """Fusiona listas de ids ordenadas por relevancia.

    Args:
        listas: una lista de ids por recuperador, cada una ordenada de mas a
            menos relevante.
        pesos: peso de cada recuperador, en el mismo orden.
        k: constante de amortiguacion. 60 es el valor convencional; amortigua la
            diferencia entre las primeras posiciones para que un unico
            recuperador muy seguro no domine la fusion.

    Returns:
        Lista de (id, score) ordenada de mayor a menor score. Los empates se
        rompen por id ascendente, para que el resultado sea reproducible.
    """
    if len(listas) != len(pesos):
        raise ValueError(
            f"Se recibieron {len(listas)} listas y {len(pesos)} pesos; deben coincidir."
        )

    scores = {}
    for lista, peso in zip(listas, pesos):
        for posicion, doc_id in enumerate(lista):
            scores[doc_id] = scores.get(doc_id, 0.0) + peso / (k + posicion + 1)

    return sorted(scores.items(), key=lambda par: (-par[1], par[0]))
```

- [ ] **Step 4: Ejecutar y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_fusion.py -v`
Expected: 8 passed.

- [ ] **Step 5: Commit**

```bash
git add src/services/fusion.py tests/unit/test_fusion.py
git commit -m "feat: fusion reciproca por rango

Combina por posicion, no por score. Los scores de Chroma con embeddings de
Ollama no estan normalizados y los de BM25 viven en otra escala: cualquier
combinacion por valor heredaria ese problema."
```

---

### Task 8: Índice léxico y recuperación híbrida

**Files:**
- Create: `src/services/lexical.py`
- Modify: `src/services/retrieval.py`
- Test: `tests/unit/test_lexical.py`

**Interfaces:**
- Consumes: `rank_bm25` (Task 1), `fusionar_por_rango` (Task 7), `cfg.CORPORA` (Task 6).
- Produces:
  - `src.services.lexical.tokenizar(texto: str) -> list[str]`
  - `src.services.lexical.IndiceLexico(textos: list[str], ids: list[str])` con `.buscar(consulta: str, k: int) -> list[str]`
  - `Recuperador.recuperar()` pasa a ser híbrido.

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/unit/test_lexical.py`:

```python
"""Indice lexico BM25. Puro: sin Ollama, sin Chroma."""
from src.services.lexical import IndiceLexico, tokenizar


def test_el_tokenizador_conserva_identificadores_completos():
    """Es la razon de ser del indice lexico: 'obtener_si_vigente' es UN token."""
    assert "obtener_si_vigente" in tokenizar("def obtener_si_vigente(self, clave):")


def test_el_tokenizador_normaliza_mayusculas():
    assert tokenizar("CacheExpirable") == ["cacheexpirable"]


def test_el_tokenizador_separa_por_puntuacion():
    assert tokenizar("a.b(c, d)") == ["a", "b", "c", "d"]


def test_el_tokenizador_conserva_numeros():
    assert "200" in tokenizar("a partir de 200 unidades")


def test_encuentra_por_identificador_exacto():
    indice = IndiceLexico(
        textos=[
            "def guardar(self, clave, valor): ...",
            "def obtener_si_vigente(self, clave): ...",
            "def invalidar_todo(self): ...",
        ],
        ids=["a", "b", "c"],
    )
    assert indice.buscar("obtener_si_vigente", k=1) == ["b"]


def test_devuelve_como_mucho_k_resultados():
    indice = IndiceLexico(["uno dos", "dos tres", "tres cuatro"], ["a", "b", "c"])
    assert len(indice.buscar("dos", k=2)) == 2


def test_indice_vacio_no_revienta():
    assert IndiceLexico([], []).buscar("lo que sea", k=5) == []


def test_consulta_sin_coincidencias_no_revienta():
    indice = IndiceLexico(["hola mundo"], ["a"])
    assert isinstance(indice.buscar("zzzz", k=5), list)
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_lexical.py -v`
Expected: FAIL — `No module named 'src.services.lexical'`.

- [ ] **Step 3: Implementar `src/services/lexical.py`**

```python
"""Indice lexico BM25 sobre los fragmentos de un corpus.

Depende de rank_bm25 directamente, NO de BM25Retriever: ese vive en
langchain_community, oficialmente sunset, y EnsembleRetriever solo existe ya en
langchain_classic, deprecado. Son ~30 lineas: no merece la pena atarlas a algo
que se retira.

El indice se construye en memoria al arrancar. Valido hasta el orden de decenas
de miles de fragmentos; mas alla habria que persistirlo.
"""
import re

from rank_bm25 import BM25Okapi

# Un identificador es UN token: 'obtener_si_vigente' no se parte. Es justo lo que
# la busqueda densa no acierta y esta si.
_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")


def tokenizar(texto: str) -> list:
    return [t.lower() for t in _TOKEN.findall(texto)]


class IndiceLexico:
    def __init__(self, textos, ids):
        if len(textos) != len(ids):
            raise ValueError("textos e ids deben tener la misma longitud")
        self._ids = list(ids)
        self._vacio = not textos
        if not self._vacio:
            self._bm25 = BM25Okapi([tokenizar(t) for t in textos])

    def buscar(self, consulta: str, k: int) -> list:
        """Ids ordenados de mas a menos relevante, como mucho k."""
        if self._vacio:
            return []
        scores = self._bm25.get_scores(tokenizar(consulta))
        posiciones = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
        return [self._ids[i] for i in posiciones[:k]]
```

- [ ] **Step 4: Ejecutar y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_lexical.py -v`
Expected: 8 passed.

- [ ] **Step 5: Hacer híbrido el `Recuperador`**

En `src/services/retrieval.py`, sustituir la clase `Recuperador` por:

```python
class Recuperador:
    """Recuperacion hibrida: densa (embeddings) + lexica (BM25), fusionadas por rango."""

    def __init__(self, managers: dict):
        self._managers = managers
        self._indices = {}
        self._fragmentos = {}
        for corpus, manager in managers.items():
            self._construir_indice_lexico(corpus, manager)

    def _construir_indice_lexico(self, corpus, manager):
        """Lee los fragmentos de Chroma y levanta el indice BM25 en memoria."""
        datos = manager.collection.get(include=["documents", "metadatas"])
        ids = datos.get("ids", [])
        textos = datos.get("documents", []) or []
        metadatos = datos.get("metadatas", []) or []
        self._fragmentos[corpus] = {
            doc_id: (texto, meta or {})
            for doc_id, texto, meta in zip(ids, textos, metadatos)
        }
        self._indices[corpus] = IndiceLexico(textos, ids)

    def recuperar(self, pregunta: str, corpus: str, k: int = None) -> RetrievalResult:
        k = k or cfg.RAG_N_RESULTS
        ajustes = cfg.CORPORA[corpus]

        # Se pide mas de lo que se devuelve: la fusion necesita cola para trabajar.
        amplitud = k * 3

        vs = self._managers[corpus].vectorstore
        densos = vs.similarity_search_with_relevance_scores(pregunta, k=amplitud)
        ids_densos = [d.id for d, _ in densos]
        for d, _ in densos:
            self._fragmentos[corpus].setdefault(d.id, (d.page_content, d.metadata))

        ids_lexicos = self._indices[corpus].buscar(pregunta, k=amplitud)

        if not ids_densos and not ids_lexicos:
            return RetrievalResult(hits=[], empty_reason="ningun indice devolvio resultados")

        fusionados = fusionar_por_rango(
            [ids_densos, ids_lexicos],
            [ajustes["peso_denso"], ajustes["peso_lexico"]],
        )

        hits = []
        for doc_id, score in fusionados[:k]:
            texto, meta = self._fragmentos[corpus].get(doc_id, ("", {}))
            hits.append(Hit(
                text=texto,
                source=meta.get("source", "?"),
                locator=localizador(meta),
                score=score,
            ))
        return RetrievalResult(hits=hits, empty_reason=None)
```

Añadir arriba del fichero:

```python
from src.services.fusion import fusionar_por_rango
from src.services.lexical import IndiceLexico
```

- [ ] **Step 6: Medir**

Actualizar `tests/eval/medir.py` para que construya el recuperador híbrido en lugar del de baseline, y ejecutar:

Run: `.venv/bin/python -m tests.eval.medir`
Expected: `recall@5` **por encima** del baseline. Las cuatro preguntas de identificador exacto (`obtener_si_vigente`, `CacheExpirable`, `aplicar_descuento_por_volumen`, `calcular_total_con_iva`) deben pasar de FALLO a OK. Si no mejoran, el índice léxico no se está consultando: revisar antes de continuar.

Anotar en `docs/superpowers/evals/2026-09-03-hibrida.md`.

- [ ] **Step 7: Commit**

```bash
git add src/services/lexical.py src/services/retrieval.py tests/ docs/superpowers/evals
git commit -m "feat: recuperacion hibrida densa + BM25 fusionada por rango

Los embeddings densos fallan con identificadores exactos, que es la mitad
de las consultas sobre codigo. El indice lexico los acierta y la fusion por
rango los combina sin depender de escalas de score incomparables."
```

---

### Task 9: Retirar el fallback silencioso

**Files:**
- Modify: `src/services/retrieval.py`
- Test: `tests/unit/test_estado_vacio.py`

**Interfaces:**
- Consumes: `Recuperador` (Task 8).
- Produces: `RetrievalResult` con `hits=[]` y `empty_reason` poblado cuando nada supera el umbral.

**Este es el defecto central del spec.** Medido en este proyecto: con `RAG_SCORE_THRESHOLD=0.1`, en 3 de 5 consultas típicas el filtro descartaba todo y el fallback devolvía los `top-k` sin filtrar, que el LLM recibía como si estuvieran filtrados.

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/unit/test_estado_vacio.py`:

```python
"""Cuando no hay nada relevante, hay que decirlo, no entregar lo irrelevante."""
from src.services.retrieval import RetrievalResult, assemble_context, filtrar_por_umbral


def test_conserva_los_que_superan_el_umbral():
    candidatos = [("a", 0.9), ("b", 0.5), ("c", 0.05)]
    assert filtrar_por_umbral(candidatos, umbral=0.1) == [("a", 0.9), ("b", 0.5)]


def test_si_nada_supera_el_umbral_devuelve_vacio():
    """NO debe devolver la lista sin filtrar: ese era el fallback silencioso."""
    candidatos = [("a", 0.04), ("b", -0.0003)]
    assert filtrar_por_umbral(candidatos, umbral=0.1) == []


def test_lista_vacia_devuelve_vacio():
    assert filtrar_por_umbral([], umbral=0.1) == []


def test_el_umbral_cero_deja_pasar_lo_positivo():
    assert filtrar_por_umbral([("a", 0.01), ("b", -0.1)], umbral=0.0) == [("a", 0.01)]


def test_el_contexto_vacio_declara_el_motivo_al_modelo():
    contexto = assemble_context(
        RetrievalResult(hits=[], empty_reason="nada supero el umbral de relevancia")
    )
    assert "nada supero el umbral de relevancia" in contexto
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_estado_vacio.py -v`
Expected: FAIL — `cannot import name 'filtrar_por_umbral'`.

- [ ] **Step 3: Implementar el filtro y conectarlo**

Añadir a `src/services/retrieval.py`:

```python
def filtrar_por_umbral(candidatos, umbral):
    """Conserva los candidatos (id_o_doc, score) que superan el umbral.

    Si ninguno lo supera, devuelve lista vacia. NUNCA la lista sin filtrar:
    ese fallback existia en get_context_from_query y hacia que el LLM recibiera
    fragmentos irrelevantes creyendolos filtrados. Medido en este proyecto, se
    disparaba en 3 de cada 5 consultas tipicas.
    """
    return [(item, score) for item, score in candidatos if score > umbral]
```

Y en `Recuperador.recuperar`, aplicar el umbral a los resultados densos **antes** de fusionar, devolviendo vacío con motivo si todo se cae:

```python
        densos_filtrados = filtrar_por_umbral(densos, cfg.RAG_SCORE_THRESHOLD)
        ids_densos = [d.id for d, _ in densos_filtrados]
        for d, _ in densos_filtrados:
            self._fragmentos[corpus].setdefault(d.id, (d.page_content, d.metadata))

        ids_lexicos = self._indices[corpus].buscar(pregunta, k=amplitud)

        if not ids_densos and not ids_lexicos:
            return RetrievalResult(
                hits=[],
                empty_reason=(
                    f"nada supero el umbral de relevancia ({cfg.RAG_SCORE_THRESHOLD}) "
                    "ni coincidio lexicamente"
                ),
            )
```

- [ ] **Step 4: Ejecutar y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: todo verde.

- [ ] **Step 5: Calibrar el umbral contra el set dorado**

El umbral `0.1` heredado es arbitrario y demasiado alto para la escala real observada (`-0.0003` a `0.39`). Medir `recall@5` con varios valores:

```bash
for u in 0.0 0.02 0.05 0.1; do
  echo "== umbral $u =="
  RAG_SCORE_THRESHOLD=$u .venv/bin/python -m tests.eval.medir | tail -1
done
```

Elegir el valor con mejor `recall@5`; ante empate, el más alto (filtra más ruido). Escribirlo en `src/.env` como `RAG_SCORE_THRESHOLD` y anotar la tabla completa en `docs/superpowers/evals/2026-09-03-calibracion-umbral.md`.

Nota: `src/.env` está en `.gitignore` y no se versiona; el valor elegido queda documentado en el fichero de evaluación, que sí se versiona.

- [ ] **Step 6: Commit**

```bash
git add src/services/retrieval.py tests/unit/test_estado_vacio.py docs/superpowers/evals
git commit -m "fix: retirar el fallback que devolvia resultados sin filtrar

Cuando el umbral descartaba todo, get_context_from_query devolvia igualmente
los top-k y el LLM los recibia como si estuvieran filtrados. Medido: pasaba
en 3 de 5 consultas tipicas. Ahora se declara el vacio y se calibra el
umbral contra el set dorado en vez de fijarlo a ojo."
```

---

### Task 10: Citas visibles y selección de corpus en la UI

**Files:**
- Modify: `main.py` (pestaña Chatear)
- Modify: `src/services/llm_service.py` (prompt de sistema)
- Modify: `src/services/vectors.py` (retirar `get_context_from_query` y `load_retriever`)
- Test: `tests/unit/test_prompt_citas.py`

**Interfaces:**
- Consumes: `Recuperador`, `assemble_context`, `RetrievalResult` (Tasks 5, 8, 9).
- Produces: la pestaña Chatear usa `Recuperador` y muestra las fuentes recuperadas.

- [ ] **Step 1: Escribir el test que falla**

Crear `tests/unit/test_prompt_citas.py`:

```python
"""El prompt debe pedir citas y manejar el caso sin contexto."""
from src.services.llm_service import PROMPT_CITAS


def test_el_prompt_pide_citar_por_numero():
    texto = PROMPT_CITAS.lower()
    assert "[1]" in PROMPT_CITAS
    assert "cita" in texto or "citar" in texto


def test_el_prompt_prohibe_inventar_cuando_no_hay_contexto():
    texto = PROMPT_CITAS.lower()
    assert "no se encontro" in texto or "sin contexto" in texto
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_prompt_citas.py -v`
Expected: FAIL — `cannot import name 'PROMPT_CITAS'`.

- [ ] **Step 3: Añadir la instrucción de citas**

En `src/services/llm_service.py`, añadir tras los imports:

```python
PROMPT_CITAS = (
    "El contexto llega numerado como [1], [2], etc., con su fichero de origen. "
    "Cita el numero entre corchetes cuando uses un fragmento. "
    "Si el contexto dice que no se encontro nada, dilo claramente y no inventes: "
    "puedes ofrecer conocimiento general, pero marcando que no sale de los documentos."
)
```

Y concatenarlo al system prompt en la construcción de `self.prompt`:

```python
        self.prompt = ChatPromptTemplate.from_messages([
            ("system", (cfg.SYSTEM_PROMPT or "") + "\n\n" + PROMPT_CITAS),
            ("human", "Context: {context}\n\nChat History: {chat_history}\n\nQuestion: {question}"),
        ])
```

- [ ] **Step 4: Conectar la UI**

En `main.py`, sustituir el import `from src.services.vectors import ChromaManager` añadiendo también:

```python
from src.services.retrieval import Recuperador
import src.config as cfg
```

Sustituir `get_chroma_manager` por un recurso cacheado que abra un manager por corpus:

```python
@st.cache_resource
def get_recuperador():
    managers = {
        nombre: ChromaManager(collection_name=ajustes["coleccion"])
        for nombre, ajustes in cfg.CORPORA.items()
    }
    return Recuperador(managers), managers
```

En la pestaña Chatear, añadir el selector de corpus en la barra lateral:

```python
        corpus_activos = st.sidebar.multiselect(
            "Buscar en",
            options=list(cfg.CORPORA.keys()),
            default=list(cfg.CORPORA.keys()),
            key="corpus_activos",
        )
```

Y sustituir la llamada a `chroma.get_context_from_query(...)` por:

```python
                    with st.spinner("Buscando contexto..."):
                        recuperador, _ = get_recuperador()
                        hits = []
                        for corpus in corpus_activos:
                            resultado = recuperador.recuperar(query_text, corpus, cfg.RAG_N_RESULTS)
                            hits.extend(resultado.hits)
                        hits.sort(key=lambda h: h.score, reverse=True)
                        hits = hits[: cfg.RAG_N_RESULTS]

                        if hits:
                            resultado_final = RetrievalResult(hits=hits, empty_reason=None)
                        else:
                            resultado_final = RetrievalResult(
                                hits=[], empty_reason="nada relevante en los corpus seleccionados"
                            )
                        context = assemble_context(resultado_final)
```

Importar `RetrievalResult` y `assemble_context` desde `src.services.retrieval`.

Justo después de escribir la respuesta, mostrar las fuentes:

```python
                    if resultado_final.hits:
                        with st.expander(f"📄 {len(resultado_final.hits)} fragmentos recuperados"):
                            for i, hit in enumerate(resultado_final.hits, start=1):
                                ubicacion = f" ({hit.locator})" if hit.locator else ""
                                st.markdown(f"**[{i}] {hit.source}**{ubicacion} — score {hit.score:.4f}")
                                st.text(hit.text[:800])
                    else:
                        st.info("No se encontro contexto relevante en tus documentos.")
```

- [ ] **Step 5: Retirar el código muerto del almacén**

En `src/services/vectors.py`, borrar los métodos `get_context_from_query` y `load_retriever`. `load_retriever` usa `similarity_score_threshold`, que está roto con embeddings sin normalizar, y ya no lo llama nadie. `get_context_from_query` queda sustituido por `Recuperador`.

Verificar que no quedan usos:

```bash
grep -rn "get_context_from_query\|load_retriever" main.py src/ tests/ | grep -v ".pyc"
```

Expected: sin resultados en código vivo. **Nota:** `src/services/agent_service.py` sí lo usa (`_build_rag_tool`) — actualizarlo para que use `Recuperador.recuperar()` y `assemble_context()`, o el agente dejará de funcionar.

- [ ] **Step 6: Ejecutar toda la batería y arrancar la app**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: todo verde.

Run: `.venv/bin/streamlit run main.py`
Verificar a mano: hacer una pregunta sobre un documento indexado y comprobar que aparece el desplegable con los fragmentos y sus fuentes, y que la respuesta cita `[1]`, `[2]`. Hacer una pregunta sobre algo que no está en los documentos y comprobar que dice que no lo encontró en vez de responder con fragmentos irrelevantes.

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "feat: citas visibles y seleccion de corpus en la UI

Muestra que fragmentos se recuperaron y de donde. Es lo que permite
distinguir 'recupero mal' de 'recupero bien y el modelo respondio mal',
que hoy eran indistinguibles desde fuera. Retira get_context_from_query y
load_retriever, este ultimo roto por usar similarity_score_threshold sobre
embeddings sin normalizar."
```

---

### Task 11: Readme y limpieza final

**Files:**
- Modify: `Readme.md`
- Delete: `.DS_Store`, `._.DS_Store`, `src/.DS_Store`, `src/._.DS_Store`, `src/services/._llm_service.py`
- Delete: `.files/` (directorio vacío)
- Test: `tests/unit/test_documentacion.py`

**Interfaces:**
- Consumes: el estado final de las Tasks 1-10.
- Produces: documentación que describe el sistema real.

**Lo cosmético va al final, nunca antes.** El Readme describe hoy dos interfaces y un árbol de estructura que dejan de ser ciertos tras la Task 4.

- [ ] **Step 1: Escribir el test que falla**

Crear `tests/unit/test_documentacion.py`:

```python
"""El Readme no puede documentar lo que ya no existe."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
README = (RAIZ / "Readme.md").read_text(encoding="utf-8")


def test_el_readme_no_ofrece_una_interfaz_retirada():
    assert "nicegui_app.py" not in README
    assert "NiceGUI" not in README


def test_el_readme_no_referencia_modulos_borrados():
    for muerto in ["local_rag.py", "theme.py", "get_context_from_query"]:
        assert muerto not in README, f"el Readme menciona {muerto}, que ya no existe"


def test_el_readme_documenta_los_dos_corpus():
    assert "notas" in README and "codigo" in README


def test_el_readme_explica_como_medir():
    assert "tests.eval.medir" in README
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_documentacion.py -v`
Expected: FAIL — el Readme aún documenta NiceGUI y `local_rag.py`.

- [ ] **Step 3: Actualizar el Readme**

Cambios concretos:

1. Borrar la frase "Tiene **dos interfaces** disponibles" y la tabla de interfaces. Merlyn tiene una: Streamlit.
2. Borrar del árbol de estructura `nicegui_app.py`, `src/ui/theme.py` y `src/utils/local_rag.py`.
3. Añadir al árbol: `src/services/ingest.py`, `src/services/retrieval.py`, `src/services/fusion.py`, `src/services/lexical.py`, `src/services/troceado.py`, `src/ui/chat.py` y `tests/`.
4. Dejar en "Comandos de ejecución" únicamente `streamlit run main.py`.
5. Sustituir la sección "Pruebas" entera por:

~~~markdown
## Pruebas

Batería completa (las unitarias no necesitan Ollama):

    .venv/bin/python -m pytest tests/ -v

Evaluación de calidad de recuperación (requiere Ollama en marcha):

    .venv/bin/python -m tests.eval.medir

Imprime `recall@5` sobre un corpus fijo de 15 preguntas. Los resultados
históricos están en `docs/superpowers/evals/`: cualquier cambio en la
recuperación debe compararse contra ellos.
~~~

6. Añadir una sección nueva sobre los dos corpus:

~~~markdown
## Corpus

Los documentos se enrutan a dos colecciones según su extensión:

- **`codigo`** — `.py`, `.js`, `.ts`, `.java`, `.go`, `.rs`, `.rb`, `.php`,
  `.cpp`, `.c`, `.cs`. Troceado respetando la sintaxis del lenguaje.
- **`notas`** — todo lo demás (PDF, DOCX, MD, TXT, CSV, JSON).

La búsqueda combina embeddings densos y BM25 léxico, fusionados por posición
y no por score. En la barra lateral eliges sobre qué corpus preguntas.
~~~

- [ ] **Step 4: Borrar la basura de macOS y los directorios vacíos**

```bash
find . \( -name '.DS_Store' -o -name '._*' \) -not -path './.venv/*' -print -delete
rmdir .files 2>/dev/null || true
```

Ya están cubiertos por `.gitignore`, así que no aparecen en `git status`; se borran del disco por higiene.

- [ ] **Step 5: Ejecutar toda la batería**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: todo verde, incluidos los 4 tests de documentación.

- [ ] **Step 6: Commit**

```bash
git add Readme.md tests/unit/test_documentacion.py
git commit -m "docs: el Readme describe el sistema real

Documentaba dos interfaces y modulos que ya no existen. Los tests de
documentacion evitan que vuelva a divergir."
```

---

## Cierre

Al terminar la Task 11, comparar la tabla de evaluaciones en `docs/superpowers/evals/`:

| Hito | recall@5 |
|---|---|
| Baseline (Task 3) | |
| Corpus separados (Task 6) | |
| Híbrida (Task 8) | |
| Umbral calibrado (Task 9) | |

Si algún hito empeoró el número respecto al anterior, ese cambio no se justificó: revisarlo antes de dar el trabajo por bueno.

Pendiente para el segundo plan (fase 5 del spec): fiabilidad del agente — filtro por capacidad `tools`, sonda en tiempo de ejecución, acotado de timeouts por herramienta y retirada de la configuración muerta (`tavily`, `AGENT_CODE_REQUIRE_CONFIRM`, `Context Size`).
