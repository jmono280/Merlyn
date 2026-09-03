"""Prueba la aritmetica de metricas() sin tocar Chroma ni Ollama.

metricas() calcula MRR@k, recall@1 y recall@k a partir de una sola pasada
de rangos. Aqui se fija el rango de cada pregunta con un recuperador falso
y se comparan los resultados contra valores calculados a mano, no contra
lo que el codigo produzca.
"""
from tests.eval.arnes import FACTOR_SOBRE_PESCA, cargar_set_dorado, metricas, recall_en_k

PREGUNTAS_DORADAS = cargar_set_dorado()
N = len(PREGUNTAS_DORADAS)


def _fabricar_recuperador(rangos, k=5):
    """Construye un recuperador falso que respeta el contrato real:
    recibe (pregunta, corpus, k) y devuelve una lista de k nombres de
    fichero ordenada por relevancia.

    `rangos` es un dict pregunta -> rango deseado (1..k) o None si la
    fuente esperada no debe aparecer nunca. Las preguntas no listadas
    usan rango 1 por defecto.
    """
    esperadas = {e["pregunta"]: e["fuente_esperada"] for e in PREGUNTAS_DORADAS}

    def recuperador(pregunta, corpus, k_pedido):
        esperada = esperadas[pregunta]
        rango = rangos.get(pregunta, 1)
        recuperadas = []
        for posicion in range(1, k_pedido + 1):
            if rango is not None and posicion == rango:
                recuperadas.append(esperada)
            else:
                recuperadas.append(f"distractor-{posicion}.md")
        return recuperadas

    return recuperador


def test_ranking_perfecto_da_mrr_uno_y_recalls_uno():
    """Toda fuente esperada en rango 1 -> MRR=1.0, recall@1=1.0, recall@5=1.0."""
    recuperador = _fabricar_recuperador({})
    resumen, detalle = metricas(recuperador, k=5)

    assert resumen["mrr"] == 1.0
    assert resumen["recall_1"] == 1.0
    assert resumen["recall_k"] == 1.0
    assert all(d["rango"] == 1 for d in detalle)


def test_una_fuente_en_rango_2_contribuye_medio_punto():
    """14 preguntas en rango 1 y 1 en rango 2 -> MRR = (14*1 + 1*0.5) / 15."""
    pregunta_afectada = PREGUNTAS_DORADAS[0]["pregunta"]
    recuperador = _fabricar_recuperador({pregunta_afectada: 2})
    resumen, detalle = metricas(recuperador, k=5)

    esperado = (14 * 1.0 + 1 * 0.5) / N
    assert resumen["mrr"] == esperado

    fila = next(d for d in detalle if d["pregunta"] == pregunta_afectada)
    assert fila["rango"] == 2
    # recall@1 pierde exactamente esa pregunta, recall@5 no se entera.
    assert resumen["recall_1"] == (N - 1) / N
    assert resumen["recall_k"] == 1.0


def test_una_fuente_en_rango_5_contribuye_02():
    """14 preguntas en rango 1 y 1 en rango 5 -> MRR = (14*1 + 1*0.2) / 15."""
    pregunta_afectada = PREGUNTAS_DORADAS[0]["pregunta"]
    recuperador = _fabricar_recuperador({pregunta_afectada: 5})
    resumen, detalle = metricas(recuperador, k=5)

    esperado = (14 * 1.0 + 1 * 0.2) / N
    assert resumen["mrr"] == esperado

    fila = next(d for d in detalle if d["pregunta"] == pregunta_afectada)
    assert fila["rango"] == 5
    assert resumen["recall_1"] == (N - 1) / N
    assert resumen["recall_k"] == 1.0


def test_fuente_que_nunca_aparece_contribuye_cero_y_baja_recall_k():
    """Una fuente ausente de las k recuperadas: 0 al MRR, no cuenta en recall@k."""
    pregunta_afectada = PREGUNTAS_DORADAS[0]["pregunta"]
    recuperador = _fabricar_recuperador({pregunta_afectada: None})
    resumen, detalle = metricas(recuperador, k=5)

    esperado = (14 * 1.0 + 0.0) / N
    assert resumen["mrr"] == esperado

    fila = next(d for d in detalle if d["pregunta"] == pregunta_afectada)
    assert fila["rango"] is None
    assert pregunta_afectada != fila["esperada"]  # la esperada no esta en recuperadas
    assert fila["esperada"] not in fila["recuperadas"]

    assert resumen["recall_k"] == (N - 1) / N
    assert resumen["recall_k"] < 1.0
    assert resumen["recall_1"] == (N - 1) / N


def test_rangos_mixtos_promedian_correctamente_caso_medido_real():
    """Reproduce el caso medido en produccion: 13 en rango 1, 1 en rango 2,
    1 en rango 5. MRR@5 = 0.9133..., recall@1 = 86.67%, recall@5 = 100%."""
    pregunta_rango_2 = next(
        e["pregunta"] for e in PREGUNTAS_DORADAS
        if e["pregunta"] == "cual es el total reembolsable del viaje"
    )
    pregunta_rango_5 = next(
        e["pregunta"] for e in PREGUNTAS_DORADAS
        if e["pregunta"] == "cual es el presupuesto aprobado para la migracion"
    )
    recuperador = _fabricar_recuperador({
        pregunta_rango_2: 2,
        pregunta_rango_5: 5,
    })
    resumen, detalle = metricas(recuperador, k=5)

    mrr_esperado = (13 * 1.0 + 1 * 0.5 + 1 * 0.2) / 15
    assert resumen["mrr"] == mrr_esperado
    assert abs(resumen["mrr"] - 0.9133333333333333) < 1e-12

    assert resumen["recall_1"] == 13 / 15
    assert abs(resumen["recall_1"] - 0.8666666666666667) < 1e-12

    assert resumen["recall_k"] == 1.0

    # Consistencia interna: recall@1 y recall@5 se derivan de los mismos rangos.
    rangos = [d["rango"] for d in detalle]
    assert sum(1 for r in rangos if r == 1) / len(rangos) == resumen["recall_1"]
    assert sum(1 for r in rangos if r is not None) / len(rangos) == resumen["recall_k"]


def test_detalle_trae_las_claves_requeridas():
    recuperador = _fabricar_recuperador({})
    _, detalle = metricas(recuperador, k=5)
    for fila in detalle:
        assert set(fila.keys()) == {"pregunta", "corpus", "esperada", "recuperadas", "rango"}


def test_pide_k_por_el_factor_de_sobre_pesca_no_k_a_secas():
    """metricas() debe pedir k*FACTOR_SOBRE_PESCA chunks, no k, para poder
    deduplicar a k documentos distintos incluso si varios chunks seguidos
    pertenecen al mismo documento."""
    k_pedidos = []

    def recuperador(pregunta, corpus, k_pedido):
        k_pedidos.append(k_pedido)
        esperada = {e["pregunta"]: e["fuente_esperada"] for e in PREGUNTAS_DORADAS}[pregunta]
        return [esperada] * k_pedido  # cualquier contenido vale, solo importa k_pedido

    metricas(recuperador, k=5)

    assert k_pedidos == [5 * FACTOR_SOBRE_PESCA] * N


def test_documento_repetido_en_varios_chunks_no_infla_su_propio_rango():
    """Caso real (Q9, 'como se invalida la cache entera'): el recuperador
    devolvia ['cache.py', 'cache_lru.py', 'cache_lru.py', 'cache_lru.py',
    'cache.py'] -- 5 slots mostrando solo 2 documentos distintos. cache.py
    debe quedar en rango 1 (primera aparicion), no fallar ni desplazarse
    por las repeticiones de cache_lru.py."""
    pregunta = "como se invalida la cache entera"
    assert any(e["pregunta"] == pregunta for e in PREGUNTAS_DORADAS)

    def recuperador(preg, corpus, k_pedido):
        # Repite el patron real observado, extendido a k_pedido chunks.
        patron = ["cache.py", "cache_lru.py", "cache_lru.py", "cache_lru.py", "cache.py"]
        return (patron * ((k_pedido // len(patron)) + 1))[:k_pedido]

    resumen, detalle = metricas(recuperador, k=5)
    fila = next(d for d in detalle if d["pregunta"] == pregunta)

    assert fila["rango"] == 1
    assert fila["recuperadas"] == ["cache.py", "cache_lru.py"]  # solo 2 fuentes distintas


def test_documento_fragmentado_desplaza_el_rango_de_otro_sin_inflar_puestos():
    """Caso real (Q3, 'presupuesto aprobado para la migracion'): 5 slots con
    solo 4 documentos distintos porque uno de ellos ocupa 2 chunks seguidos.
    La fuente esperada, en el ultimo puesto DISTINTO, debe quedar en rango 4,
    no en rango 5 (que seria contar chunks, no documentos)."""
    pregunta = "cual es el presupuesto aprobado para la migracion"
    esperada = next(e["fuente_esperada"] for e in PREGUNTAS_DORADAS if e["pregunta"] == pregunta)

    def recuperador(preg, corpus, k_pedido):
        patron_chunks = [
            "revision-presupuestos-ti.md",
            "revision-presupuestos-ti.md",  # mismo documento, segundo chunk
            "revision-presupuestos.md",
            "gastos-formacion.md",
            esperada,
        ]
        return (patron_chunks * ((k_pedido // len(patron_chunks)) + 1))[:k_pedido]

    resumen, detalle = metricas(recuperador, k=5)
    fila = next(d for d in detalle if d["pregunta"] == pregunta)

    assert fila["recuperadas"] == [
        "revision-presupuestos-ti.md",
        "revision-presupuestos.md",
        "gastos-formacion.md",
        esperada,
    ]
    assert fila["rango"] == 4


def test_recall_en_k_delega_en_metricas_y_coincide_con_recall_k():
    """recall_en_k debe ser un unico bucle: su fraccion de aciertos tiene que
    coincidir exactamente con resumen['recall_k'] de metricas() sobre el
    mismo recuperador, para que ambas metricas no puedan divergir en silencio
    tras el fix de deduplicacion."""
    pregunta_afectada = PREGUNTAS_DORADAS[0]["pregunta"]
    recuperador = _fabricar_recuperador({pregunta_afectada: None})

    resumen, _ = metricas(recuperador, k=5)
    recall, detalle_recall = recall_en_k(recuperador, k=5)

    assert recall == resumen["recall_k"]
    assert recall == (N - 1) / N
    for fila in detalle_recall:
        assert set(fila.keys()) == {"pregunta", "corpus", "esperada", "recuperadas", "acierto"}
