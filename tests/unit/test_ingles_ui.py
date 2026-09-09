"""Las decisiones de la pestaña Ingles que no dependen de Streamlit."""
from src.services.ingles.modelos import Correccion, Error
from src.ui.ingles import (
    correccion_a_json,
    correccion_desde_json,
    separar_por_confianza,
)


def error(regla, confianza):
    return Error(regla=regla, tipo="gramatica", original="I go",
                 correccion="I went", explicacion="Pasado.", confianza=confianza)


def correccion(*errores):
    return Correccion(texto_corregido="I went.", errores=tuple(errores),
                      nivel_estimado="B1", fortalezas=("a", "b"), mejora="c")


def test_lo_dudoso_se_enseña_aparte_de_lo_seguro():
    """Una diferencia de estilo presentada como error, y repetida durante
    meses, ensucia el perfil y desorienta al alumno."""
    seguros, dudosos = separar_por_confianza(
        (error("seguro", 0.9), error("dudoso", 0.4)), umbral=0.7
    )

    assert [e.regla for e in seguros] == ["seguro"]
    assert [e.regla for e in dudosos] == ["dudoso"]


def test_el_umbral_es_inclusivo_por_arriba():
    """Justo en el umbral cuenta como error: es el mismo criterio que usa
    ProgresoDB.registrar, y si difirieran la UI enseñaria una cosa y la base
    guardaria otra."""
    seguros, _ = separar_por_confianza((error("justo", 0.7),), umbral=0.7)

    assert len(seguros) == 1


def test_una_correccion_sobrevive_a_ida_y_vuelta_por_json():
    original = correccion(error("verbo_pasado_irregular", 0.9), error("otro", 0.3))

    recuperada = correccion_desde_json(correccion_a_json(original))

    assert recuperada == original


def test_un_registro_corrupto_no_tumba_la_pagina():
    """El resto del historial sigue siendo util."""
    assert correccion_desde_json("{esto no es json") is None
    assert correccion_desde_json('{"errores": [{"regla": "sin_los_demas"}]}') is None
    assert correccion_desde_json("") is None


# ─── El aviso al editar la plantilla del tutor ────────────────────────────────


def test_una_plantilla_sin_debiles_avisa():
    """Sin {debiles} el tutor conversa igual de bien y deja de enseñar: es un
    fallo que no da ninguna otra señal."""
    from src.ui.ingles import aviso_de_plantilla

    aviso = aviso_de_plantilla("Nivel {nivel}. {instruccion} {material}")

    assert "{debiles}" in aviso


def test_la_plantilla_por_defecto_no_avisa():
    from src.services.ingles.conversacion import PLANTILLA_POR_DEFECTO
    from src.ui.ingles import aviso_de_plantilla

    assert aviso_de_plantilla(PLANTILLA_POR_DEFECTO) == ""


def test_una_plantilla_vacia_no_avisa():
    """Vacia significa 'usa la de por defecto', que si adapta."""
    from src.ui.ingles import aviso_de_plantilla

    assert aviso_de_plantilla("") == ""
