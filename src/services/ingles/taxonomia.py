"""Catalogo cerrado de reglas de error.

Medido contra modelos reales el 2026-09-09: pedirle al modelo un
identificador "estable y reutilizable" en abierto NO produce identificadores
estables. Cuatro frases con el mismo fallo de fondo (gerundio tras
preposicion) dieron cuatro nombres distintos con gpt-4o-mini
-- gerundio_after_look_forward_to, used_to_gerund, gerundio_after_preposition,
gerundio_interesado -- y tres con gemini-2.5-flash. Con este catalogo en el
prompt, los dos modelos devolvieron UNO solo, y el mismo.

Sin esto, `dominio` se llena de casos unicos, `peores` no significa nada y el
tutor no puede dirigir la practica hacia ningun sitio. Es el mismo criterio
que ya se aplico a TIPOS en modelos.py: lo que hay que agrupar, se cierra.

La lista no es una gramatica inglesa generica: es lo que falla quien piensa
en español. Si crece la familia "otro", ahi estan los candidatos a añadir
(los errores guardan `regla_cruda` con lo que propuso el modelo).
"""

REGLAS = {
    # ── Verbos ────────────────────────────────────────────────────────────────
    "verbo_pasado_simple": "gramatica",
    "verbo_pasado_irregular": "gramatica",
    "verbo_presente_perfecto": "gramatica",       # el mas confundido desde el español
    "verbo_presente_continuo": "gramatica",
    "verbo_futuro": "gramatica",
    "verbo_condicional": "gramatica",
    "verbo_modal": "gramatica",
    "verbo_auxiliar_do": "gramatica",             # 'do you know' / negaciones
    "verbo_tercera_persona_s": "gramatica",       # 'he go'
    "verbo_concordancia_sujeto": "gramatica",
    "verbo_voz_pasiva": "gramatica",
    "verbo_gerundio_tras_preposicion": "gramatica",   # 'interested in learn'
    "verbo_infinitivo_vs_gerundio": "gramatica",      # 'I enjoy to read'
    "verbo_phrasal": "gramatica",

    # ── Sustantivos y determinantes ───────────────────────────────────────────
    "sustantivo_plural": "gramatica",
    "sustantivo_incontable": "gramatica",         # 'informations', 'advices'
    "sustantivo_genitivo_saxon": "gramatica",
    "articulo_definido_falta": "gramatica",
    "articulo_definido_sobrante": "gramatica",    # 'the life is hard'
    "articulo_indefinido": "gramatica",

    # ── Pronombres ────────────────────────────────────────────────────────────
    "pronombre_sujeto_omitido": "gramatica",      # el español lo omite, el ingles no
    "pronombre_objeto": "gramatica",
    "pronombre_posesivo": "gramatica",
    "pronombre_relativo": "gramatica",
    "pronombre_reflexivo": "gramatica",

    # ── Adjetivos y adverbios ─────────────────────────────────────────────────
    "adjetivo_comparativo": "gramatica",
    "adjetivo_superlativo": "gramatica",
    "adjetivo_ed_ing": "gramatica",               # bored / boring
    "adverbio_formacion": "gramatica",
    "adverbio_frecuencia": "orden",

    # ── Preposiciones ─────────────────────────────────────────────────────────
    "preposicion_tiempo": "preposicion",          # in / on / at
    "preposicion_lugar": "preposicion",
    "preposicion_movimiento": "preposicion",
    "preposicion_dependiente": "preposicion",     # depend ON, interested IN

    # ── Orden ─────────────────────────────────────────────────────────────────
    "orden_palabras": "orden",
    "orden_adjetivos": "orden",
    "orden_pregunta": "orden",                    # 'where you are going?'
    "orden_negacion": "orden",

    # ── Vocabulario ───────────────────────────────────────────────────────────
    "vocabulario_falso_amigo": "vocabulario",     # actually / actualmente
    "vocabulario_impreciso": "vocabulario",
    "vocabulario_colocacion": "vocabulario",      # 'make a photo'
    "vocabulario_traduccion_literal": "vocabulario",

    # ── Registro y forma ──────────────────────────────────────────────────────
    "registro_formalidad": "registro",
    "registro_cortesia": "registro",
    "ortografia": "otro",
    "puntuacion": "otro",

    # Valvula de escape. Sin una salida explicita el modelo se inventa un
    # nombre nuevo, que es justo el problema que este catalogo resuelve.
    "otro": "otro",
}


GLOSAS = {
    "verbo_pasado_simple": "'I go yesterday' -> 'I went'",
    "verbo_pasado_irregular": "forma irregular mal: 'buyed' -> 'bought'",
    "verbo_presente_perfecto": "have/has + participio: 'I live here since 2020' -> 'I have lived'",
    "verbo_presente_continuo": "'I am work now' -> 'I am working'",
    "verbo_futuro": "will / going to mal usados",
    "verbo_condicional": "'if I would have' -> 'if I had'",
    "verbo_modal": "can/must/should mal usados: 'I can to go'",
    "verbo_auxiliar_do": "falta do/does/did en negacion o pregunta: 'you no have' -> 'you do not have'",
    "verbo_tercera_persona_s": "falta la -s: 'he go' -> 'he goes'",
    "verbo_concordancia_sujeto": "sujeto y verbo no concuerdan en numero",
    "verbo_voz_pasiva": "pasiva mal formada",
    "verbo_gerundio_tras_preposicion": "tras preposicion va -ing: 'interested in learn' -> 'in learning'",
    "verbo_infinitivo_vs_gerundio": "el verbo pide una forma u otra: 'I enjoy to read' -> 'enjoy reading'",
    "verbo_phrasal": "phrasal verb mal construido o inexistente",
    "sustantivo_plural": "plural mal formado: 'childs' -> 'children'",
    "sustantivo_incontable": "incontable en plural: 'informations' -> 'information'",
    "sustantivo_genitivo_saxon": "'the car of my brother' -> el genitivo sajon",
    "articulo_definido_falta": "FALTA 'the' y hace falta: 'I went to cinema' -> 'to the cinema'",
    "articulo_definido_sobrante": "SOBRA 'the': 'the life is hard' -> 'life is hard', 'by the bus' -> 'by bus'",
    "articulo_indefinido": "a/an mal usados o ausentes: 'he is teacher' -> 'a teacher'",
    "pronombre_sujeto_omitido": "falta el sujeto, que en ingles es obligatorio: 'is raining' -> 'it is raining'",
    "pronombre_objeto": "him/her/them mal usados",
    "pronombre_posesivo": "his/her/their mal usados",
    "pronombre_relativo": "who/which/that mal usados u omitidos",
    "pronombre_reflexivo": "myself/yourself mal usados",
    "adjetivo_comparativo": "'more big' -> 'bigger'",
    "adjetivo_superlativo": "'the most big' -> 'the biggest'",
    "adjetivo_ed_ing": "'I am boring' cuando se quiere decir 'I am bored'",
    "adverbio_formacion": "adjetivo donde toca adverbio: 'speak slow' -> 'slowly'",
    "adverbio_frecuencia": "always/never mal colocados en la frase",
    "preposicion_tiempo": "in/on/at con horas y fechas",
    "preposicion_lugar": "in/on/at con lugares",
    "preposicion_movimiento": "to/into/onto mal usados",
    "preposicion_dependiente": "la que exige el verbo o adjetivo: 'depend of' -> 'depend on'",
    "orden_palabras": "orden general de la frase incorrecto",
    "orden_adjetivos": "varios adjetivos en mal orden: 'a red big car'",
    "orden_pregunta": "pregunta sin inversion: 'where you are going?' -> 'where are you going?'",
    "orden_negacion": "negacion mal colocada",
    "vocabulario_falso_amigo": "'actually' por 'actualmente', 'assist' por 'asistir'",
    "vocabulario_impreciso": "la palabra existe pero no es la que se quiere decir",
    "vocabulario_colocacion": "combinacion que no se dice asi: 'make a photo' -> 'take a photo'",
    "vocabulario_traduccion_literal": "calco del español que en ingles no significa eso",
    "registro_formalidad": "demasiado formal o informal para la situacion",
    "registro_cortesia": "suena brusco: 'give me' -> 'could you give me'",
    "ortografia": "palabra mal escrita",
    "puntuacion": "puntuacion incorrecta",
    "otro": "ninguna de las anteriores encaja de verdad",
}


def tipo_de_regla(regla: str) -> str:
    """La familia de una regla. 'otro' si no esta en el catalogo.

    Se deduce de aqui y no de lo que diga el modelo: si conocemos la regla,
    conocemos su familia, y es una fuente de inconsistencia menos.
    """
    return REGLAS.get(regla, "otro")


def catalogo_para_prompt() -> str:
    """El catalogo tal y como se le enseña al corrector."""
    lineas = "\n".join(f"- {regla}: {GLOSAS[regla]}" for regla in sorted(REGLAS))
    return (
        'Elige "regla" SOLO de esta lista cerrada. Si ninguna encaja de verdad, '
        'usa "otro" -- nunca te inventes un identificador nuevo.\n'
        "La glosa dice cuando aplica cada una; fijate en la DIRECCION del error "
        "(que falte algo no es lo mismo que que sobre):\n" + lineas
    )
