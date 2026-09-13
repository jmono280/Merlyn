"""Visor de rendimiento: la linea viva y la tabla comparativa.

Vive junto al visor de RAM del sidebar porque responde a la misma pregunta
-- que esta haciendo el modelo que tengo cargado -- y porque el sitio ya
existe.

Lo que decide algo (que numero se puede enseñar, cual hay que marcar como
poco fiable) esta en funciones puras, para poder probarlo sin Streamlit.
"""
import streamlit as st

SIN_DATO = "—"


def formatear_tasa(valor, sufijo: str = " tok/s") -> str:
    """Un numero legible, o una raya si no hay dato.

    Una raya y no un cero: "0.0 tok/s" afirma que el modelo no genera nada,
    cuando lo que pasa es que el proveedor no da esa metrica.
    """
    if valor is None:
        return SIN_DATO
    return f"{valor:.1f}{sufijo}"


def formatear_segundos(valor) -> str:
    return SIN_DATO if valor is None else f"{valor:.1f} s"


def formatear_coste(valor) -> str:
    """El coste acumulado. Los locales no tienen, y eso no es un cero."""
    if valor is None:
        return SIN_DATO
    # Cuatro decimales por debajo de un dolar: con dos, un gasto de $0.012 se
    # pintaria "$0.01" y se perderia el 20%. Comparar costes de modelos es
    # justo para lo que sirve esta columna.
    if valor < 1:
        return f"${valor:.4f}"
    return f"${valor:.2f}"


def linea_viva(metricas) -> str:
    """Resumen de una sola linea de la ultima llamada, para el sidebar."""
    if metricas is None:
        return ""
    partes = [f"⚡ {metricas.modelo}"]
    if metricas.gen_tok_s is not None:
        marca = "*" if metricas.medido_en_cliente else ""
        partes.append(f"{metricas.gen_tok_s:.1f} tok/s{marca}")
    if metricas.total_s is not None:
        partes.append(f"{metricas.total_s:.1f} s")
    if metricas.carga_s is not None:
        partes.append(f"carga {metricas.carga_s:.1f} s")
    if metricas.coste is not None:
        partes.append(formatear_coste(metricas.coste))
    return " · ".join(partes)


def fila_de_tabla(resumen) -> dict:
    """Una fila lista para pintar, con las marcas ya resueltas.

    `~` marca las medianas de pocas llamadas: con dos, "31.8 tok/s" es ruido
    disfrazado de dato. `*` marca lo medido desde el cliente, que incluye la
    red y por tanto no es comparable de frente con un modelo local.
    """
    sufijo = "" if resumen.fiable else " ~"
    marca = "*" if resumen.medido_en_cliente else ""
    return {
        "Modelo": resumen.modelo,
        "Llam.": resumen.llamadas,
        "Gen": (formatear_tasa(resumen.gen_tok_s, f"{marca} tok/s") + sufijo
                if resumen.gen_tok_s is not None else SIN_DATO),
        "Prompt": formatear_tasa(resumen.prompt_tok_s),
        "Carga": formatear_segundos(resumen.carga_s),
        "Coste": formatear_coste(resumen.coste_total),
    }


def _hay_algo_que_advertir(resumenes) -> list:
    avisos = []
    if any(not r.fiable for r in resumenes):
        avisos.append(
            f"`~` = menos de 5 llamadas: la mediana todavía es ruido."
        )
    if any(r.medido_en_cliente for r in resumenes):
        avisos.append(
            "`*` = medido desde el cliente, incluye la red: no es comparable "
            "de frente con un modelo local."
        )
    return avisos


def mostrar_rendimiento(contenedor, metricas_ultima, rendimiento_db) -> None:
    """Pinta la linea viva y el expander con la tabla comparativa."""
    linea = linea_viva(metricas_ultima)
    if linea:
        contenedor.caption(linea)

    resumenes = rendimiento_db.resumen()
    if not resumenes:
        return

    with contenedor.expander(f"📊 Comparar modelos ({len(resumenes)})"):
        st.dataframe(
            [fila_de_tabla(r) for r in resumenes],
            hide_index=True,
            width="stretch",
        )
        for aviso in _hay_algo_que_advertir(resumenes):
            st.caption(aviso)
        if st.button("🗑️ Borrar medidas", width="stretch", key="borrar_rendimiento"):
            rendimiento_db.borrar()
            st.rerun()
