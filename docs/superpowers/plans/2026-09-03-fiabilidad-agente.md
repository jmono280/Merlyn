# Plan de implementación — Fiabilidad del agente

> **Para agentes ejecutores:** SUB-SKILL REQUERIDA: usa `superpowers:subagent-driven-development` (recomendado) o `superpowers:executing-plans` para implementar este plan tarea a tarea. Los pasos usan casillas (`- [ ]`) para seguimiento.

**Goal:** Que el agente de Merlyn sea de fiar: que no ofrezca modelos incapaces de usar herramientas, que avise antes de gastar una conversación con uno que falla, que ninguna herramienta pueda colgarlo indefinidamente, y que su panel de configuración deje de ofrecer opciones que no hacen nada.

**Architecture:** Dos comprobaciones en cascada, barata primero y cara después. Un filtro de metadatos (`src/models/capacidades.py`) descarta al pintar la lista los modelos que ni siquiera declaran `tools`. Una sonda en tiempo de ejecución (`src/services/sonda.py`) hace una llamada mínima con una herramienta trivial al cargar el agente y comprueba que llega un `tool_call` estructurado. Con las dos en su sitio, el parche cosmético que hoy disfraza el JSON crudo deja de hacer falta y se retira.

**Tech Stack:** Python, Streamlit, LangChain 1.x, LangGraph, Ollama (cliente `ollama` 0.6.2), pytest.

**Spec:** `docs/superpowers/specs/2026-09-03-merlyn-rag-agente-design.md`, sección 7.

## Global Constraints

- **Ningún fichero bajo `src/services/` puede importar `streamlit`.** Hay un test que lo comprueba.
- Identificadores y docstrings en español, como el resto del proyecto.
- **Nunca commitear `src/.env`** — está en `.gitignore` y contiene claves reales. No leerlo ni imprimirlo.
- **No tocar nada bajo `<repo>/chroma_db/`** — es el almacén vectorial real del usuario. El de evaluación es `chroma_db_eval/`.
- `tests/fixtures/` y `tests/golden/retrieval.yaml` están congelados.
- Todo test que recorra un directorio debe filtrar los nombres que empiezan por `.` — los ficheros AppleDouble de macOS han roto los tests de este proyecto dos veces.
- La calidad de recuperación medida es **MRR@5 = 0.9222**. Ninguna tarea de este plan toca la recuperación: si el número se mueve, algo se rompió.
- La suite parte de **72 tests en verde**.

## Contexto medido antes de escribir el plan

Verificado contra el entorno real, no asumido:

| Dato | Valor |
|---|---|
| `ollama.show(m).capabilities` de `llama3.2` | `['completion', 'tools']` |
| `ollama.show(m).capabilities` de `qwen2.5-coder:7b` | `['completion', 'tools', 'insert']` |
| `llama3.2` emite `tool_calls` reales | **Sí**, en 7.7 s |
| `qwen2.5-coder:7b` emite `tool_calls` reales | **No**, en 26.3 s |
| Lo que devuelve qwen en su lugar | `'{"name": "sonda", "arguments": {"valor": "ok"}}'` como texto |
| `WebBaseLoader` acepta `requests_kwargs={"timeout": N}` | Sí |

**Este par de filas es la razón de ser del plan entero.** Los dos modelos declaran `tools`; solo uno las usa. El filtro por capacidad es necesario pero no suficiente, y por eso hacen falta las dos comprobaciones y no una.

---

### Task 1: Filtro por capacidad declarada

**Files:**
- Create: `src/models/capacidades.py`
- Modify: `src/models/model.py` (firma de `get_available_models`)
- Test: `tests/unit/test_capacidades.py`

**Interfaces:**
- Consumes: el paquete `ollama` (ya instalado).
- Produces:
  - `src.models.capacidades.declara_tools(modelo: str) -> bool`
  - `src.models.capacidades.filtrar_por_tools(modelos: list) -> list`
  - `ModelManager.get_available_models(provider=None, solo_con_tools=False) -> list`

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/unit/test_capacidades.py`:

```python
"""Filtro por capacidad declarada. No habla con Ollama: se falsea ollama.show."""
import pytest

from src.models import capacidades


class _RespuestaFalsa:
    def __init__(self, capabilities):
        self.capabilities = capabilities


def _falsear_show(monkeypatch, mapa):
    """mapa: {nombre_modelo: [capacidades]} ; un nombre ausente lanza excepcion."""
    def show(modelo):
        if modelo not in mapa:
            raise RuntimeError(f"modelo desconocido: {modelo}")
        return _RespuestaFalsa(mapa[modelo])
    monkeypatch.setattr(capacidades.ollama, "show", show)


def test_declara_tools_true_si_la_capacidad_esta(monkeypatch):
    _falsear_show(monkeypatch, {"bueno": ["completion", "tools"]})
    assert capacidades.declara_tools("bueno") is True


def test_declara_tools_false_si_no_esta(monkeypatch):
    _falsear_show(monkeypatch, {"solo_texto": ["completion"]})
    assert capacidades.declara_tools("solo_texto") is False


def test_declara_tools_false_si_ollama_falla(monkeypatch):
    """Un modelo que no se puede consultar no se ofrece: fallar cerrado."""
    _falsear_show(monkeypatch, {})
    assert capacidades.declara_tools("inexistente") is False


def test_declara_tools_tolera_capabilities_ausente(monkeypatch):
    class SinCapacidades:
        pass
    monkeypatch.setattr(capacidades.ollama, "show", lambda m: SinCapacidades())
    assert capacidades.declara_tools("viejo") is False


def test_filtrar_conserva_el_orden_y_solo_los_capaces(monkeypatch):
    _falsear_show(monkeypatch, {
        "a": ["completion", "tools"],
        "b": ["completion"],
        "c": ["completion", "tools", "insert"],
    })
    assert capacidades.filtrar_por_tools(["a", "b", "c"]) == ["a", "c"]


def test_filtrar_lista_vacia(monkeypatch):
    _falsear_show(monkeypatch, {})
    assert capacidades.filtrar_por_tools([]) == []
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_capacidades.py -v`
Expected: FAIL — `No module named 'src.models.capacidades'`.

- [ ] **Step 3: Implementar `src/models/capacidades.py`**

```python
"""Capacidades que un modelo de Ollama declara.

Solo consulta metadatos: no carga el modelo ni genera texto, asi que es barato
y se puede llamar al pintar un desplegable.

IMPORTANTE: declarar la capacidad NO garantiza que funcione. Verificado en este
proyecto contra el entorno real: `qwen2.5-coder:7b` declara
`['completion', 'tools', 'insert']` y aun asi devuelve el tool_call como texto
JSON plano en vez de emitirlo estructurado, mientras que `llama3.2` declara
`['completion', 'tools']` y si lo emite. Este filtro descarta lo imposible; lo
que de verdad funciona lo comprueba la sonda de `src/services/sonda.py`.
"""
import ollama


def declara_tools(modelo: str) -> bool:
    """True si el modelo declara la capacidad 'tools'.

    Falla cerrado: si Ollama no responde o el modelo no existe, se considera
    que no la declara. Es preferible ocultar un modelo valido a ofrecer uno
    que no puede usar herramientas.
    """
    try:
        info = ollama.show(modelo)
    except Exception:
        return False
    return "tools" in (getattr(info, "capabilities", None) or [])


def filtrar_por_tools(modelos: list) -> list:
    """Conserva, en el mismo orden, solo los modelos que declaran 'tools'."""
    return [m for m in modelos if declara_tools(m)]
```

- [ ] **Step 4: Ejecutar y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_capacidades.py -v`
Expected: 6 passed.

- [ ] **Step 5: Añadir el parámetro a `ModelManager`**

En `src/models/model.py`, cambiar la firma y el cuerpo de `get_available_models`:

```python
    def get_available_models(self, provider=None, solo_con_tools=False) -> list:
        """Modelos disponibles para el proveedor dado.

        solo_con_tools: si True, filtra los que no declaran la capacidad
        'tools' de Ollama. Solo aplica al proveedor ollama; para los demas
        no hay forma de consultarlo y se devuelve la lista intacta.
        """
        current_provider = provider or self.provider

        if current_provider == "ollama":
            modelos = self._get_ollama_models()
            if solo_con_tools:
                from src.models.capacidades import filtrar_por_tools
                modelos = filtrar_por_tools(modelos)
                self.models = modelos
            return modelos
        elif current_provider == "huggingface":
            return self._get_hf_models()
        elif current_provider == "openrouter":
            return self._get_openrouter_models()
        else:
            return []
```

Añadir a `tests/unit/test_capacidades.py`:

```python
def test_model_manager_filtra_solo_si_se_le_pide(monkeypatch):
    from src.models.model import ModelManager
    _falsear_show(monkeypatch, {"a": ["completion", "tools"], "b": ["completion"]})
    mm = ModelManager()
    monkeypatch.setattr(mm, "_get_ollama_models", lambda: ["a", "b"])
    assert mm.get_available_models("ollama") == ["a", "b"]
    assert mm.get_available_models("ollama", solo_con_tools=True) == ["a"]


def test_model_manager_no_filtra_proveedores_sin_metadatos(monkeypatch):
    from src.models.model import ModelManager
    mm = ModelManager()
    monkeypatch.setattr(mm, "_get_openrouter_models", lambda: ["x/y", "z/w"])
    assert mm.get_available_models("openrouter", solo_con_tools=True) == ["x/y", "z/w"]
```

- [ ] **Step 6: Ejecutar la suite completa**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: 72 previos + 8 nuevos = 80 passed.

- [ ] **Step 7: Commit**

```bash
git add src/models/capacidades.py src/models/model.py tests/unit/test_capacidades.py
git commit -m "feat: filtrar modelos que no declaran capacidad de herramientas

Ollama expone en show() las capacidades del modelo. Los que no declaran
'tools' no pueden ser agentes y no deben ofrecerse. Falla cerrado: si no
se puede consultar, no se ofrece."
```

---

### Task 2: Sonda de tool-calling en tiempo de ejecución

**Files:**
- Create: `src/services/sonda.py`
- Test: `tests/unit/test_sonda.py`

**Interfaces:**
- Consumes: `build_chat_model` de `src/services/llm_service.py`.
- Produces:
  - `ResultadoSonda(soporta: bool, detalle: str, segundos: float)` — dataclass congelada.
  - `probar_tool_calling(provider: str, model_name: str, modelo=None) -> ResultadoSonda`

El parámetro `modelo` existe para poder inyectar un doble en los tests: si se pasa, no se construye nada y no se habla con Ollama.

**Por qué esta tarea existe:** el filtro de la Task 1 no basta. Medido en este entorno, `qwen2.5-coder:7b` declara `tools` y aun así devuelve `'{"name": "sonda", "arguments": {"valor": "ok"}}'` como texto plano en lugar de un `tool_call`. Un usuario que lo eligiera descubriría el fallo a mitad de una conversación, sin entender por qué el agente «no usa» sus herramientas.

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/unit/test_sonda.py`:

```python
"""Sonda de tool-calling. No habla con Ollama: se inyecta un modelo doble."""
from src.services.sonda import ResultadoSonda, probar_tool_calling


class _RespuestaConToolCall:
    tool_calls = [{"name": "_sonda_eco", "args": {"valor": "ok"}, "id": "1"}]
    content = ""


class _RespuestaSinToolCall:
    tool_calls = []
    content = '{"name": "_sonda_eco", "arguments": {"valor": "ok"}}'


class _ModeloDoble:
    """Imita lo justo de un BaseChatModel: bind_tools() e invoke()."""
    def __init__(self, respuesta=None, excepcion=None):
        self._respuesta = respuesta
        self._excepcion = excepcion
        self.herramientas_recibidas = None

    def bind_tools(self, herramientas):
        self.herramientas_recibidas = herramientas
        return self

    def invoke(self, _mensaje):
        if self._excepcion:
            raise self._excepcion
        return self._respuesta


def test_soporta_cuando_llega_un_tool_call_estructurado():
    r = probar_tool_calling("ollama", "da-igual", modelo=_ModeloDoble(_RespuestaConToolCall()))
    assert r.soporta is True
    assert "_sonda_eco" in r.detalle


def test_no_soporta_cuando_devuelve_el_json_como_texto():
    """El fallo real de qwen2.5-coder: JSON plano en vez de tool_call."""
    r = probar_tool_calling("ollama", "da-igual", modelo=_ModeloDoble(_RespuestaSinToolCall()))
    assert r.soporta is False
    assert "_sonda_eco" in r.detalle  # el detalle muestra lo que devolvio


def test_no_soporta_si_la_llamada_revienta():
    doble = _ModeloDoble(excepcion=RuntimeError("conexion rechazada"))
    r = probar_tool_calling("ollama", "da-igual", modelo=doble)
    assert r.soporta is False
    assert "conexion rechazada" in r.detalle


def test_la_sonda_vincula_exactamente_una_herramienta():
    doble = _ModeloDoble(_RespuestaConToolCall())
    probar_tool_calling("ollama", "da-igual", modelo=doble)
    assert len(doble.herramientas_recibidas) == 1


def test_mide_el_tiempo_empleado():
    r = probar_tool_calling("ollama", "da-igual", modelo=_ModeloDoble(_RespuestaConToolCall()))
    assert r.segundos >= 0.0


def test_el_resultado_es_inmutable():
    import dataclasses
    import pytest
    r = ResultadoSonda(True, "x", 1.0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        r.soporta = False
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_sonda.py -v`
Expected: FAIL — `No module named 'src.services.sonda'`.

- [ ] **Step 3: Implementar `src/services/sonda.py`**

```python
"""Sonda de tool-calling: comprueba que un modelo emite tool_calls de verdad.

El filtro por capacidad declarada (src/models/capacidades.py) descarta lo
imposible, pero no basta. Medido contra el entorno real de este proyecto:
`qwen2.5-coder:7b` declara la capacidad 'tools' y aun asi devuelve
`'{"name": "...", "arguments": {...}}'` como texto plano en lugar de emitir un
tool_call estructurado, mientras que `llama3.2` si lo emite. Esta sonda hace
una llamada minima antes de que el usuario gaste una conversacion
descubriendolo.
"""
import time
from dataclasses import dataclass

from langchain_core.tools import tool

from src.services.llm_service import build_chat_model


@dataclass(frozen=True)
class ResultadoSonda:
    soporta: bool
    detalle: str
    segundos: float


@tool
def _sonda_eco(valor: str) -> str:
    """Devuelve el valor recibido. Herramienta minima, solo para la sonda."""
    return valor


def probar_tool_calling(provider: str, model_name: str, modelo=None) -> ResultadoSonda:
    """Pide al modelo que llame a una herramienta trivial y comprueba si lo hace.

    modelo: doble inyectable para los tests. Si se omite, se construye el real.
    """
    inicio = time.time()
    try:
        if modelo is None:
            modelo = build_chat_model(provider, model_name, temperature=0.0)
        respuesta = modelo.bind_tools([_sonda_eco]).invoke(
            "Llama a la herramienta _sonda_eco con valor='ok'."
        )
    except Exception as e:
        return ResultadoSonda(
            soporta=False,
            detalle=f"La sonda no pudo ejecutarse: {type(e).__name__}: {e}",
            segundos=time.time() - inicio,
        )

    segundos = time.time() - inicio
    llamadas = getattr(respuesta, "tool_calls", None)
    if llamadas:
        return ResultadoSonda(
            soporta=True,
            detalle=f"Emitio un tool_call a '{llamadas[0]['name']}'.",
            segundos=segundos,
        )

    contenido = str(getattr(respuesta, "content", ""))[:200]
    return ResultadoSonda(
        soporta=False,
        detalle=(
            "No emitio un tool_call estructurado. Devolvio texto: "
            f"{contenido!r}"
        ),
        segundos=segundos,
    )
```

- [ ] **Step 4: Ejecutar y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_sonda.py -v`
Expected: 6 passed.

- [ ] **Step 5: Comprobar la sonda contra los modelos reales**

Este paso es una verificación manual, no un test automático: necesita Ollama y tarda ~35 s.

```bash
.venv/bin/python -c "
from src.services.sonda import probar_tool_calling
for m in ['llama3.2', 'qwen2.5-coder:7b']:
    r = probar_tool_calling('ollama', m)
    print(f'{m:<20} soporta={r.soporta}  {r.segundos:.1f}s  {r.detalle[:70]}')
"
```

Expected: `llama3.2` con `soporta=True`, `qwen2.5-coder:7b` con `soporta=False` y el JSON como texto en el detalle. Si `qwen` saliera `True`, el entorno cambió: anotarlo en el informe, no ajustar la sonda.

- [ ] **Step 6: Commit**

```bash
git add src/services/sonda.py tests/unit/test_sonda.py
git commit -m "feat: sonda de tool-calling antes de cargar el agente

Declarar la capacidad no garantiza usarla: qwen2.5-coder la declara y
devuelve el tool_call como texto plano. Una llamada minima con una
herramienta trivial lo detecta antes de gastar una conversacion."
```

---

### Task 3: Conectar filtro y sonda a la pestaña Agente

**Files:**
- Modify: `main.py` (pestaña Agente: lista de modelos y carga del agente)
- Modify: `src/ui/view.py` (`show_model_selection` acepta el filtro)
- Test: `tests/unit/test_capas.py` (añadir)

**Interfaces:**
- Consumes: `ModelManager.get_available_models(provider, solo_con_tools=True)` (Task 1), `probar_tool_calling` (Task 2).
- Produces: la pestaña Agente ofrece solo modelos capaces y avisa si la sonda falla.

- [ ] **Step 1: Escribir el test que falla**

Añadir a `tests/unit/test_capas.py`:

```python
def test_la_pestana_agente_filtra_por_capacidad_y_sondea():
    """El filtro barato y la sonda cara tienen que estar los dos conectados.

    Uno solo no basta: el filtro deja pasar modelos que declaran 'tools' sin
    usarlas, y la sonda sola gastaria una llamada por cada modelo listado.
    """
    fuente = (RAIZ / "main.py").read_text(encoding="utf-8")
    assert "solo_con_tools=True" in fuente
    assert "probar_tool_calling" in fuente
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_capas.py -v`
Expected: FAIL en el test nuevo.

- [ ] **Step 3: Permitir el filtro desde la vista**

En `src/ui/view.py`, cambiar la firma de `show_model_selection` y el sitio donde pide modelos:

```python
    def show_model_selection(self, is_model_loaded: bool = False, loaded_model_name: str = None,
                             solo_con_tools: bool = False) -> dict:
```

y donde hoy hace `available_models = self._model_manager.get_available_models(self._current_provider)`:

```python
        available_models = self._model_manager.get_available_models(
            self._current_provider, solo_con_tools=solo_con_tools
        )
        if solo_con_tools and self._current_provider == "ollama" and not available_models:
            st.warning(
                "Ningun modelo de Ollama declara la capacidad 'tools'. "
                "Descarga uno que la soporte, por ejemplo: ollama pull llama3.2"
            )
```

- [ ] **Step 4: Pasar el filtro desde la pestaña Agente**

En `main.py`, en la llamada de la pestaña Agente a `agent_view.show_model_selection(...)`, añadir `solo_con_tools=True`. La llamada de la pestaña Chatear se queda como está: un modelo de chat sin herramientas es perfectamente válido.

- [ ] **Step 5: Sondear al cargar el agente**

En `main.py`, dentro del bloque `if agent_actions["load"]:`, antes de construir `AgentService`:

```python
                with st.spinner("Comprobando que el modelo usa herramientas..."):
                    from src.services.sonda import probar_tool_calling
                    sonda = probar_tool_calling(
                        agent_view._current_provider, agent_view._current_model_name
                    )
                if not sonda.soporta:
                    st.error(
                        f"**{agent_view._current_model_name} no emite llamadas a herramientas.**\n\n"
                        f"{sonda.detalle}\n\n"
                        "El agente no funcionaria con este modelo: declararia usar sus "
                        "herramientas sin llegar a hacerlo. Prueba con otro, por ejemplo "
                        "llama3.2."
                    )
                    st.stop()
                st.caption(f"✅ Sonda superada en {sonda.segundos:.1f}s — {sonda.detalle}")
```

- [ ] **Step 6: Ejecutar la suite y arrancar la app**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: todo verde.

Verificación manual: `.venv/bin/streamlit run main.py`, pestaña Agente. El desplegable no debe ofrecer modelos sin `tools`. Cargar `llama3.2` debe pasar la sonda; si tienes un modelo sin herramientas, comprobar que no aparece siquiera. Parar el servidor al terminar.

- [ ] **Step 7: Commit**

```bash
git add main.py src/ui/view.py tests/unit/test_capas.py
git commit -m "feat: la pestana Agente filtra por capacidad y sondea al cargar

Dos comprobaciones en cascada: el filtro de metadatos es barato y descarta
lo imposible al pintar la lista; la sonda cuesta una llamada y solo corre
al cargar, comprobando lo que de verdad funciona."
```

---

### Task 4: Acotar los timeouts de las herramientas

**Files:**
- Modify: `src/utils/web_extractor.py`
- Modify: `src/tools/web_tools.py`
- Test: `tests/unit/test_timeouts_herramientas.py`

**Interfaces:**
- Consumes: `cfg.AGENT_TOOL_TIMEOUT`.
- Produces: `extrac_from_website(url, strainer=None, timeout=None)` — pasa el timeout a la petición HTTP.

**El agujero:** `fetch_webpage` llama a `extrac_from_website`, que construye un `WebBaseLoader` **sin timeout**. Una web lenta cuelga el agente indefinidamente, y `AGENT_RUN_TIMEOUT` no lo salva porque solo se comprueba *entre* pasos del grafo (`main.py:409`), nunca dentro de uno.

**Las otras dos herramientas ya están acotadas**, verificado: `web_search` pasa `timeout=cfg.AGENT_TOOL_TIMEOUT` a `ddgs.text` (`web_tools.py:21`) y `run_python_sandboxed` lo pasa a `subprocess.run` (`system_tools.py:19`). `fetch_webpage` era la única sin acotar.

**Límite declarado, no lo prometas de otra forma:** Python no puede matar un hilo. Acotar cada herramienta cierra las causas reales; una llamada colgada a nivel C sigue sin ser interrumpible.

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/unit/test_timeouts_herramientas.py`:

```python
"""Toda herramienta que salga a la red debe llevar timeout. No hace red aqui."""
import src.config as cfg
from src.utils import web_extractor


def test_el_extractor_pasa_timeout_a_la_peticion(monkeypatch):
    capturado = {}

    class LoaderFalso:
        def __init__(self, **kwargs):
            capturado.update(kwargs)
        def load(self):
            return []

    monkeypatch.setattr(web_extractor, "WebBaseLoader", LoaderFalso)
    web_extractor.extrac_from_website("http://ejemplo.test")
    assert capturado["requests_kwargs"]["timeout"] == cfg.AGENT_TOOL_TIMEOUT


def test_el_timeout_explicito_gana(monkeypatch):
    capturado = {}

    class LoaderFalso:
        def __init__(self, **kwargs):
            capturado.update(kwargs)
        def load(self):
            return []

    monkeypatch.setattr(web_extractor, "WebBaseLoader", LoaderFalso)
    web_extractor.extrac_from_website("http://ejemplo.test", timeout=3)
    assert capturado["requests_kwargs"]["timeout"] == 3


def test_fetch_webpage_devuelve_un_error_legible_si_expira(monkeypatch):
    """Un timeout no debe propagarse: la herramienta devuelve texto al LLM."""
    from src.tools import web_tools

    def revienta(*a, **k):
        raise TimeoutError("se agoto el tiempo")

    monkeypatch.setattr(web_tools, "extrac_from_website", revienta)
    herramienta = web_tools.build_web_fetch_tool()
    salida = herramienta.invoke({"url": "http://lenta.test"})
    assert isinstance(salida, str)
    assert "http://lenta.test" in salida
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_timeouts_herramientas.py -v`
Expected: FAIL — `extrac_from_website` no acepta `timeout` y no pasa `requests_kwargs`.

- [ ] **Step 3: Añadir el timeout al extractor**

En `src/utils/web_extractor.py`, añadir `import src.config as cfg` arriba y sustituir `extrac_from_website` por:

```python
def extrac_from_website(url, strainer=None, timeout=None):
    """Extrae el contenido de una pagina web.

    timeout: segundos para la peticion HTTP. Por defecto AGENT_TOOL_TIMEOUT.
    Sin el, una web lenta colgaba al agente indefinidamente: AGENT_RUN_TIMEOUT
    solo se comprueba entre pasos del grafo, nunca dentro de uno.
    """
    segundos = timeout if timeout is not None else cfg.AGENT_TOOL_TIMEOUT
    loader = WebBaseLoader(
        web_paths=(url,),
        bs_kwargs={"parse_only": strainer} if strainer else {},
        requests_kwargs={"timeout": segundos},
    )
    return loader.load()
```

`HTMLContentExtractor.load_from_url` se queda como está: es el ejemplo de demostración del `__main__`, no lo usa el agente.

- [ ] **Step 4: Ejecutar y verificar que pasan**

Run: `.venv/bin/python -m pytest tests/unit/test_timeouts_herramientas.py -v`
Expected: 3 passed. `build_web_fetch_tool` ya envuelve la llamada en `try/except Exception` y devuelve un mensaje con la URL, así que el tercer test debería pasar sin tocar `web_tools.py`. Si no pasa, corregir ahí el manejo y decirlo en el informe.

- [ ] **Step 5: Ejecutar la suite completa**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: todo verde.

- [ ] **Step 6: Commit**

```bash
git add src/utils/web_extractor.py src/tools/web_tools.py tests/unit/test_timeouts_herramientas.py
git commit -m "fix: acotar el timeout de la lectura de paginas web

fetch_webpage construia un WebBaseLoader sin timeout: una web lenta colgaba
al agente indefinidamente, y AGENT_RUN_TIMEOUT no lo salvaba porque solo se
comprueba entre pasos del grafo, nunca dentro de uno."
```

---

### Task 5: Retirar el parche cosmético del JSON crudo

**Files:**
- Modify: `main.py:444` y su rama
- Test: `tests/unit/test_capas.py` (añadir)

**Interfaces:**
- Consumes: el filtro y la sonda de las Tasks 1-3.
- Produces: nada nuevo; retira código.

**Por qué ahora y no antes:** hoy `main.py` detecta que la respuesta empieza por `{` y contiene `"name"`, y la sustituye por un aviso. Eso trata el síntoma. Con el filtro y la sonda en su sitio, un modelo que falla de forma *sistemática* en emitir tool_calls (el caso real, qwen2.5-coder:7b) no llega siquiera a cargarse. **Corrección posterior (revisión final de la rama):** eso no cubre un fallo *ocasional* de un modelo por lo demás capaz -- el caso que motivó el parche original, atribuido a llama3.2 -- porque la sonda es una sola llamada, no una garantía sobre toda una conversación. Se acepta esa brecha: retirar el parche deja de tratar el síntoma, a cambio de que, si el fallo ocasional ocurre, el usuario vea el texto crudo como si fuera la respuesta.

- [ ] **Step 1: Escribir el test que falla**

Añadir a `tests/unit/test_capas.py`:

```python
def test_no_queda_el_parche_cosmetico_del_json_crudo():
    """El filtro y la sonda paran un fallo sistematico (el caso real:
    qwen2.5-coder:7b), no uno ocasional de un modelo por lo demas capaz
    (ver correccion mas arriba, anadida en la revision final de la rama).

    Detectar la cadena a posteriori trataba el sintoma y enmascararia
    cualquier fallo nuevo bajo un mensaje generico.
    """
    fuente = (RAIZ / "main.py").read_text(encoding="utf-8")
    assert "startswith" not in fuente, "queda deteccion de JSON crudo en main.py"
    assert "no genero un tool_call valido" not in fuente
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_capas.py -v`
Expected: FAIL — las cadenas siguen en `main.py`.

- [ ] **Step 3: Retirar la rama**

En `main.py`, dentro del bucle de pasos del agente, la rama `elif kind == "AIMessage":` contiene hoy un `if content.strip().startswith("{") and '"name"' in content:` con su mensaje sustitutivo y un `else:`. Sustituir todo ese bloque por la asignación directa:

```python
                            elif kind == "AIMessage":
                                final_answer = last.content or ""
```

- [ ] **Step 4: Ejecutar la suite**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: todo verde.

- [ ] **Step 5: Commit**

```bash
git add main.py tests/unit/test_capas.py
git commit -m "refactor: retirar el parche que disfrazaba el JSON crudo

Trataba el sintoma. Con el filtro por capacidad y la sonda, un modelo que
devuelve el tool_call como texto no llega a cargarse, y la rama solo
enmascararia fallos nuevos bajo un mensaje generico."
```

---

### Task 6: Retirar la configuración muerta

**Files:**
- Modify: `main.py:536` (opción `tavily`), `main.py:538` y `main.py:560` (`AGENT_CODE_REQUIRE_CONFIRM`)
- Modify: `src/ui/view.py:66-72` y `:89` (`Context Size`)
- Modify: `src/config.py` (`AGENT_CODE_REQUIRE_CONFIRM`, `TAVILY_API_KEY`, `DEFAULT_CONTEXT_SIZE`)
- Test: `tests/unit/test_config_viva.py`

**Interfaces:**
- Consumes: nada.
- Produces: nada; retira opciones que no hacen nada.

Tres controles que la interfaz ofrece y el código ignora:

| Control | Dónde | Qué pasa hoy |
|---|---|---|
| `WEB_SEARCH_PROVIDER` con opción `tavily` | `main.py:536` | Solo hay implementación de `ddgs`. Elegir tavily no hace nada |
| `AGENT_CODE_REQUIRE_CONFIRM` | `main.py:538`, `:560` | Se lee, se muestra y se guarda, pero **nunca se consulta**. La confirmación es siempre obligatoria |
| `Context Size` | `view.py:66-72`, `:89` | Se guarda en `View._context_size` y nunca llega al modelo |

La confirmación manual de código se queda **siempre activa**, que es el comportamiento real y el valor seguro.

- [ ] **Step 1: Escribir el test que falla**

Crear `tests/unit/test_config_viva.py`:

```python
"""Ningun control de la UI debe prometer algo que el codigo no hace."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
MAIN = (RAIZ / "main.py").read_text(encoding="utf-8")
VIEW = (RAIZ / "src" / "ui" / "view.py").read_text(encoding="utf-8")
CONFIG = (RAIZ / "src" / "config.py").read_text(encoding="utf-8")


def test_no_se_ofrece_tavily_sin_implementacion():
    """Solo hay implementacion de ddgs; ofrecer tavily es mentir al usuario."""
    assert "tavily" not in MAIN.lower()
    assert "tavily" not in CONFIG.lower()


def test_no_se_ofrece_un_interruptor_de_confirmacion_que_no_se_consulta():
    """La confirmacion manual es siempre obligatoria: no es configurable."""
    assert "AGENT_CODE_REQUIRE_CONFIRM" not in MAIN
    assert "AGENT_CODE_REQUIRE_CONFIRM" not in CONFIG


def test_no_se_ofrece_context_size_que_no_llega_al_modelo():
    assert "Context Size" not in VIEW
    assert "_context_size" not in VIEW
    assert "DEFAULT_CONTEXT_SIZE" not in CONFIG
```

- [ ] **Step 2: Ejecutar y verificar que falla**

Run: `.venv/bin/python -m pytest tests/unit/test_config_viva.py -v`
Expected: FAIL, los 3.

- [ ] **Step 3: Retirar `tavily`**

En `main.py:536`, sustituir el `selectbox` por un texto fijo, ya que solo hay un proveedor:

```python
            st.caption("Proveedor de búsqueda web: `ddgs` (único implementado).")
```

Y borrar la línea `_save_cfg("WEB_SEARCH_PROVIDER", web_search_provider)` del bloque de guardado. En `src/config.py`, borrar la línea de `TAVILY_API_KEY` y quitar `| tavily` del comentario de `WEB_SEARCH_PROVIDER`.

- [ ] **Step 4: Retirar `AGENT_CODE_REQUIRE_CONFIRM`**

Borrar el `st.checkbox` de `main.py:538` y su `_save_cfg` de `main.py:560`. En `src/config.py`, borrar la línea que lo define. En su lugar, dejar constancia junto al aviso de `code_exec` en la barra lateral de que la confirmación es siempre obligatoria — ese aviso ya existe y dice «Cada ejecución exige tu confirmación manual antes de correr», así que basta con no contradecirlo.

- [ ] **Step 5: Retirar `Context Size`**

En `src/ui/view.py`, borrar el `st.number_input` de las líneas 66-72, la asignación `self._context_size = float(CONTEXT_SIZE)` de la línea 89, y la declaración `self._context_size: float = None` del `__init__`. En `src/config.py`, borrar `DEFAULT_CONTEXT_SIZE`.

Conectar el tamaño de contexto a `num_ctx` sería **funcionalidad nueva, no un arreglo**, y queda fuera de este plan (así lo fija el spec, §7.4).

- [ ] **Step 6: Ejecutar la suite y arrancar la app**

Run: `.venv/bin/python -m pytest tests/ -v`
Expected: todo verde.

Verificación manual: `.venv/bin/streamlit run main.py`. Comprobar que las tres pestañas siguen pintándose sin error y que los controles retirados ya no aparecen. Parar el servidor.

- [ ] **Step 7: Commit**

```bash
git add main.py src/ui/view.py src/config.py tests/unit/test_config_viva.py
git commit -m "refactor: retirar tres controles que no hacian nada

tavily no tiene implementacion, AGENT_CODE_REQUIRE_CONFIRM nunca se
consultaba y Context Size no llegaba al modelo. Un control que no controla
nada es peor que su ausencia: promete algo que no ocurre."
```

---

### Task 7: Convertir el smoke test del agente a pytest

**Files:**
- Create: `tests/integracion/__init__.py`
- Create: `tests/integracion/test_agente_rag.py`
- Delete: `src/test/test_agent_service.py`
- Delete: `src/test/` (queda vacío)
- Modify: `pytest.ini` (el marcador `ollama` ya existe; comprobar)

**Interfaces:**
- Consumes, todo preexistente en el repositorio (no lo define este plan):
  - `AgentService(provider, model_name, temperature, managers: dict, enabled_tools: list)` — `src/services/agent_service.py`
  - `CHROMA_EVAL_PATH` — `tests/eval/arnes.py:20`, la ruta del almacén de evaluación, separada del de producción
  - `ChromaManager.add_documents(docs, ..., ya_troceado=False)` — `src/services/vectors.py:42`; se pasa `True` porque `trocear()` ya devuelve fragmentos
  - `trocear(docs, ruta)` — `src/services/troceado.py`
- Produces: un test de integración marcado, excluible del recorrido normal.

`src/test/test_agent_service.py` es un script con `print()` y sin un solo `assert`: no falla aunque el comportamiento se rompa. Se conservó a propósito durante el plan anterior porque pertenece a este.

- [ ] **Step 1: Escribir el test**

Crear `tests/integracion/__init__.py` vacío y `tests/integracion/test_agente_rag.py`:

```python
"""Prueba de integracion del agente con la herramienta RAG.

Requiere Ollama en marcha y escribe en el almacen de EVALUACION, nunca en el
de produccion del usuario. Se excluye del recorrido normal:

    .venv/bin/python -m pytest tests/ -m "not ollama"
"""
import uuid

import pytest
from langchain_core.documents import Document

from src.services.agent_service import AgentService
from src.services.troceado import trocear
from src.services.vectors import ChromaManager
from tests.eval.arnes import CHROMA_EVAL_PATH

MODELO = "llama3.2"  # confirmado: emite tool_calls reales


@pytest.mark.ollama
def test_el_agente_usa_la_herramienta_rag_y_cita_el_contenido():
    marca = uuid.uuid4().hex[:8]
    fuente = f"prueba_agente_{marca}.md"
    contenido = (
        f"Documento de prueba {marca}. El color favorito del equipo es "
        f"MerlynColor-{marca} y no aparece en ningun otro documento."
    )

    manager = ChromaManager(path=CHROMA_EVAL_PATH, collection_name=f"agente_{marca}")
    try:
        manager.add_documents(
            trocear([Document(page_content=contenido, metadata={"source": fuente})], fuente),
            ya_troceado=True,
        )

        agente = AgentService(
            provider="ollama",
            model_name=MODELO,
            temperature=0.0,
            managers={"notas": manager},
            enabled_tools=["rag"],
        )
        assert [h.name for h in agente.tools] == ["search_documents"]

        respuesta = agente.invoke(
            f"Busca en mis documentos el color favorito del equipo con la marca {marca} "
            "y dime cual es.",
            [],
        )
        assert marca in respuesta, (
            f"El agente no referencio el contenido recuperado. Respondio: {respuesta[:300]}"
        )
    finally:
        manager.delete()
```

- [ ] **Step 2: Comprobar que el marcador existe**

Run: `grep -n "ollama" pytest.ini`
Expected: la línea `ollama: requiere un servidor Ollama en marcha con los modelos del .env` ya está. Si no, añadirla bajo `markers`.

- [ ] **Step 3: Ejecutarlo**

Run: `.venv/bin/python -m pytest tests/integracion/test_agente_rag.py -v -s`
Expected: PASS. Tarda decenas de segundos: el agente hace varias llamadas al modelo.

Si falla porque el agente no llama a la herramienta, **no relajar el assert**: comprobar primero con la sonda de la Task 2 que el modelo sigue emitiendo tool_calls, y reportarlo.

- [ ] **Step 4: Borrar el script viejo**

```bash
git rm src/test/test_agent_service.py
rmdir src/test 2>/dev/null || true
```

- [ ] **Step 5: Comprobar que el recorrido rápido sigue limpio**

Run: `.venv/bin/python -m pytest tests/ -m "not ollama" -q`
Expected: todos los tests unitarios en verde, sin tocar Ollama, en pocos segundos.

Run: `.venv/bin/python -m pytest tests/ -q`
Expected: todo verde, incluido el de integración.

- [ ] **Step 6: Commit**

```bash
git add tests/integracion pytest.ini
git commit -m "test: convertir el smoke test del agente a pytest

Era un script con prints y sin un solo assert: no fallaba aunque el
comportamiento se rompiera. Ahora afirma que el agente referencia el
contenido recuperado, escribe en el almacen de evaluacion y no en el del
usuario, y se excluye del recorrido rapido con -m 'not ollama'."
```

---

## Cierre

Al terminar, comprobar de una pasada:

```bash
.venv/bin/python -m pytest tests/ -m "not ollama" -q   # rapido, sin servicios
.venv/bin/python -m pytest tests/ -q                    # completo
.venv/bin/python -m tests.eval.medir                    # MRR@5 debe seguir en 0.9222
```

Ninguna tarea de este plan toca la recuperación: si el MRR se movió, algo se rompió y hay que averiguar qué antes de dar el trabajo por bueno.

**Lo que este plan no promete:** que el agente sea infalible. Acota las causas reales de cuelgue y descarta los modelos incapaces, pero Python no puede matar un hilo, así que una llamada colgada a nivel C sigue sin ser interrumpible. Y un modelo que supera la sonda puede aun así usar mal sus herramientas: la sonda comprueba que sabe emitir un `tool_call`, no que decida bien cuándo hacerlo.
