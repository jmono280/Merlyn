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

| umbral | MRR@5  | recall@1 | recall@5 | vacíos | degradados | frag/pregunta |
|-------:|-------:|---------:|---------:|-------:|-----------:|---------------:|
| -0.050 | 0.9222 | 86.67 %  | 100.00 % | 0/15   | 0          | 3.93           |
| -0.020 | 0.9222 | 86.67 %  | 100.00 % | 0/15   | 0          | 3.53           |
|  0.000 | 0.9222 | 86.67 %  | 100.00 % | 0/15   | 0          | 3.33           |
|  0.020 | 0.9222 | 86.67 %  | 100.00 % | 0/15   | 0          | 2.67           |
|  0.030 | 0.9222 | 86.67 %  | 100.00 % | 0/15   | 0          | 2.53           |
|  0.050 | 0.9222 | 86.67 %  | 100.00 % | 0/15   | 0          | 2.33           |
|  0.060 | 0.8556 | 80.00 %  | 93.33 %  | 1/15   | 0          | 2.07           |
|  0.080 | 0.8556 | 80.00 %  | 93.33 %  | 1/15   | 0          | 1.93           |
|  0.100 | 0.7889 | 73.33 %  | 86.67 %  | 2/15   | 0          | 1.80           |
|  0.150 | 0.7222 | 66.67 %  | 80.00 %  | 3/15   | 0          | 1.33           |
|  0.200 | 0.6333 | 60.00 %  | 66.67 %  | 4/15   | 0          | 0.87           |
|  0.250 | 0.4667 | 46.67 %  | 46.67 %  | 8/15   | 0          | 0.47           |
|  0.300 | 0.2667 | 26.67 %  | 26.67 %  | 11/15  | 0          | 0.27           |
|  0.350 | 0.0667 |  6.67 %  |  6.67 %  | 14/15  | 0          | 0.07           |
|  0.390 | 0.0667 |  6.67 %  |  6.67 %  | 14/15  | 0          | 0.07           |

`degradados` cuenta cuántas de las 15 preguntas activaron el fallback de
excepción conservado (Ruling K) para ese candidato — si fuera distinto
de 0 en alguna fila, el MRR@5 de esa fila estaría parcialmente producido
por resultados sin puntuar (score centinela 0.0, sin pasar por el
umbral), y esa fila no serviría para elegir umbral. Es **0 en toda la
rejilla**: ninguna fila de esta tabla está contaminada por el fallback
de excepción.

`frag/pregunta` es el promedio de fragmentos que `Recuperador.recuperar`
devuelve por pregunta, medido con el mismo `k` que usa la aplicación real
(`cfg.RAG_N_RESULTS = 5`), no con la sobre-pesca `k*4` que usa el cálculo
de rango. Es la columna que faltaba: `MRR@5` no puede ver cuánto ruido
adicional se cuela junto al fragmento correcto, solo si ese fragmento
sigue en rango. Por eso la tabla, leída solo por `MRR@5`, parece decir
"cualquier umbral entre -0.05 y 0.05 es igual de bueno" — y es falso:
a -0.05 el filtro deja pasar 3.93 fragmentos por pregunta de media
(prácticamente todo lo que Chroma recupera), y a 0.05 solo 2.33 — casi
la mitad de ruido, con el mismo MRR@5.

`MRR@5` sube monótonamente al bajar el umbral y se estanca en su máximo
(0.9222) para todo valor entre -0.05 y 0.05 — a partir de ahí ya no hay
ruido que filtrar sin perder documentos correctos, así que bajar más el
umbral no mejora ni empeora el MRR (aunque sí sigue subiendo el
fragmentos/pregunta, es decir, sigue dejando pasar más ruido). Una
segunda pasada más fina localizó el borde exacto de la meseta: **0.052**
todavía da 0.9222, **0.053** ya cae a 0.8556 (pierde la pregunta *"cuanto
costo el hotel en Lisboa"*, vacíos pasa de 0/15 a 1/15).

**RULING M — se anula la regla de desempate del plan ("en empate,
preferir el umbral más alto") tal como estaba escrita.** Esa regla se
escribió asumiendo que un empate en MRR@5 es un empate real entre
opciones indistinguibles. No lo es: MRR@5 es ciego a la cantidad de
ruido que deja pasar cada punto de la meseta, y la columna
`frag/pregunta` sí lo mide — con lo cual el "empate" tiene, en realidad,
dos variables en juego, no una: cuánto ruido se filtra (mejor cuanto más
alto el umbral) y cuánto margen queda frente al acantilado real en
~0.053 antes de que el filtro empiece a descartar documentos correctos
(peor cuanto más alto el umbral, porque más cerca del borde). La frase
original de este documento en su primera versión ("margen de seguridad
frente al borde real ... en vez de apoyarse justo en él", eligiendo
0.05) describía mal esa segunda variable como si fuera un margen de
seguridad cómodo, cuando en realidad 0.05 deja solo **0.003** de margen
en una escala de scores que abarca 0.39 — el equivalente a apoyarse
justo en el borde. Con las dos variables cuantificadas:

| umbral | MRR@5  | frag/pregunta | margen al acantilado (0.053) |
|-------:|-------:|---------------:|-------------------------------:|
|  0.020 | 0.9222 | 2.67           | 0.033                          |
|  0.030 | 0.9222 | 2.53           | 0.023                          |
|  0.050 | 0.9222 | 2.33           | 0.003                          |

0.05 conserva solo 0.20 fragmentos/pregunta menos que 0.03 (2.33 vs
2.53, un 8 % menos de ruido) a cambio de quedarse con **8 veces menos**
margen frente al acantilado (0.003 vs 0.023) en una escala de 0.39 de
ancho — cualquier variación menor del modelo de embeddings, del
troceado o del corpus puede desplazar ese borde y dejar a 0.05 filtrando
documentos correctos que hoy pasa. **Elegido: `RAG_SCORE_THRESHOLD =
0.03`** — misma MRR@5 (0.9222), 73 % del filtrado de ruido de 0.05
medido sobre el conjunto de candidatos sobre-pescado (`k*4`) que usa el
controlador de la calibración para calcular rango, no sobre el `frag/pregunta`
de la tabla de arriba. Esa es una base de medición distinta y da un número
distinto a propósito: leído con el `frag/pregunta` de producción (`k=5`) de la
propia tabla — 2.53 (a 0.03) y 2.33 (a 0.05) frente a un peor caso de 3.93 sin
filtrar — el mismo cálculo da **≈87,5 %** ((3.93-2.53)/(3.93-2.33)), no 73 %.
Ninguna de las dos cifras es errónea; miden bases distintas y no deben leerse
como si se contradijeran. Además, 0.03 conserva 8 veces más margen frente a un
desplazamiento del acantilado que 0.05. Con este umbral:
**0 preguntas vacías de 15** (incluidas las dos que 0.1 dejaba sin
respuesta) y **0 filas contaminadas por el fallback de excepción**.

Escrito en `src/.env` (única línea tocada; no se imprime ni se commitea
el fichero, que sigue en `.gitignore`) y como nuevo valor por defecto en
`src/config.py:27` — ver más abajo por qué el default también tenía que
cambiar.

**Umbrales que desactivan el filtro por completo.** Los scores medidos
bajan hasta `-0.0003`, y `filtrar_por_umbral` usa `score > umbral`. Un
umbral en 0 o negativo (p. ej. -0.05, que en la tabla de arriba también
marca MRR@5 = 0.9222) no es "un filtro muy permisivo": dejar pasar 3.93
fragmentos de media por pregunta frente a los 2.33-2.53 de un umbral
positivo es, en la práctica, el fallback silencioso retirado en esta
misma tarea, reintroducido por configuración en vez de por código. Un
umbral así **no debe elegirse nunca**, con independencia de lo que diga
el MRR@5 — no hay margen entre "casi no filtra" y "ya no filtra nada" en
la parte negativa de esta escala. Guarda mínima añadida en
`tests/test_entorno.py::test_umbral_de_relevancia_no_desactiva_el_filtro`
(`cfg.RAG_SCORE_THRESHOLD > 0`).

## Antes / después

| momento                                              | MRR@5  | recall@1 | recall@5 | vacíos |
|-------------------------------------------------------|--------|----------|----------|--------|
| histórico (fallback, réplica — Task 6, no comparable directo desde aquí) | 0.9222 | 86.67 % | 100.00 % | 0/15 (por fallback, no honesto) |
| tras retirar el fallback, umbral sin calibrar (0.1)    | 0.7889 | 73.33 %  | 86.67 %  | 2/15   |
| tras calibrar el umbral (0.03)                         | 0.9222 | 86.67 %  | 100.00 % | 0/15   |

La calibración recupera el número histórico, pero por un motivo distinto
al fallback: ya no hay ningún resultado sin filtrar colándose como si
fuera relevante — las 15 preguntas superan el umbral porque su mejor
fragmento de verdad supera 0.03, no porque el sistema haya dejado de
filtrar. Las dos preguntas que 0.1 dejaba vacías
(*"descuento a partir de 200 unidades"*, *"que tipo de iva se aplica por
defecto"*, ambas de `facturacion.py`) vuelven a rango 1 con 0.03, sin
fallback de por medio — se verificó explícitamente con
`tests/eval/medir.py` tras escribir el umbral en `src/.env` y en el
default de `src/config.py:27`.

**Por qué el default de `config.py` también tenía que cambiar.**
`src/config.py:27` leía `float(os.getenv("RAG_SCORE_THRESHOLD", 0.1))` —
el 0.1 heredado. Todo el trabajo de calibración de esta sección vivía
únicamente en `src/.env`, que está en `.gitignore`: un clon nuevo del
repo, un contenedor, un entorno de CI, o el usuario perdiendo ese
fichero arrancarían en 0.1 — exactamente la configuración medida arriba
en MRR@5 = 0.7889 con 2 de 15 preguntas vacías. El default de
`RAG_SCORE_THRESHOLD` en `config.py` pasa a ser `0.03`, con un comentario
que remite a este documento; `src/.env` sigue existiendo y sigue
llevando `RAG_SCORE_THRESHOLD = 0.03`, pero ahora es una anulación
explícita de un valor ya sano, no el único sitio donde vive la
respuesta.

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

Efecto secundario de bajar `RAG_SCORE_THRESHOLD` a 0.03: como
`RAG_SCORE_THRESHOLD` es una variable de configuración global
(`src/config.py`), también cambia el comportamiento de
`ChromaManager.get_context_from_query()` (`src/services/vectors.py:158`),
el camino que sí ejecuta hoy la aplicación real. El efecto es benigno:
ese método conserva su propio fallback silencioso ("si el filtro deja
todo vacío, devolver todos los resultados sin filtrar"), y un umbral más
bajo hace que ese fallback se dispare con menos frecuencia — nunca más,
nunca peor. Pero conviene no leer esto como que la Task 9 "ya mejoró
algo en producción": el umbral se calibró midiendo `Recuperador`, un
camino de código distinto al que corre `main.py`/`agent_service.py` hoy;
que ambos compartan la misma variable de configuración es una
coincidencia de implementación, no una validación de que 0.03 sea el
valor correcto para el camino con fallback todavía activo.
