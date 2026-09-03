# Corpus separados con troceado propio — 2026-09-03

Medido con `.venv/bin/python -m tests.eval.medir` tras la Task 6 (dos
corpus, `notas` y `codigo`, cada uno con su propio splitter — ver
`src/services/troceado.py` y `cfg.CORPORA`), contra el mismo almacén
Chroma dedicado a la evaluación (`chroma_db_eval/`) y el mismo corpus
fijo y set dorado de 15 preguntas que el baseline
(`docs/superpowers/evals/2026-09-03-baseline.md`). Ese documento sigue
siendo la referencia de comparación: **MRR@5 = 0.9167 · recall@1 =
86.67% · recall@5 = 100.00%**.

**MRR@5 = 0.9222**  ·  recall@1 = 86.67% (13/15)  ·  recall@5 = 100.00% (15/15)

**Delta frente al baseline: MRR@5 +0.0056** (0.9167 → 0.9222). recall@1 y
recall@5 no se mueven.

## Qué cambió y cómo se midió

`tests/eval/arnes.py::indexar_corpus_de_prueba` dejó de trocear con un
`RecursiveCharacterTextSplitter(500, 50)` genérico fijo y pasó a llamar a
`src.services.troceado.trocear()` fichero a fichero — la misma función
que usa la ingesta real (`src/services/ingest.py`) — antes de indexar con
`ChromaManager.add_documents(..., ya_troceado=True)`. Esto es intencional
y va más allá de lo que pedía el brief original de la tarea (que solo
mencionaba cambiar los tamaños de chunk): si el arnés hubiera seguido
usando el splitter de caracteres genérico con los tamaños nuevos, nunca
habría ejercitado el troceado consciente de sintaxis para `codigo`
(`RecursiveCharacterTextSplitter.from_language`), que es precisamente lo
que esta tarea introduce. Sin este cambio la medición no habría podido
detectar el efecto real del trabajo.

Fragmentos por corpus (mismo corpus fijo: 16 ficheros en `notas`, 10 en
`codigo`):

| corpus | antes (500/50, splitter genérico) | después (troceado propio) |
|---|---|---|
| notas  | 48 fragmentos (chunk 800/150, texto genérico) | 29 fragmentos |
| codigo | 38 fragmentos (chunk 1500/200, sintaxis Python) | 13 fragmentos |

Menos fragmentos en ambos casos porque el chunk es mayor (800/1500 vs.
500) y, en `codigo`, porque el splitter respeta límites de función en vez
de cortar cada 500 caracteres a ciegas.

## Desglose por corpus

```
notas  MRR@5 = 0.8333  (7 preguntas, 29 fragmentos indexados)
codigo MRR@5 = 1.0000  (8 preguntas, 13 fragmentos indexados)
```

## Interpretación

Las dos preguntas con margen ya identificadas en el baseline eran ambas
de `notas`:

- *"cual es el presupuesto aprobado para la migracion"* (`reunion-abril.md`):
  rango **4 → 3**. Mejora real, aunque no alcanza rango 1: `revision-presupuestos.md`
  y `revision-presupuestos-ti.md` — dos distractores léxicamente muy
  cercanos (ambos hablan de "presupuesto") — siguen por delante.
- *"cual es el total reembolsable del viaje"* (`gastos-viaje.md`): rango
  **2 → 2**, sin cambio. `gastos-viaje-madrid.md` sigue recuperándose
  primero.

`codigo` no se mueve: ya estaba en MRR@5 = 1.0000 (las 8 preguntas en
rango 1) antes de esta tarea, así que no había margen que ganar ahí — el
troceado consciente de sintaxis no tenía ninguna pregunta que arreglar en
este set dorado concreto. Su valor no es visible en el número agregado,
pero sí en la propiedad estructural que se propuso arreglar: con el
splitter genérico de 500 caracteres, una cabecera `def` puede partirse a
mitad de línea (comprobado en `tests/unit/test_troceado.py`); con
`RecursiveCharacterTextSplitter.from_language(Language.PYTHON, ...)` eso
queda excluido por construcción, no solo evitado por suerte en este
corpus.

En conjunto: **mejora pequeña y real** (+0.0056 en MRR@5, exactamente el
movimiento de 1/4 a 1/3 en una sola pregunta, dividido entre 15), sin
regresión en recall@1 ni recall@5. Es del tamaño que predecía el brief
("el hueco es estrecho... espera un movimiento pequeño como mucho"): 13
de las 15 preguntas ya estaban en rango 1 antes de esta tarea y no tenían
margen para subir; de las 2 restantes, solo una se movió, y solo un
puesto.

No se han tocado los tamaños de chunk para perseguir un número mejor:
`notas` usa 800/150 y `codigo` 1500/200 porque son los valores del spec
(ver `cfg.CORPORA`), no un valor ajustado a este resultado.

## Qué mide y qué no

Se aplican las mismas salvedades que el baseline (rango por documento
distinto vía sobre-pesca `k*4` y deduplicación, MRR@5 como métrica
primaria, recall@5 en su techo como guardia de regresión, medición contra
`chroma_db_eval/` y no contra el `chroma_db/` real). Ver
`docs/superpowers/evals/2026-09-03-baseline.md` para el detalle completo
de esas decisiones; no se repiten aquí.

Nota adicional específica de esta medición: `codigo` llegó a esta tarea
ya en su techo (MRR@5 = 1.0000, recall@1 = 100% dentro del corpus), así
que el set dorado actual no tiene sensibilidad para detectar mejoras
futuras en la recuperación de código salvo que empeoren. Esto es una
limitación del set de 15 preguntas, no de la medición.
