"""El corrector: convertir la respuesta del modelo en datos utilizables.

El fallo mas probable de toda la funcion esta aqui: que el modelo no
devuelva JSON valido. Un modelo grande acierta casi siempre, pero "casi
siempre" a lo largo de meses son varios turnos rotos, y ninguno puede
tumbar la conversacion ni meter basura en el perfil.

Ninguna prueba de este fichero llama a la red: todas pasan su propio
`llamar`.
"""
import json
import pathlib

from src.services.ingles.correccion import (
    PROMPT_CORRECTOR,
    corregir,
    extraer_objeto_json,
)

RESPUESTA_BUENA = {
    "texto_corregido": "I went to the store yesterday.",
    "errores": [{
        "regla": "verbo_pasado_irregular",
        "tipo": "gramatica",
        "original": "I go",
        "correccion": "I went",
        "explicacion": "El pasado de 'go' es 'went'.",
        "confianza": 0.95,
    }],
    "nivel_estimado": "B1",
    "fortalezas": ["Buen orden de palabras", "Vocabulario claro"],
    "mejora": "Repasa los pasados irregulares.",
}


def responde(texto):
    """Un cliente falso que siempre contesta lo mismo."""
    return lambda _prompt: texto


def responde_json(objeto):
    return responde(json.dumps(objeto))


# ─── El camino feliz ──────────────────────────────────────────────────────────


def test_una_respuesta_limpia_se_convierte_en_correccion():
    correccion, aviso = corregir("I go to the store yesterday.", responde_json(RESPUESTA_BUENA))

    assert aviso == ""
    assert correccion.texto_corregido == "I went to the store yesterday."
    assert correccion.nivel_estimado == "B1"
    assert len(correccion.errores) == 1
    assert correccion.errores[0].regla == "verbo_pasado_irregular"
    assert correccion.errores[0].confianza == 0.95
    assert correccion.fortalezas == ("Buen orden de palabras", "Vocabulario claro")


def test_una_frase_correcta_no_genera_errores_inventados():
    """El prompt se lo prohibe, pero si el modelo devuelve la lista vacia el
    parseo tiene que respetarlo y no rellenar nada."""
    correccion, aviso = corregir("I went home.", responde_json(
        {**RESPUESTA_BUENA, "errores": []}
    ))

    assert aviso == ""
    assert correccion.errores == ()


# ─── Extraer el JSON de entre la paja ─────────────────────────────────────────


def test_se_extrae_el_json_de_un_bloque_de_codigo():
    texto = "```json\n" + json.dumps(RESPUESTA_BUENA) + "\n```"

    correccion, aviso = corregir("x", responde(texto))

    assert aviso == ""
    assert correccion.nivel_estimado == "B1"


def test_se_extrae_el_json_aunque_el_modelo_charle_antes_y_despues():
    texto = "Claro, aqui tienes el analisis:\n" + json.dumps(RESPUESTA_BUENA) + "\nEspero que ayude."

    correccion, aviso = corregir("x", responde(texto))

    assert aviso == ""
    assert correccion.nivel_estimado == "B1"


def test_una_llave_dentro_de_una_cadena_no_corta_la_extraccion():
    """Si el escaneo no distinguiera las llaves dentro de las cadenas, una
    explicacion que mencione {debiles} truncaria el objeto."""
    objeto = {**RESPUESTA_BUENA}
    objeto["errores"] = [{**RESPUESTA_BUENA["errores"][0],
                          "explicacion": "Usa la forma {sujeto} + verbo."}]

    correccion, aviso = corregir("x", responde_json(objeto))

    assert aviso == ""
    assert correccion.errores[0].explicacion == "Usa la forma {sujeto} + verbo."


def test_extraer_objeto_json_devuelve_none_si_no_hay_objeto():
    assert extraer_objeto_json("no hay ningun objeto aqui") is None
    assert extraer_objeto_json("{sin cerrar") is None


# ─── Respuestas rotas: avisar, nunca lanzar ───────────────────────────────────


def test_json_no_parseable_devuelve_none_con_aviso():
    """Comillas simples: no es JSON valido."""
    correccion, aviso = corregir("x", responde("{'texto_corregido': 'hola'}"))

    assert correccion is None
    assert aviso


def test_una_coma_final_no_lanza():
    correccion, aviso = corregir("x", responde('{"errores": [],}'))

    assert correccion is None
    assert aviso


def test_prosa_sin_nada_de_json_devuelve_none_con_aviso():
    correccion, aviso = corregir("x", responde("Tu frase esta bastante bien, animo."))

    assert correccion is None
    assert aviso


def test_sin_el_campo_errores_no_se_puede_usar_la_respuesta():
    """Sin la lista de errores no hay nada que medir: mejor descartar el turno
    que registrar una correccion a medias."""
    correccion, aviso = corregir("x", responde_json({"texto_corregido": "hola"}))

    assert correccion is None
    assert "errores" in aviso


def test_si_errores_no_es_una_lista_se_descarta_la_respuesta():
    correccion, aviso = corregir("x", responde_json({**RESPUESTA_BUENA, "errores": "ninguno"}))

    assert correccion is None
    assert aviso


def test_si_el_cliente_revienta_se_avisa_en_vez_de_propagar():
    """La conversacion tiene que poder continuar aunque OpenRouter falle."""
    def revienta(_prompt):
        raise ConnectionError("sin red")

    correccion, aviso = corregir("x", revienta)

    assert correccion is None
    assert "sin red" in aviso


# ─── Errores individuales malformados: descartar uno, salvar el resto ─────────


def _con_errores(*errores):
    return responde_json({**RESPUESTA_BUENA, "errores": list(errores)})


def _error(**cambios):
    return {**RESPUESTA_BUENA["errores"][0], **cambios}


def test_un_error_con_confianza_invalida_se_descarta_y_el_resto_sobrevive():
    correccion, aviso = corregir("x", _con_errores(
        _error(regla="preposicion_tiempo", confianza=0.9),
        _error(regla="orden_palabras", confianza="muy alta"),
        _error(regla="ortografia", confianza=7),
    ))

    assert [e.regla for e in correccion.errores] == ["preposicion_tiempo"]
    assert aviso  # se avisa de lo descartado, no se calla


def test_confianza_booleana_no_cuela_como_numero():
    """True es un int en Python: sin comprobarlo explicitamente pasaria como
    confianza 1.0, es decir, como la maxima certeza posible."""
    correccion, _ = corregir("x", _con_errores(_error(confianza=True)))

    assert correccion.errores == ()


def test_un_error_sin_regla_se_descarta():
    """Sin regla no se puede contar ni agrupar: no sirve para nada."""
    correccion, _ = corregir("x", _con_errores(
        _error(regla=""), _error(regla="orden_palabras")
    ))

    assert [e.regla for e in correccion.errores] == ["orden_palabras"]


# ─── El catalogo cerrado de reglas ────────────────────────────────────────────
# Medido el 2026-09-09 contra modelos reales: pedir el identificador en
# abierto da cuatro nombres distintos para el mismo fallo. Ver taxonomia.py.


def test_si_la_regla_es_del_catalogo_su_tipo_sale_del_catalogo():
    """Y no de lo que diga el modelo: si conocemos la regla, conocemos su
    familia, y es una fuente de inconsistencia menos."""
    correccion, _ = corregir("x", _con_errores(
        _error(regla="preposicion_tiempo", tipo="grammar")
    ))

    assert correccion.errores[0].tipo == "preposicion"   # no "grammar" ni "otro"
    assert correccion.errores[0].regla_cruda == ""


def test_una_regla_inventada_se_recoge_en_otro_sin_perder_el_nombre():
    """Es la fragmentacion que rompia el panel: cuatro nombres para el mismo
    fallo. Se agrupa en "otro", pero se guarda lo que propuso el modelo para
    poder ampliar el catalogo con datos reales."""
    correccion, _ = corregir("x", _con_errores(
        _error(regla="gerundio_after_look_forward_to", tipo="gramatica")
    ))

    error = correccion.errores[0]
    assert error.regla == "otro"
    assert error.regla_cruda == "gerundio_after_look_forward_to"
    assert error.tipo == "gramatica"      # la del modelo, que era valida


def test_una_regla_inventada_con_tipo_invalido_cae_del_todo_en_otro():
    correccion, _ = corregir("x", _con_errores(
        _error(regla="lo_que_sea", tipo="grammar")
    ))

    assert correccion.errores[0].tipo == "otro"


def test_el_prompt_lleva_el_catalogo_cerrado():
    """Sin el, el modelo inventa un identificador por frase y `dominio` se
    llena de casos unicos."""
    assert "verbo_gerundio_tras_preposicion" in PROMPT_CORRECTOR
    assert "nunca te inventes un identificador nuevo" in PROMPT_CORRECTOR


def test_un_elemento_que_no_es_un_objeto_se_descarta():
    correccion, _ = corregir("x", _con_errores("esto es una cadena", _error()))

    assert len(correccion.errores) == 1


# ─── Campos de cabecera tolerantes ────────────────────────────────────────────


def test_un_nivel_inventado_se_ignora_en_vez_de_colarse():
    """mediana_de_niveles ya ignora lo que no reconoce, asi que una cadena
    vacia fluye sin contaminar el historico de niveles."""
    correccion, _ = corregir("x", responde_json({**RESPUESTA_BUENA, "nivel_estimado": "Z9"}))

    assert correccion.nivel_estimado == ""


def test_sin_texto_corregido_se_devuelve_el_del_alumno():
    """No hay nada que corregir que enseñar, pero el turno sigue siendo util."""
    objeto = {k: v for k, v in RESPUESTA_BUENA.items() if k != "texto_corregido"}

    correccion, _ = corregir("I go home.", responde_json(objeto))

    assert correccion.texto_corregido == "I go home."


def test_fortalezas_que_no_son_una_lista_no_rompen_nada():
    correccion, _ = corregir("x", responde_json({**RESPUESTA_BUENA, "fortalezas": "buena"}))

    assert correccion.fortalezas == ()


# ─── El prompt ────────────────────────────────────────────────────────────────


def test_el_prompt_del_corrector_nunca_pasa_por_format():
    """Contiene el ejemplo de JSON literal, con llaves. Pasarlo por .format()
    lanzaria KeyError. Se concatena la frase del alumno, no se interpola.
    Test propio porque es justo lo que alguien "arregla" sin querer."""
    assert "{" in PROMPT_CORRECTOR   # sigue llevando el ejemplo de JSON dentro

    # La prueba de verdad: interpolarlo revienta, y por eso nadie debe hacerlo.
    import pytest
    with pytest.raises(KeyError):
        PROMPT_CORRECTOR.format(texto="hola")

    fuente = pathlib.Path("src/services/ingles/correccion.py").read_text(encoding="utf-8")
    assert "PROMPT_CORRECTOR.format" not in fuente


def test_el_prompt_prohibe_inventar_errores():
    assert "NO inventes" in PROMPT_CORRECTOR
