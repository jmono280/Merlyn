# Plan de implementación — Tutor de inglés

**Spec:** `docs/superpowers/specs/2026-09-09-tutor-ingles-design.md`
**Fecha:** 2026-09-09
**Estado:** pendiente de aprobación del usuario

## Global Constraints

- **TDD**: cada tarea empieza escribiendo los tests, comprobando que fallan,
  implementando y comprobando que pasan. El orden no es negociable.
- **Sin Streamlit en `src/services/`**, subpaquetes incluidos (Tarea 1.1).
- **Nada de configuración muerta**: una constante en `config.py` se añade en la
  misma tarea que el código que la lee, nunca antes.
- **NINGÚN COMMIT SIN APROBACIÓN EXPLÍCITA DEL USUARIO.** Al terminar cada
  tarea se le enseña el mensaje de commit redactado y **se espera su
  respuesta**. No se ejecuta `git commit` hasta que diga que sí. Tampoco
  `git add`, `git push`, ni ninguna otra operación que altere el repositorio.
  Si una tarea termina y el usuario no ha respondido, el trabajo se queda en el
  árbol de trabajo y se sigue o se para, pero no se commitea.
- Los mensajes de commit van en español, explican el porqué y no solo el qué.
- **Suite completa en verde** (`pytest tests/ -m "not ollama" -q`) antes de
  cerrar cada tarea. Punto de partida: **259 tests**.
- **Nada queda corriendo** después de una verificación: ni servidores de
  Streamlit, ni procesos hijos. Comprobarlo explícitamente.
- Las pruebas que gastan dinero van marcadas `@pytest.mark.openrouter` y
  quedan excluidas por defecto.

## Contexto medido antes de escribir el plan

- `conversations.kind` ya existe (`history_db.py:67`) y aísla al agente. El
  tutor usará `kind="ingles"` sin tocar el esquema.
- `test_capas.py:35` usa `glob("*.py")`, **no recurre**: un subpaquete de
  `services/` no está vigilado hoy. Verificado el 2026-09-09.
- `~/.merlyn/` ya existe como raíz de datos fuera del repo
  (`system_tools.py:34`).
- `openrouter.py` ya trae el catálogo en vivo con filtro de tools y de gratuitos.
- `turno_agente.py` (commit `82e2d12`) es el patrón a seguir: lógica fuera de la
  UI, costura por callbacks.

---

# FASE 1 — El corrector, probado y sin interfaz

Al terminar la fase: se puede corregir una frase desde un script y el error
queda guardado y agregado. No hay pestaña todavía.

### Tarea 1.1: Que el guardia de capas vigile los subpaquetes

- [ ] **Step 1**: Test que falla — crear un fichero temporal
      `src/services/_sonda_capas/importa_st.py` con `import streamlit` y
      comprobar que `test_ningun_servicio_importa_streamlit` lo detecta.
- [ ] **Step 2**: Ejecutar y ver que **no** falla (ese es el bug).
- [ ] **Step 3**: Cambiar `ficheros_python_de` a `carpeta.rglob("*.py")`,
      manteniendo el filtro de dotfiles (los AppleDouble de macOS ya mordieron
      una vez).
- [ ] **Step 4**: Ejecutar y ver que ahora sí falla ante la mutación; retirar el
      fichero temporal y ver la suite en verde.
- [ ] **Step 5**: Suite completa. Mensaje de commit al usuario y **esperar aprobación**.

### Tarea 1.2: Los contratos (`modelos.py`)

- [ ] **Step 1**: Tests de los dataclasses: `Error` y `Correccion` son `frozen`,
      `Perfil.peores` viene ordenado de mayor a menor, `Semilla` acepta
      `material` y `fuente` vacíos.
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: Implementar `src/services/ingles/modelos.py` según Sec. 6 del
      spec.
- [ ] **Step 4**: Ejecutar y verificar que pasan.
- [ ] **Step 5**: Mensaje de commit al usuario y **esperar aprobación**.

### Tarea 1.3: La base de progreso (`progreso.py`)

- [ ] **Step 1**: Tests contra `tmp_path`:
      - Crea el esquema completo, y es idempotente (llamar dos veces no rompe).
      - `registrar()` con N errores de la misma regla → **una** fila en
        `dominio` con `fallos == N`.
      - Solo entra en `dominio` lo que supera `INGLES_CONFIANZA_MINIMA`; lo de
        baja confianza sí se guarda en `errores` pero no cuenta.
      - `perfil()` devuelve las peores reglas ordenadas.
      - `nivel_estimado()` usa la **mediana** de las últimas N sesiones: una
        muestra atípica de C1 entre B1 no cambia el nivel.
      - `dias_racha()` con huecos, y con dos sesiones el mismo día (cuenta 1).
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: Implementar `ProgresoDB` (Sec. 5 del spec). `INGLES_DB` y
      `INGLES_CONFIANZA_MINIMA` entran en `config.py` **en este step**, que es
      cuando algo las lee.
- [ ] **Step 4**: Ejecutar y verificar que pasan.
- [ ] **Step 5**: Comprobar a mano que `~/.merlyn/ingles/progreso.db` se crea
      y **permanece** (no borrarla al limpiar: ya pasó una vez con
      `~/.merlyn/`).
- [ ] **Step 6**: Suite completa. Mensaje de commit al usuario y **esperar aprobación**.

### Tarea 1.4: El corrector (`correccion.py`)

El fallo más probable de toda la función está aquí: que el modelo no devuelva
JSON válido. Los tests van sobre todo a eso.

- [ ] **Step 1**: Tests con un cliente falso que devuelve cadenas fijas:
      - JSON limpio → `Correccion` bien poblada.
      - JSON envuelto en ```` ```json ... ``` ```` → se extrae igual.
      - Texto charlatán antes del `{` → se extrae igual.
      - Comillas simples / coma final → devuelve `None` con aviso, **no lanza**.
      - Falta `errores` o no es lista → `None` con aviso.
      - `confianza` fuera de `[0,1]` o no numérica → ese error se descarta, el
        resto de la corrección sobrevive.
      - `nivel_estimado` fuera de A1..C2 → se ignora, no se inventa.
      - Frase correcta → `errores` vacío y **no** se inventan errores.
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: Implementar `corregir()` con el prompt de la Sec. 9.1.
      El parseo es defensivo: extraer el primer objeto `{...}` balanceado,
      validar campo a campo, descartar lo inválido sin tumbar el resto.
      `INGLES_MODELO_CORRECTOR` entra en `config.py` **en este step**, que es
      cuando algo la lee.
- [ ] **Step 4**: Ejecutar y verificar que pasan.
- [ ] **Step 5**: Mensaje de commit al usuario y **esperar aprobación**.

### Tarea 1.5: La sonda de JSON (`sonda_json.py`)

Mismo patrón que `sonda.py` del agente: comprobar **antes** de dejarte empezar,
no fallar a mitad de sesión.

- [ ] **Step 1**: Tests con cliente falso — devuelve JSON → `soporta=True`;
      devuelve prosa → `soporta=False` con detalle; lanza excepción →
      `se_ejecuto=False` (que **no** es lo mismo que "el modelo no vale", la
      distinción que ya se aprendió con la sonda de tools).
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: Implementar `probar_json()` con timeout.
- [ ] **Step 4**: Ejecutar y verificar que pasan.
- [ ] **Step 5**: Prueba real contra un modelo de OpenRouter, marcada
      `@pytest.mark.openrouter`.
- [ ] **Step 6**: Suite completa. Mensaje de commit al usuario y **esperar aprobación**.

**Fin de Fase 1** — parar y enseñar al usuario: corregir una frase real desde
un script y ver la fila en `dominio`. Los commits de la fase quedan **pendientes
de su aprobación uno a uno**.

---

# FASE 2 — Se puede practicar

Al terminar: pestaña Inglés funcionando en modo escenario de rol, de punta a
punta.

### Tarea 2.1: El prompt del tutor, como plantilla editable (`tutor.py`)

El prompt no es una constante: es una plantilla con huecos que el usuario podrá
editar (Sec. 9.2 y 9.4 del spec). Eso cambia qué hay que probar.

- [ ] **Step 1**: Tests —
      - El prompt por defecto **nombra las tres reglas más falladas**. Si dejara
        de hacerlo, la app seguiría funcionando y dejaría de enseñar: por eso
        tiene test propio.
      - Incluye el nivel; dice "no corrijas"; un perfil vacío (primer día, sin
        errores) produce un prompt válido y no una cadena rota.
      - **Una plantilla del usuario sin `{debiles}` no lanza**, y
        `huecos_ausentes()` la señala para que la UI avise.
      - **Un hueco inventado (`{nivel_}`) no lanza `KeyError`**: se deja literal.
        Editar un prompt nunca puede tumbar la sesión.
      - Plantilla vacía o solo espacios → cae en la de por defecto.
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: Implementar `prompt_de_conversacion(perfil, semilla, plantilla=None)`
      con un formateador tolerante (**no `str.format` a secas**) y
      `huecos_ausentes()`.
- [ ] **Step 4**: Ejecutar y verificar que pasan.
- [ ] **Step 5**: Enseñar el mensaje de commit y **esperar aprobación**.

### Tarea 2.2: El turno (`sesion.py`)

- [ ] **Step 1**: Tests — `procesar_turno` devuelve `ResultadoTurnoIngles` con
      respuesta y corrección; si el corrector devuelve `None`, **la conversación
      continúa** con un aviso, no se cae; los errores se registran en
      `ProgresoDB`; el historial que se reinyecta se recorta a
      `INGLES_MAX_TURNOS_CTX` (el fallo de crecimiento sin límite de Discute).
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: Implementar `procesar_turno()`, con la costura por callbacks
      igual que `turno_agente.py`. `INGLES_MODELO_CONVERSACION` y
      `INGLES_MAX_TURNOS_CTX` entran en `config.py` en este step.
- [ ] **Step 4**: Ejecutar y verificar que pasan.
- [ ] **Step 5**: Mensaje de commit al usuario y **esperar aprobación**.

### Tarea 2.3: El generador de escenarios

- [ ] **Step 1**: Tests — `semilla_escenario()` produce `modo="escenario"` y
      pide entre 60 y 80 palabras; con una situación a medida, la incorpora;
      sin ella, pide una aleatoria.
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: Implementar en `semillas.py` (Sec. 9.3, adaptado de Discute).
- [ ] **Step 4**: Ejecutar y verificar que pasan.
- [ ] **Step 5**: Mensaje de commit al usuario y **esperar aprobación**.

### Tarea 2.4: La pestaña

- [ ] **Step 1**: Añadir "Inglés" al radio de `main.py` y crear
      `src/ui/ingles.py`: selector de modo, chat con `kind="ingles"`, expander
      de corrección por mensaje, aviso permanente de que el texto sale a
      OpenRouter.
- [ ] **Step 2**: Las correcciones bajo el umbral se pintan como "posible
      mejora", con otro icono, y no cuentan.
- [ ] **Step 3**: Verificar con `AppTest` (headless, sin servidor) que la
      pestaña renderiza y que el expander de corrección aparece.
- [ ] **Step 4**: Arrancar la app de verdad, hacer un turno real, **cerrarla** y
      comprobar que no queda ningún proceso.
- [ ] **Step 5**: Suite completa. Mensaje de commit al usuario y **esperar aprobación**.

### Tarea 2.5: La plantilla del tutor, editable desde Configuración

Solo el tutor. El prompt del corrector se muestra pero **no se edita**: alimenta
todo lo que se mide, y un error ahí es silencioso e irreversible (Sec. 9.4 del
spec).

- [ ] **Step 1**: Tests —
      - Guardar una plantilla sin `{debiles}` produce el aviso, y **no bloquea**.
      - «Restaurar por defecto» deja `INGLES_PROMPT_CONVERSACION` vacío en `.env`, de
        modo que una mejora futura de la plantilla por defecto llegue sola.
      - El prompt del corrector **no** se escribe en `.env` ni se lee de ahí.
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: Expander `🎓 Tutor de inglés` en la pestaña Configuración:
      los dos modelos, el umbral, la plantilla del tutor en `text_area` con
      botón de restaurar, y el prompt del corrector en un `st.code` de solo
      lectura. `INGLES_PROMPT_CONVERSACION` entra en `config.py` en este step.
- [ ] **Step 4**: Verificar con `AppTest` que el expander renderiza, que el
      aviso aparece al meter una plantilla sin `{debiles}`, y que el prompt del
      corrector se pinta sin caja de edición.
- [ ] **Step 5**: Suite completa. Mensaje de commit al usuario y **esperar
      aprobación**.

**Fin de Fase 2** — parar y usarlo unos días antes de seguir. Lo que se aprenda
usándolo debe poder cambiar las fases 3 y 4.

---

# FASE 3 — Los otros tres modos

**Reescrita el 2026-09-09**, tras repasarla al terminar la Fase 2. La version
anterior tenia tres tareas de dos lineas y daba por bueno que los cuatro modos
eran "cuatro formas de arrancar el mismo turno". Al mirarla de cerca, eso es
falso para uno de ellos, otro estaba sin especificar y un tercero tiene un
prerrequisito que nadie habia comprobado.

**El orden cambia.** Antes: documento, texto pegado, ejercicio. Ahora el texto
pegado va primero, porque es el unico que da valor sin depender de nada mas: se
puede usar hoy con un correo de verdad. El modo documento pasa al final porque
depende de que haya corpus que leer.

### Tarea 3.1: Modo texto pegado

No es una semilla como las otras: **no conversa**. Los otros tres abren una
charla; este solo corrige. `procesar_turno` llama siempre a la conversacion, asi
que hay que poder apagarla -- y de paso cuesta la mitad, que en textos largos
importa.

Decision que el plan anterior no tomaba: **no ensucia la conversacion**. Pegar
un correo para revisarlo no es parte de la charla con el tutor. Va en su propio
panel; los errores si cuentan en el perfil, con `origen="teclado"`.

- [ ] **Step 1**: Tests —
      - `procesar_turno(..., con_tutor=False)` devuelve la correccion, deja
        `respuesta` vacia y **no llama** a la conversacion (comprobado con un
        doble que registraria la llamada).
      - Los errores se registran igual que en un turno normal.
      - Texto vacio o en blanco se rechaza antes de gastar una llamada.
      - Un texto por encima del limite se rechaza con un mensaje que dice
        cuanto sobra, en vez de truncarlo en silencio y corregir a medias.
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: `con_tutor` en `procesar_turno` y `INGLES_MAX_CARACTERES` en
      `config.py`, que es cuando se lee.
- [ ] **Step 4**: Panel en la pestaña: `text_area`, boton, y la correccion
      debajo con el mismo formato que en la conversacion.
- [ ] **Step 5**: Verificar con `AppTest`. Suite completa. Mensaje de commit al
      usuario y **esperar aprobacion**.

### Tarea 3.2: Modo ejercicio

El plan anterior decia "un ejercicio" sin decir de que tipo. **No es una
interfaz nueva: es una apertura dirigida.** La conversacion suelta tres o cuatro
frases para transformar, el alumno responde, el corrector comprueba. Asi sigue
siendo una `Semilla` y no un subsistema.

Lo que el plan no podia prever: ahora existe `GLOSAS` (taxonomia.py). El
ejercicio puede decirle al modelo *que* taladrar en sus propias palabras --
"tras preposicion va -ing: interested in learn -> in learning" -- en vez de
pasarle un identificador pelado que tendria que interpretar.

- [ ] **Step 1**: Tests —
      - La semilla nombra las reglas de `perfil.peores` **y sus glosas**.
      - Con perfil vacio (primer dia) sale un ejercicio generico de nivel A2 en
        vez de una instruccion rota o vacia.
      - Una regla que este en `peores` pero no en el catalogo (`otro`) no
        rompe: se salta, no se inventa una glosa.
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: `semilla_ejercicio()` en `semillas.py`.
- [ ] **Step 4**: Añadirlo a `MODOS` en la pestaña.
- [ ] **Step 5**: Suite completa. Mensaje de commit al usuario y **esperar
      aprobacion**.

### Tarea 3.3: Modo documento

**Prerrequisito medido el 2026-09-09**: el corpus tiene 28 fragmentos en
`notas` (dos PDF) y **cero en `codigo`**. La mitad de la propuesta -- "practica
con tu codigo" -- hoy no existe. Indexar algo de codigo no es un extra, es
condicion para que el modo signifique algo.

**Aviso de privacidad propio.** Uno de los dos documentos indexados es el CV del
usuario. Explicarlo en ingles es de hecho el mejor caso de uso que tiene esto
(practicar entrevistas), pero implica que datos personales viajan a OpenRouter.
El aviso general de la pestaña no basta: al elegir este modo hay que decir que
sale el fragmento recuperado, no solo lo que el alumno escriba.

- [ ] **Step 0**: Comprobar con el usuario si quiere indexar codigo antes de
      seguir. Si no, el modo se construye igual pero solo sobre `notas`.
- [ ] **Step 1**: Tests —
      - La semilla cita la fuente (`Hit.source` y su localizador).
      - Sin resultados por encima del umbral, lo dice claramente en vez de
        inventar material o devolver una semilla vacia.
      - El fragmento se recorta si es enorme, para no dispararse el prompt.
- [ ] **Step 2**: Ejecutar y verificar que falla.
- [ ] **Step 3**: `semilla_documento()` reutilizando `Recuperador` tal cual.
- [ ] **Step 4**: Selector de corpus en la pestaña + el aviso especifico.
- [ ] **Step 5**: Verificar con `AppTest`. Suite completa. Mensaje de commit al
      usuario y **esperar aprobacion**.

---

# FASE 4 — Se ve la evolución

### Tarea 4.1: Panel de progreso

- [ ] Tests: la serie temporal agrupa por día correctamente y no se rompe con
      días sin datos.
- [ ] `st.metric` con nivel y racha; gráfica de errores por tipo; las 5 reglas
      más falladas; contador de llamadas del mes (Riesgo 3 del spec).
- [ ] Verificar con `AppTest`. Commit **previa aprobación**.

### Tarea 4.2: Documentación

- [ ] `Readme.md`: sección del tutor de inglés, cómo se configura, qué sale
      de la máquina y qué no.
- [ ] `memories.md`: qué se hizo, qué se dejó fuera y por qué.
- [ ] Commit **previa aprobación**.

---

# FASE 5 — Voz (opcional, decisión aparte)

**No empezar sin decidirlo explícitamente.** Arrastra `torch` + `torchaudio`
(~2 GB) a una máquina que ya usa swap. Dependencias en un
`requirements-voz.txt` separado.

### Tarea 5.1: Whisper (STT)

- [ ] `src/services/ingles/stt.py`: `transcribir(bytes) -> str | None`.
- [ ] El modelo se carga **una vez** (`@st.cache_resource` en la capa de UI, no
      dentro de la función de transcribir).
- [ ] Un fallo de transcripción devuelve `None`, **nunca** una cadena de error
      que acabe inyectada como si fuera lo que dijo el alumno.
- [ ] Los errores de turnos hablados se guardan con `origen="voz"`.

### Tarea 5.2: Kokoro (TTS)

- [ ] `src/services/ingles/tts.py`: `sintetizar(texto, voz) -> bytes | None`.
- [ ] Selector de acento: `af_heart`, `af_bella`, `am_fenrir`, `bf_emma`,
      `bm_fable`. Pipeline cacheado.

### Tarea 5.3: Separar errores hablados de escritos

- [ ] El panel distingue `origen` — es el motivo por el que la columna existe
      desde la Fase 1.

---

## Orden de ejecución y puntos de parada

```
Fase 1 ──► [PARADA: enseñar el corrector funcionando]
Fase 2 ──► [PARADA: usarlo unos días antes de seguir]
Fase 3 ──► Fase 4 ──► [PARADA: decidir si Fase 5 merece los 2 GB]
```

Si algo se alarga, **la Fase 3 es la que se parte**: con el escenario de rol ya
hay un tutor usable, y los otros tres modos pueden llegar de uno en uno.
