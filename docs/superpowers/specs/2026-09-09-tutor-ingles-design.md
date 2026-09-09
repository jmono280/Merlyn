# Merlyn — Tutor de inglés integrado

**Fecha:** 2026-09-09
**Estado:** pendiente de revisión del usuario

## 1. Objetivo

Añadir a Merlyn una quinta pestaña, **Inglés**, que sea un tutor con el que
practicar y que **mejore con el uso**: que recuerde qué fallas, adapte de qué te
habla en función de eso, y te enseñe la evolución.

La distinción que gobierna todo el documento:

- El **historial** dice *qué se dijo*. Ya existe, es `chat_history.db`.
- El **perfil** dice *qué sabes, qué fallas y desde cuándo*. No existe, y es lo
  que hay que construir.

Son dos cosas con vidas distintas: borrar una conversación no puede costarte
tres meses de progreso.

Un tutor que devuelve elogios en prosa no es esto. Si el feedback no está
estructurado, no se puede contar; si no se puede contar, no hay evolución que
mostrar. Todo lo demás en este documento sirve a ese punto.

## 2. Decisiones cerradas

Decididas por el usuario el 2026-09-09:

1. **Alcance A**: tutor conversacional con memoria de errores. El modelo de
   datos se diseña para soportar repaso espaciado, pero el repaso NO se
   construye ahora.
2. **Cuatro modos de práctica**: escenario de rol, sobre tus propios documentos,
   corregir textos que pegues, y ejercicios dirigidos.
3. **Corrección con modelo grande vía OpenRouter.** Un modelo de 3B corrige mal
   inglés y te enseña reglas falsas; es el fallo más caro que puede tener esta
   función.

4. **El prompt del tutor se edita desde la interfaz**, igual que
   `SYSTEM_PROMPT` de Merlyn: el usuario quiere afinar al tutor con el uso, no
   recibir una caja negra. **El del corrector NO se edita en la v1**: solo se
   muestra. Los dos tienen perfiles de riesgo opuestos, ver Sec. 9.4.
5. **Ningún commit se hace sin aprobación explícita del usuario.** Al final de
   cada etapa se le enseña el mensaje y se espera. Esto vale para todo el plan.

Decisiones de diseño que se derivan de investigar `5uru/Discute` (ver Sec. 13):

6. **Dos llamadas por turno**, no una: un corrector a temperatura 0 con formato
   rígido, y un tutor a temperatura alta que conversa y **no corrige**.
7. **Escenario de rol en lugar de conversación libre.** Un escenario con papeles
   asignados da un objetivo comunicativo; la charla abierta, no.
8. **El texto es la frontera.** `services/ingles/` habla solo de texto plano.
   Whisper y Kokoro serán una cáscara alrededor, no una modificación del núcleo.

## 3. Fuera de alcance

- **Repaso espaciado (SRS).** Las tablas lo soportan; el código no se escribe.
- **Voz (Whisper/Kokoro).** Se diseña la costura, se construye después. Arrastra
  `torch` (~2 GB) a una máquina que ya tira de swap: va en fase aparte y con
  dependencias opcionales.
- **Otros idiomas.** El corrector se escribe para inglés y punto.
- **Gamificación** con puntos, medallas o ligas.
- **Multiusuario.** Sigue siendo una herramienta personal, como el resto de Merlyn.

## 4. Estructura objetivo

```
src/services/ingles/
    __init__.py
    modelos.py       Error, Correccion, Perfil, Semilla, ResultadoTurnoIngles
    progreso.py      ProgresoDB — SQLite en ~/.merlyn/ingles/progreso.db
    correccion.py    corregir(texto, contexto, cliente) -> Correccion | None
    tutor.py         prompt_de_conversacion(perfil, semilla) -> str
    semillas.py      las cuatro funciones que abren un turno
    sesion.py        procesar_turno(...) -> ResultadoTurnoIngles
    sonda_json.py    ¿este modelo devuelve JSON parseable?

src/ui/ingles.py     la pestaña: modo, chat, panel de progreso
tests/unit/test_ingles_*.py
```

`src/services/ingles/` **no importa Streamlit**. Ojo: hoy
`test_capas.py` NO lo vigilaria — usa `carpeta.glob("*.py")`, que no recurre,
asi que un subpaquete de `services/` queda fuera del guardia. Verificado el
2026-09-09. Arreglarlo es la Tarea 1.1 del plan, **antes** de escribir ninguna
linea del tutor.

La separación es la misma que se aplicó al agente en el commit `82e2d12`:
lógica en `services/`, pintado en `ui/`, y la costura por callbacks.

## 5. Modelo de datos

Base nueva e independiente: `~/.merlyn/ingles/progreso.db`, junto a
`~/.merlyn/ejecuciones/` que ya usa `system_tools.py`. **No se toca
`chat_history.db`**: la conversación va por el camino que ya existe, con
`kind="ingles"` en la columna que `history_db.py` ya tiene.

```sql
CREATE TABLE IF NOT EXISTS errores (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    regla        TEXT NOT NULL,      -- "past_simple_irregular": estable y contable
    tipo         TEXT NOT NULL,      -- gramatica|vocabulario|preposicion|orden|registro
    original     TEXT NOT NULL,
    correccion   TEXT NOT NULL,
    explicacion  TEXT NOT NULL,      -- en español, una frase
    confianza    REAL NOT NULL,
    origen       TEXT NOT NULL DEFAULT 'teclado',   -- teclado|voz (previsto para Fase 5)
    sesion_id    INTEGER REFERENCES sesiones(id),
    timestamp    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS dominio (          -- una fila por regla, no por error
    regla          TEXT PRIMARY KEY,
    tipo           TEXT NOT NULL,
    aciertos       INTEGER NOT NULL DEFAULT 0,
    fallos         INTEGER NOT NULL DEFAULT 0,
    ultimo_fallo   REAL,
    proximo_repaso REAL               -- sin uso en Fase 1-4; lo consumira el SRS
);

CREATE TABLE IF NOT EXISTS sesiones (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    modo           TEXT NOT NULL,
    inicio         REAL NOT NULL,
    fin            REAL,
    turnos         INTEGER NOT NULL DEFAULT 0,
    nivel_estimado TEXT
);

CREATE INDEX IF NOT EXISTS idx_errores_regla  ON errores(regla);
CREATE INDEX IF NOT EXISTS idx_errores_tiempo ON errores(timestamp);
```

Tres decisiones dentro del esquema:

- **`regla` es un identificador, no una frase.** Es lo que permite contar,
  agrupar y graficar. Si el corrector devuelve prosa ahí, la función pierde su
  razón de ser.
- **`origen` existe desde el día uno** aunque siempre valga `'teclado'` hasta la
  Fase 5. Los errores al hablar y al escribir no son los mismos y vas a querer
  verlos separados; añadir la columna después obliga a una migración.
- **`proximo_repaso` se crea vacía.** Es el gancho del SRS. Cuesta cero ahora y
  evita reescribir la tabla luego.

## 6. Contratos

```python
@dataclass(frozen=True)
class Error:
    regla: str
    tipo: str
    original: str
    correccion: str
    explicacion: str
    confianza: float

@dataclass(frozen=True)
class Correccion:
    texto_corregido: str
    errores: tuple[Error, ...]
    nivel_estimado: str        # A1..C2
    fortalezas: tuple[str, ...]  # 2, del prompt del corrector
    mejora: str                  # 1

@dataclass(frozen=True)
class Perfil:
    nivel: str
    peores: tuple[tuple[str, int], ...]   # (regla, fallos), de mayor a menor
    total_errores: int
    dias_racha: int

@dataclass(frozen=True)
class Semilla:
    """Con que arranca un turno. Lo unico que distingue a los cuatro modos."""
    modo: str          # escenario|documento|texto_pegado|ejercicio
    instruccion: str
    material: str = ""
    fuente: str = ""   # el localizador del corpus, cuando modo == documento

@dataclass
class ResultadoTurnoIngles:
    respuesta: str
    correccion: Correccion | None    # None si el corrector fallo
    aviso: str = ""                  # por que fallo, si fallo
```

`Correccion` y `Error` son `frozen` por el mismo motivo que `Hit` en
`retrieval.py`: son un dato observado, no un objeto que nadie deba mutar
después de crearlo.

## 7. El turno

```
  el alumno escribe en inglés
          │
          ├──► corregir()   llamada 1 · temperatura 0 · JSON · OpenRouter grande
          │         │
          │         └──► ProgresoDB.registrar()  →  errores + dominio
          │
          └──► responder()  llamada 2 · temperatura 0.7 · conversa · NO corrige
                    ▲
                    │
              prompt_de_conversacion(perfil, semilla)
              "Nivel B1. Falla en past_simple_irregular (7), preposicion_tiempo (4).
               Lleva la conversación hacia ahí."
```

**Por qué dos llamadas.** Corregir quiere temperatura 0 y formato rígido;
conversar quiere temperatura alta y naturalidad. Mezclarlas da un tutor que
corrige mal *y* conversa como un robot. El coste es el doble de latencia por
turno, asumible porque el turno de un alumno es lento de por sí. Discute toma
la misma decisión de forma independiente (Sec. 13), lo que refuerza el
argumento.

**Dónde está la evolución.** En `prompt_de_conversacion(perfil, ...)`. La misma app,
con el mismo modelo, se comporta distinto según lo que hayas fallado antes. No
hay magia: es una cadena de texto construida desde la tabla `dominio`.

**Paralelizar** las dos llamadas es posible (no dependen entre sí) y reduciría
la latencia a la mitad. Se deja para después de medir, no antes.

## 8. Los cuatro modos son cuatro semillas

Los modos no son cuatro funciones: son cuatro formas de **arrancar** el mismo
turno. La corrección, el perfil y la adaptación son idénticos en todos.

| Modo | Qué produce la semilla |
|---|---|
| `escenario` | Un escenario de rol de 60-80 palabras, generado o a medida |
| `documento` | Un fragmento del corpus RAG + "explícame esto en inglés" |
| `texto_pegado` | El texto del usuario, sin conversación: solo corrección |
| `ejercicio` | Un ejercicio apuntando a `perfil.peores`, generado al vuelo |

Eso convierte "cuatro modos" en unas 60 líneas, no en cuatro subsistemas.

**Matiz añadido el 2026-09-09**, al repasar la Fase 3: para `texto_pegado` esto
es falso. Los otros tres abren una conversación; ese solo corrige, y necesita
poder apagar la llamada de conversación (`procesar_turno(..., con_tutor=False)`).
Es una semilla en la forma, no en el flujo.

El modo `documento` es la ventaja que ninguna app de idiomas puede darte:
practicas con **tus** notas y **tu** código, ya indexados en `documents/`.
Reutiliza `Recuperador` tal cual.

## 9. Prompts

### 9.1 Corrector (temperatura 0)

```
Eres un corrector de inglés. Devuelve SOLO un objeto JSON, sin texto alrededor:

{"texto_corregido": "...",
 "errores": [{"regla": "<identificador_snake_case>",
              "tipo": "gramatica|vocabulario|preposicion|orden|registro",
              "original": "...", "correccion": "...",
              "explicacion": "<en español, una frase>",
              "confianza": 0.0-1.0}],
 "nivel_estimado": "A1|A2|B1|B2|C1|C2",
 "fortalezas": ["...", "..."],
 "mejora": "..."}

Reglas:
- Corrige SOLO errores importantes: los que dificultan el significado.
- Si la frase es correcta, "errores" va vacío. NO inventes errores para
  parecer útil.
- "regla" debe ser un identificador estable y reutilizable
  (past_simple_irregular, preposicion_tiempo_in_on_at). El mismo fallo
  siempre con el mismo nombre.
- confianza < 0.7 para diferencias de estilo o registro, no de corrección.
- Exactamente 2 fortalezas y 1 área de mejora.
```

Las líneas "solo errores importantes" y "2 fortalezas, 1 mejora" vienen de
Discute; el resto es propio.

### 9.2 Tutor (temperatura 0.7) — plantilla editable

El prompt del tutor **no es una constante, es una plantilla con huecos** que el
usuario puede editar desde Configuración (Sec. 9.4). Los huecos son lo que
inyecta el perfil, y por tanto lo que hace que el tutor evolucione.

```python
PLANTILLA_POR_DEFECTO = """Eres un tutor de inglés conversando con un alumno de nivel {nivel}.

Habla SOLO en inglés, a un nivel ligeramente por encima del suyo.
NO corrijas sus errores: otro sistema se encarga de eso.
Lleva la conversación, con naturalidad, hacia donde tenga que practicar: {debiles}.
Termina siempre con una pregunta que le obligue a producir lenguaje.

{instruccion}
{material}"""

HUECOS = {"nivel", "debiles", "instruccion", "material"}
HUECOS_QUE_ADAPTAN = {"nivel", "debiles"}   # sin estos, el tutor deja de aprender
```

`prompt_de_conversacion(perfil, semilla, plantilla=None)` usa la plantilla guardada o
la de por defecto. **La sustitución tiene que ser tolerante**: ver Sec. 9.4.

### 9.3 Generador de escenarios (temperatura alta, modelo pequeño)

Adaptado de `RANDOM_CONTEXT` de Discute (Apache 2.0, ver Sec. 13): un párrafo
de 60-80 palabras, máximo 4 frases, con `You are [hablante nativo]` / `I am
[aprendiz]`, un reto lingüístico implícito y un elemento cultural. Sin ejemplos
de diálogo — es por ahí por donde el modelo se va.

### 9.5 El catálogo cerrado de reglas — corrección del diseño, 2026-09-09

**Lo que decía este spec no funcionaba.** La Sec. 9.1 pedía al modelo un
identificador «estable y reutilizable». Medido contra modelos reales al
terminar la Fase 2, eso no basta: cuatro frases con el mismo fallo de fondo
(gerundio tras preposición) produjeron

```
gpt-4o-mini  : gerundio_after_look_forward_to, used_to_gerund,
               gerundio_after_preposition, gerundio_interesado   → 4 nombres
gemini-flash : gerundio_despues_preposicion, used_to_gerundio,
               gerundio_despues_preposicion, verbo_despues_preposicion → 3
```

Con eso, `dominio` se llena de casos únicos, `peores` no significa nada y el
tutor no puede dirigir la práctica. Se cae el cimiento de la función.

**Arreglo: cerrar el vocabulario**, el mismo criterio que ya se aplicó a
`TIPOS`. `src/services/ingles/taxonomia.py` fija ~47 reglas orientadas a lo
que falla quien piensa en español, más `otro` como válvula de escape. Con el
catálogo en el prompt, los dos modelos devolvieron **un solo nombre** para
los cuatro casos, y el mismo.

**Segundo hallazgo, del mismo día.** Con el catálogo pero sin glosas, las
correcciones eran correctas y las etiquetas no: `'The life is hard'` →
`'Life is hard'` se etiquetó `articulo_definido_falta` cuando el artículo
**sobra**, y la propia explicación del modelo decía lo contrario. El panel
habría dirigido la práctica al revés justo en el error más típico del
hispanohablante. Cada regla lleva ahora una glosa que marca la dirección
(FALTA / SOBRA). Verificado: los cuatro casos se etiquetan bien.

Coste: el catálogo con glosas son ~845 tokens por llamada, $0.000089 con
gpt-4o-mini. El tope de tamaño tiene test propio para que crecerlo sea una
decisión y no una deriva.

`Error.regla_cruda` y la columna del mismo nombre guardan lo que propuso el
modelo cuando no encaja, para poder ampliar el catálogo con datos reales:
`ProgresoDB.reglas_crudas_frecuentes()` dice de qué está hecho «otro».

### 9.4 Qué se puede editar y qué no

Los dos prompts parecen la misma clase de cosa y no lo son:

| | Si se rompe | ¿Se nota? | ¿Se deshace? |
|---|---|---|---|
| **Tutor** | La conversación se vuelve sosa | Al instante, leyendo | Sí, se reedita |
| **Corrector** | Fallan las correcciones, o entra basura en `dominio` | **Puede que no** | **No**: los datos malos ya están |

El prompt del tutor afecta solo a la calidad de la charla. El del corrector
alimenta el perfil, el nivel y la gráfica — **todo lo que se mide**. Un error
ahí es silencioso y contamina meses de datos.

De ahí la decisión asimétrica.

**El tutor: editable.** Un `st.text_area` en Configuración, guardado con
`_save_cfg` en `src/.env`, igual que `SYSTEM_PROMPT`. **Verificado el
2026-09-09** que `dotenv.set_key` y `dotenv_values` hacen ida y vuelta de un
valor multilínea sin perder nada, así que el mecanismo que ya existe sirve.

Es donde está el afinado que de verdad se quiere con el uso: que hable más
despacio, que no termine siempre con una pregunta, que use vocabulario de
trabajo. Y conviene recordar que `SYSTEM_PROMPT` ya es editable hoy **sin
ninguna salvaguarda**: esto sale más protegido que lo que ya hay.

Dos salvaguardas, ambas de coste único:

1. **Un hueco mal escrito no puede tumbar la sesión.** `"{nivel_}".format(...)`
   lanza `KeyError` a mitad de turno. La sustitución **no usa `str.format` a
   secas**: un formateador tolerante (~10 líneas) deja literal lo que no
   reconoce. Editar un prompt nunca puede romper la aplicación.

2. **Borrar `{debiles}` desactiva el aprendizaje en silencio.** La app sigue
   funcionando y el tutor deja de dirigirse a los errores del alumno. Al
   guardar, se compara con `HUECOS_QUE_ADAPTAN` y se **avisa** — sin bloquear;
   es su herramienta y puede querer probar sin eso.

   ```
   ⚠️ Tu plantilla no usa {debiles}. El tutor conversará igual, pero dejará de
      dirigir la práctica hacia tus errores. El panel seguirá midiendo.
   ```

Más un botón **«Restaurar por defecto»**.

**El corrector: visible, no editable.** Se muestra entero en Configuración en un
bloque de solo lectura (`st.code`), para poder ver exactamente qué se le pide al
modelo, pero sin caja de edición. No se guarda en `.env`: vive como constante en
`correccion.py`.

Si en el futuro se quiere abrir, hará falta traer con ello la sonda de JSON tras
guardar y un aviso de que los datos anteriores se midieron con otra regla. No
es v1.

**Nota de implementación**: la plantilla del corrector contiene el ejemplo de
JSON literal (`{"texto_corregido": ...}`). Aunque no sea editable, **nunca debe
pasar por `.format()`** o explotaría: la frase del alumno se concatena, no se
interpola. Tiene test propio porque es el tipo de cosa que alguien "arregla" sin
querer más adelante.

## 10. Configuración

```python
# --- Tutor de inglés ---
INGLES_MODELO_CORRECTOR = os.getenv("INGLES_MODELO_CORRECTOR", "")
INGLES_MODELO_CONVERSACION     = os.getenv("INGLES_MODELO_CONVERSACION", "")
INGLES_CONFIANZA_MINIMA = float(os.getenv("INGLES_CONFIANZA_MINIMA", 0.7))
INGLES_DB               = Path.home() / ".merlyn" / "ingles" / "progreso.db"
INGLES_MAX_TURNOS_CTX   = int(os.getenv("INGLES_MAX_TURNOS_CTX", 12))
INGLES_PROMPT_CONVERSACION     = os.getenv("INGLES_PROMPT_CONVERSACION", "")   # "" = usa la de por defecto
```

Solo el del tutor. El del corrector no es configuración: es una constante en
`correccion.py` (Sec. 9.4).

`INGLES_PROMPT_CONVERSACION` se guarda vacío por defecto y solo se rellena cuando el
usuario lo edita. Así una mejora futura de la plantilla por defecto llega sola
a quien no la haya tocado, en vez de quedar congelada en su `.env`.

Dos modelos separados aunque hoy ambos sean de OpenRouter: deja abierto el
híbrido (charla local barata + corrección remota buena) sin coste hoy.

`INGLES_MAX_TURNOS_CTX` acota el historial que se reinyecta. Discute lo aplana
sin límite y acaba reventando la ventana de contexto; es un fallo que no hay
que heredar.

**Regla de la Sec. 7.4 del spec anterior:** ninguna de estas constantes se
añade hasta que hay código que la lee. Nada de configuración muerta.

## 11. Interfaz

Pestaña **Inglés**, quinta en el radio del sidebar.

- **Arriba**: selector de modo (4) + `st.metric` con nivel y racha de días.
- **Centro**: el chat. Cada mensaje del alumno lleva debajo un expander
  `📝 Corrección`, plegado si no hubo errores y abierto si los hubo. Las
  correcciones con `confianza < INGLES_CONFIANZA_MINIMA` se muestran como
  "posible mejora", con otro icono, y **no entran en `dominio`**.
- **Sidebar**: las 5 reglas más falladas y una gráfica de errores por tipo en
  el tiempo.
- **Aviso permanente**: las frases que practiques salen de tu máquina hacia
  OpenRouter. Debe estar en la UI, no solo en el README.

En la pestaña **Configuración**, un expander `🎓 Tutor de inglés` con los dos
modelos, el umbral de confianza, la plantilla del tutor en un `text_area` con su
botón de restaurar, y el prompt del corrector en un `st.code` de solo lectura —
al lado del expander de identidad que ya guarda `SYSTEM_PROMPT`.

## 12. La costura del audio (Fase 5, diseñada ahora)

```
  🎤 audio ──► Whisper ──► texto ─┐
                                  │
                    [ sesion.procesar_turno(texto) ]  ← intacto
                                  │
  🔊 audio ◄── Kokoro ◄── texto ──┘
```

Si `procesar_turno` recibe texto plano y nunca un objeto de audio, añadir voz
toca **solo** `ui/ingles.py` más `stt.py` y `tts.py`. Ni una línea del
corrector, el perfil o el tutor cambia.

Dos errores de Discute que no se repiten:

- `whisper.load_model()` se llama **dentro** de su función de transcribir, así
  que recarga el modelo del disco en cada turno. Aquí va con
  `@st.cache_resource`. Igual con `KPipeline`.
- Su `except` devuelve `f"Transcription error: {e}"` **como si fuera el texto
  del alumno**, y eso acaba inyectado en el prompt como parte de la
  conversación. Aquí un fallo de transcripción es un fallo, no un turno.

Voces de Kokoro ya identificadas: `af_heart`, `af_bella` (mujer americana),
`am_fenrir` (hombre americano), `bf_emma`, `bm_fable` (británicas),
`KPipeline(lang_code='a')` para inglés americano.

## 13. Qué se toma de `5uru/Discute`

Repositorio revisado el 2026-09-09: 523 líneas en 4 ficheros, Apache 2.0,
`github.com/5uru/Discute`. Su propio caption lo describe como *"Demo
application"*; se mira como fuente de ideas de producto y prompts, no de
arquitectura.

**Se toma:** el escenario de rol como marco de práctica; la separación entre un
personaje que nunca corrige y un coach aparte; "corrige solo errores
importantes"; "2 fortalezas, 1 mejora"; pedir el nivel CEFR con confianza; y el
mapa de voces de Kokoro.

**No se toma:** su README anuncia SQLite y el repositorio **no tiene ni una
línea de base de datos** — verificado. Todo vive en `st.session_state` y se
pierde al refrescar, así que no hay progreso posible. Su coach devuelve prosa,
se lanza a mano con un botón y revisa la conversación entera de golpe, de modo
que nada se cuenta ni se atribuye a un turno. Es exactamente el fallo que este
diseño evita, y sirve de caso real de qué ocurre cuando el feedback no se
estructura.

## 14. Pruebas

Siguiendo el criterio del usuario sobre el volumen ("para qué tantos test si no
se ve reflejado en el funcionamiento"), ~20 pruebas, todas sobre fallos que
romperían la función en silencio:

**Nivel 1 — unitarias, sin red ni Ollama (la mayoría):**

- `corregir()` ante JSON malformado: texto antes del `{`, comillas simples,
  campo ausente, `confianza` fuera de rango, `errores` que no es lista.
  Devuelve `None` con aviso; la sesión sigue.
- El umbral de confianza filtra qué entra en `dominio`.
- `prompt_de_conversacion` nombra las tres reglas más falladas. **Si dejara de
  hacerlo, la app seguiría funcionando y dejaría de enseñar** — el peor tipo de
  fallo, y por eso tiene test propio.
- `nivel_estimado` usa la mediana de las últimas N, no la última: un turno
  atípico (copiaste una frase de un README) no debe subirte a C1.
- Agregación: N errores de la misma regla → una fila en `dominio` con el
  contador correcto.
- Cada semilla produce su instrucción; `documento` cita la fuente del corpus.
- La racha de días cuenta bien con huecos y con dos sesiones el mismo día.
- **Plantilla de conversación editada**: una sin `{debiles}` produce aviso al guardar;
  una con un hueco inventado (`{nivel_}`) **no lanza** y deja el texto literal;
  una vacía cae en la de por defecto.
- El prompt del corrector, que lleva llaves de JSON, **nunca pasa por
  `.format()`** — test propio, porque es lo que alguien "arregla" sin querer.

**Nivel 2 — con red, marcadas `@pytest.mark.openrouter`, excluidas por defecto:**

- La sonda de JSON acierta sobre un modelo real.
- Un turno completo de punta a punta.

## 15. Fases

Cada fase termina en algo que funciona; el plan de implementación las desarrolla
en tareas.

| # | Contenido | Entregable |
|---|---|---|
| 1 | `modelos.py`, `progreso.py`, `correccion.py`, `sonda_json.py` | Corrector probado, sin UI |
| 2 | `tutor.py`, `sesion.py`, `ui/ingles.py`, modo `escenario` | Ya se puede practicar |
| 3 | `semillas.py`: documento, texto pegado, ejercicio | Los cuatro modos |
| 4 | Panel de progreso: nivel, racha, gráfica | Se ve la evolución |
| 5 | *(opcional, aparte)* Whisper + Kokoro | Práctica hablada |

Si el trabajo se alarga, **la Fase 3 es la que se parte**: con el escenario de
rol ya hay un tutor usable.

## 16. Riesgos

1. **El corrector puede enseñarte algo falso**, y un error guardado tres meses
   es peor que no tener la función. Mitigado por: umbral de confianza, "no
   inventes errores" en el prompt, explicación siempre visible, y modelo grande.
2. **Tus frases de práctica salen de tu máquina.** Aviso permanente en la UI.
3. **Coste real.** Una llamada de corrección por turno, ~400 tokens ida y
   vuelta. Céntimos por sesión, pero es la primera función de Merlyn que gasta
   dinero: el panel debe llevar un contador de llamadas del mes.
4. **Doble latencia por turno.** Paralelizable si molesta; medir antes.
5. **`torch` en Fase 5** son ~2 GB en una máquina que ya usa swap. Por eso la
   fase es opcional y con dependencias separadas.
