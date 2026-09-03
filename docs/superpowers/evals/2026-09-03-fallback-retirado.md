# Retirada del fallback silencioso y calibración del umbral — 2026-09-03

Cierra la Task 9 (`src/services/retrieval.py`, commit `da6bc47` como base
de trabajo, WIP e incompleto). El centro de la tarea — retirar el
fallback del umbral y hacer visible el de excepción vía
`RetrievalResult.degradado` — ya estaba hecho en `da6bc47`. Este
documento cubre lo que quedaba: un defecto en el propio instrumento de
medición, la calibración del umbral con el instrumento ya corregido, y
la constancia de la limpieza de configuración muerta.

## El instrumento medía el sistema equivocado

`tests/eval/medir.py` nunca pasaba por `src.services.retrieval.Recuperador`.
Llevaba su propia réplica de la lógica de recuperación, escrita en la
Task 3 para reproducir el sistema **anterior** a este plan — fallback
silencioso del umbral incluido:

```python
relevantes = [d for d, s in resultados if s > cfg.RAG_SCORE_THRESHOLD]
if not relevantes and resultados:          # el fallback silencioso
    relevantes = [d for d, _ in resultados]
```

Esa réplica fue fiel a producción hasta la Task 6 inclusive (mismo
camino denso, mismo umbral, mismo fallback), así que medir con ella no
era un error hasta ese punto. La Task 9 retiró el fallback de
`Recuperador.recuperar()` pero la réplica de `medir.py` se quedó sin
tocar: el instrumento certificaba un comportamiento que producción ya
no tenía.

**Medido antes de tocar el instrumento** (mismo umbral 0.1 en ambos
casos, para aislar el efecto de qué se mide):

| camino medido                                    | MRR@5  | recall@1 | recall@5 | vacíos |
|---------------------------------------------------|--------|----------|----------|--------|
| réplica histórica de `medir.py` (con fallback)     | 0.9222 | 86.67 %  | 100.00 % | 0/15   |
| `Recuperador` real (sin fallback, Ruling L)        | 0.7889 | 73.33 %  | 86.67 %  | 2/15   |

**Comparabilidad histórica:** los números 0.9167 (baseline, Task 3) y
0.9222 (corpus separados, Task 6) siguen siendo válidos tal como están
documentados en `2026-09-03-baseline.md` y `2026-09-03-corpus-separados.md`
— se midieron cuando la réplica y producción eran la misma lógica. La
divergencia entre réplica y producción nace exactamente en esta tarea
(Task 9), no antes. Comparar 0.9222 con 0.7889 como si fuera una
regresión de esta tarea sería un error de lectura: no es que la
recuperación haya empeorado, es que dejó de mentir sobre 2 de las 15
preguntas que antes "acertaba" solo porque el fallback colaba el
documento correcto entre resultados sin filtrar.

**Corrección aplicada (Ruling L):** `tests/eval/medir.py` ahora
construye su recuperador con `src.services.retrieval.Recuperador`
(función `construir_recuperador_actual`, ruta primaria). La réplica
histórica se conserva bajo el nombre explícito
`construir_recuperador_baseline_historico`, con docstring que dice para
qué sirve (reproducir la línea base histórica bajo demanda) y que no es
la ruta primaria. `tests/eval/calibrar.py` ya pasaba por el
`Recuperador` real desde que se creó (no necesitó corrección), y ahora
además cuenta cuántas de las 15 preguntas devuelven un resultado vacío
por umbral en cada candidato.

## Calibración del umbral

Punto de partida honesto: **MRR@5 = 0.7889**, no 0.9222 — el umbral
heredado (0.1) es el valor arbitrario que nunca se eligió contra la
escala real de estos embeddings (scores medidos en el rango
`-0.0003`..`0.39`; Chroma avisa de que no están normalizados a `[0,1]`).

Barrido con `.venv/bin/python -m tests.eval.calibrar` (15 preguntas del
set dorado, sobre `chroma_db_eval/`, a través de `Recuperador.recuperar()`
real, incluido su fallback de excepción conservado):

| umbral | MRR@5  | recall@1 | recall@5 | vacíos |
|-------:|-------:|---------:|---------:|-------:|
| -0.050 | 0.9222 | 86.67 %  | 100.00 % | 0/15   |
| -0.020 | 0.9222 | 86.67 %  | 100.00 % | 0/15   |
|  0.000 | 0.9222 | 86.67 %  | 100.00 % | 0/15   |
|  0.020 | 0.9222 | 86.67 %  | 100.00 % | 0/15   |
|  0.050 | 0.9222 | 86.67 %  | 100.00 % | 0/15   |
|  0.060 | 0.8556 | 80.00 %  | 93.33 %  | 1/15   |
|  0.080 | 0.8556 | 80.00 %  | 93.33 %  | 1/15   |
|  0.100 | 0.7889 | 73.33 %  | 86.67 %  | 2/15   |
|  0.150 | 0.7222 | 66.67 %  | 80.00 %  | 3/15   |
|  0.200 | 0.6333 | 60.00 %  | 66.67 %  | 4/15   |
|  0.250 | 0.4667 | 46.67 %  | 46.67 %  | 8/15   |
|  0.300 | 0.2667 | 26.67 %  | 26.67 %  | 11/15  |
|  0.350 | 0.0667 |  6.67 %  |  6.67 %  | 14/15  |
|  0.390 | 0.0667 |  6.67 %  |  6.67 %  | 14/15  |

`MRR@5` sube monótonamente al bajar el umbral y se estanca en su
máximo (0.9222) para todo valor entre -0.05 y 0.05 — a partir de ahí ya
no hay ruido que filtrar sin perder documentos correctos, así que
bajar más el umbral no mejora ni empeora nada. Una segunda pasada más
fina localizó el borde exacto de la meseta entre **0.052** (todavía
0.9222) y **0.054** (cae a 0.8556, pierde la pregunta *"cuanto costo el
hotel en Lisboa"*): la ganancia de mover el umbral de 0.05 a 0.052 no es
real, es ruido de dónde cae exactamente el score límite de una sola
pregunta en un set dorado de 15 — perseguir ese cuarto decimal sería
sobreajustar al set dorado, no calibrar.

**Elegido: `RAG_SCORE_THRESHOLD = 0.05`.** Es el valor más alto de una
rejilla razonablemente espaciada que alcanza el MRR@5 máximo (regla del
enunciado: mejor MRR@5, empate resuelto a favor del umbral más alto,
porque filtra más ruido sin coste de calidad), con margen de seguridad
frente al borde real de la meseta (~0.053) en vez de apoyarse justo en
él. Con este umbral: **0 preguntas vacías de 15**, incluidas las dos que
0.1 dejaba sin respuesta.

Escrito en `src/.env` (única línea tocada; no se imprime ni se commitea
el fichero, que sigue en `.gitignore`).

## Antes / después

| momento                                              | MRR@5  | recall@1 | recall@5 | vacíos |
|-------------------------------------------------------|--------|----------|----------|--------|
| histórico (fallback, réplica — Task 6, no comparable directo desde aquí) | 0.9222 | 86.67 % | 100.00 % | 0/15 (por fallback, no honesto) |
| tras retirar el fallback, umbral sin calibrar (0.1)    | 0.7889 | 73.33 %  | 86.67 %  | 2/15   |
| tras calibrar el umbral (0.05)                         | 0.9222 | 86.67 %  | 100.00 % | 0/15   |

La calibración recupera el número histórico, pero por un motivo distinto
al fallback: ya no hay ningún resultado sin filtrar colándose como si
fuera relevante — las 15 preguntas superan el umbral porque su mejor
fragmento de verdad supera 0.05, no porque el sistema haya dejado de
filtrar. Las dos preguntas que 0.1 dejaba vacías
(*"descuento a partir de 200 unidades"*, *"que tipo de iva se aplica por
defecto"*, ambas de `facturacion.py`) vuelven a rango 1 con 0.05, sin
fallback de por medio — se verificó explícitamente con
`tests/eval/medir.py` tras escribir el umbral en `src/.env`.

## Configuración muerta retirada

`peso_denso` y `peso_lexico` en ambas entradas de `cfg.CORPORA`
(`src/config.py`) ya no tienen consumidor desde que las Tasks 7-8
(fusión híbrida RRF) se cancelaron. La retirada ya estaba hecha en el
commit WIP `da6bc47` pese a que su propio mensaje de commit decía lo
contrario ("Sin limpiar: peso_denso y peso_lexico siguen en
cfg.CORPORA") — el mensaje quedó desactualizado respecto al diff real.
Confirmado con:

```
$ grep -rn "peso_denso\|peso_lexico" --include="*.py" .
src/config.py:73:# NOTA: hasta la Task 6 este diccionario tambien llevaba "peso_denso" y
src/config.py:74:# "peso_lexico" para la fusion RRF hibrida. ...
```

Las únicas apariciones que quedan en todo el árbol son ese comentario
explicativo (histórico, no código muerto) y menciones en
`docs/superpowers/plans/` y `docs/superpowers/specs/` (documentación de
diseño, no código). Ningún `.py` lee esas claves. No se tocó nada más:
la retirada ya estaba completa.

## Qué mide y qué no

Se aplican las mismas salvedades que `2026-09-03-baseline.md` y
`2026-09-03-corpus-separados.md` (rango por documento vía sobre-pesca
`k*4` y deduplicación, MRR@5 como métrica primaria, recall@5 en su techo
como guardia de regresión, medición contra `chroma_db_eval/`, nunca
contra `chroma_db/`).

Salvedad específica de esta medición: `Recuperador` es la clase de
recuperación densa introducida en la Task 5 y es lo que mide este
documento y lo que ejercitan `tests/unit/test_estado_vacio.py`. **No es
todavía lo que ejecuta la aplicación real**: `main.py` (pestaña Chatear)
y `src/services/agent_service.py` (herramienta RAG del agente) siguen
llamando a `ChromaManager.get_context_from_query()`
(`src/services/vectors.py`), que conserva su propio fallback silencioso
de umbral sin tocar, con un comentario que lo describe como "el fallback
correcto". Conectar `Recuperador` a la aplicación y retirar
`get_context_from_query`/`load_retriever` es el alcance explícito de la
Task 10 (ver `task-10-brief.md`, que consume `Recuperador`,
`RetrievalResult` y `assemble_context` de esta tarea) — no de la Task 9.
Hasta que la Task 10 cierre esa conexión, el defecto que esta tarea
retira sigue presente en el camino que de verdad usa el usuario final;
solo está resuelto y probado en la capa de servicio que la Task 10 va a
enchufar.
