"""Las decisiones del visor de rendimiento que no dependen de Streamlit."""
from src.services.metricas_modelo import MetricasLlamada
from src.services.rendimiento import ResumenModelo
from src.ui.rendimiento import (
    fila_de_tabla,
    formatear_coste,
    formatear_tasa,
    linea_viva,
)


def metricas(**cambios):
    campos = dict(proveedor="ollama", modelo="gemma3:4b", total_s=2.3,
                  carga_s=4.1, prompt_tokens=36, prompt_tok_s=142.3,
                  gen_tokens=50, gen_tok_s=31.8, coste=None,
                  medido_en_cliente=False, timestamp=1.0)
    campos.update(cambios)
    return MetricasLlamada(**campos)


def resumen(**cambios):
    campos = dict(proveedor="ollama", modelo="gemma3:4b", llamadas=12,
                  total_s=2.3, carga_s=4.1, prompt_tok_s=142.3, gen_tok_s=31.8,
                  coste_total=None, medido_en_cliente=False, fiable=True)
    campos.update(cambios)
    return ResumenModelo(**campos)


# ─── Un hueco es una raya, nunca un cero ──────────────────────────────────────


def test_sin_dato_se_pinta_una_raya():
    """"0.0 tok/s" afirmaria que el modelo no genera nada, cuando lo que pasa
    es que el proveedor no da esa metrica."""
    assert formatear_tasa(None) == "—"
    assert formatear_coste(None) == "—"


def test_un_coste_minusculo_no_se_redondea_a_cero():
    """Cuatro millonesimas no son gratis, y "$0.00" lo diria."""
    assert formatear_coste(0.012) == "$0.0120"   # con dos decimales seria $0.01
    assert formatear_coste(1.5) == "$1.50"


# ─── La linea viva ────────────────────────────────────────────────────────────


def test_la_linea_viva_resume_la_ultima_llamada():
    linea = linea_viva(metricas())

    assert "gemma3:4b" in linea
    assert "31.8 tok/s" in linea
    assert "2.3 s" in linea
    assert "carga 4.1 s" in linea


def test_sin_carga_la_linea_no_la_menciona():
    """El modelo ya estaba en RAM: decir "carga 0.0 s" seria inventarse un
    dato que no existe."""
    assert "carga" not in linea_viva(metricas(carga_s=None))


def test_lo_medido_en_cliente_se_marca_en_la_linea():
    assert "31.8 tok/s*" in linea_viva(metricas(medido_en_cliente=True))


def test_sin_metricas_no_hay_linea():
    assert linea_viva(None) == ""


def test_la_linea_de_un_modelo_de_pago_enseña_el_coste():
    assert "$" in linea_viva(metricas(coste=4.05e-06, medido_en_cliente=True))


# ─── La tabla ─────────────────────────────────────────────────────────────────


def test_una_mediana_de_pocas_llamadas_se_marca():
    """Con dos llamadas el numero es ruido; presentarlo igual que uno de
    cincuenta seria darle una autoridad que no tiene."""
    assert fila_de_tabla(resumen(fiable=False, llamadas=2))["Gen"].endswith("~")
    assert not fila_de_tabla(resumen())["Gen"].endswith("~")


def test_lo_medido_en_cliente_se_marca_en_la_tabla():
    assert "*" in fila_de_tabla(resumen(medido_en_cliente=True))["Gen"]


def test_un_modelo_sin_velocidad_se_pinta_con_raya_no_con_marcas():
    fila = fila_de_tabla(resumen(gen_tok_s=None, medido_en_cliente=True, fiable=False))

    assert fila["Gen"] == "—"


def test_la_fila_lleva_las_columnas_que_se_esperan():
    assert set(fila_de_tabla(resumen())) == {
        "Modelo", "Llam.", "Gen", "Prompt", "Carga", "Coste"
    }
