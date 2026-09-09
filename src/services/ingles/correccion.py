"""El corrector: convierte lo que responde el modelo en datos utilizables.

Todo este modulo existe por una razon: el modelo puede devolver cualquier
cosa. Un modelo grande acierta casi siempre, pero "casi siempre" a lo largo
de meses son varios turnos rotos, y ninguno puede tumbar la conversacion ni
meter basura en el perfil. De ahi que el parseo sea deliberadamente
desconfiado y que la funcion no lance nunca: avisa.

Sin Streamlit: lo vigila tests/unit/test_capas.py.
"""
from typing import Callable

import json

import src.config as cfg
from src.services.ingles.modelos import NIVELES, TIPOS, Correccion, Error
from src.services.ingles.taxonomia import REGLAS, catalogo_para_prompt, tipo_de_regla

# Este prompt lleva el ejemplo de JSON dentro, con sus llaves. NUNCA debe
# pasar por .format() ni convertirse en una f-string: lanzaria KeyError. La
# frase del alumno se concatena al final, no se interpola. Tiene test propio
# porque es justo el tipo de cosa que alguien "arregla" sin querer.
PROMPT_CORRECTOR = """Eres un corrector de ingles. Devuelve SOLO un objeto JSON, sin texto alrededor:

{"texto_corregido": "...",
 "errores": [{"regla": "<identificador_snake_case>",
              "tipo": "gramatica|vocabulario|preposicion|orden|registro",
              "original": "...", "correccion": "...",
              "explicacion": "<en español, una frase>",
              "confianza": 0.0-1.0}],
 "nivel_estimado": "A1|A2|B1|B2|C1|C2",
 "fortalezas": ["...", "..."],
 "mejora": "..."}

Reglas:
- Corrige SOLO errores importantes: los que dificultan el significado.
- Si la frase es correcta, "errores" va vacio. NO inventes errores para
  parecer util.
- confianza < 0.7 para diferencias de estilo o registro, no de correccion.
- Exactamente 2 fortalezas y 1 area de mejora.

__CATALOGO__

Frase del alumno:
"""

# Se sustituye, no se interpola: el prompt lleva llaves de JSON y .format()
# lanzaria KeyError. Ver test_el_prompt_del_corrector_nunca_pasa_por_format.
PROMPT_CORRECTOR = PROMPT_CORRECTOR.replace("__CATALOGO__", catalogo_para_prompt())


def extraer_objeto_json(texto: str) -> str | None:
    """El primer objeto JSON balanceado que aparezca en el texto.

    Hace falta porque el modelo envuelve la respuesta en bloques de codigo o
    la rodea de cortesias ("Claro, aqui tienes..."). El escaneo distingue las
    llaves que van dentro de una cadena: sin eso, una explicacion que mencione
    {sujeto} truncaria el objeto por la mitad.
    """
    inicio = texto.find("{")
    if inicio == -1:
        return None

    profundidad = 0
    en_cadena = False
    escapado = False
    for posicion in range(inicio, len(texto)):
        caracter = texto[posicion]
        if en_cadena:
            if escapado:
                escapado = False
            elif caracter == "\\":
                escapado = True
            elif caracter == '"':
                en_cadena = False
            continue
        if caracter == '"':
            en_cadena = True
        elif caracter == "{":
            profundidad += 1
        elif caracter == "}":
            profundidad -= 1
            if profundidad == 0:
                return texto[inicio:posicion + 1]
    return None


def _confianza_valida(valor) -> bool:
    """True es un int en Python: sin comprobar bool explicitamente colaria
    como confianza 1.0, es decir, como la maxima certeza posible."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return False
    return 0.0 <= float(valor) <= 1.0


def _cadena(fuente: dict, clave: str) -> str:
    valor = fuente.get(clave)
    return valor if isinstance(valor, str) else ""


def _a_error(bruto) -> Error | None:
    """Un elemento de la lista, o None si no se puede usar."""
    if not isinstance(bruto, dict):
        return None
    regla = _cadena(bruto, "regla").strip()
    if not regla:
        # Sin regla no se puede contar ni agrupar: no sirve para nada.
        return None
    if not _confianza_valida(bruto.get("confianza")):
        return None
    # El catalogo es cerrado (taxonomia.py) porque medido contra modelos
    # reales, pedir el identificador en abierto da cuatro nombres distintos
    # para el mismo fallo, y entonces no hay nada que contar.
    canonica = regla in REGLAS
    tipo_modelo = _cadena(bruto, "tipo").strip().lower()
    return Error(
        regla=regla if canonica else "otro",
        # Si la regla es del catalogo, su familia se sabe: una fuente de
        # inconsistencia menos que fiarla al modelo. Si no lo es, se acepta
        # la del modelo mientras sea valida.
        tipo=(tipo_de_regla(regla) if canonica
              else (tipo_modelo if tipo_modelo in TIPOS else "otro")),
        regla_cruda="" if canonica else regla,
        original=_cadena(bruto, "original"),
        correccion=_cadena(bruto, "correccion"),
        explicacion=_cadena(bruto, "explicacion"),
        confianza=float(bruto["confianza"]),
    )


def _tupla_de_cadenas(valor) -> tuple[str, ...]:
    if not isinstance(valor, list):
        return ()
    return tuple(v for v in valor if isinstance(v, str))


def interpretar(respuesta: str, texto_alumno: str) -> tuple[Correccion | None, str]:
    """Convierte la respuesta cruda en una Correccion, o explica por que no.

    Devuelve None solo cuando la respuesta es inservible: no hay JSON, o no
    trae la lista de errores. Un error suelto malformado se descarta y el
    resto del turno se salva.
    """
    crudo = extraer_objeto_json(respuesta)
    if crudo is None:
        return None, "El corrector no devolvio ningun objeto JSON."
    try:
        datos = json.loads(crudo)
    except ValueError as e:
        return None, f"El corrector devolvio un JSON no parseable: {e}"
    if not isinstance(datos, dict):
        return None, "El corrector no devolvio un objeto."

    brutos = datos.get("errores")
    if not isinstance(brutos, list):
        return None, "El corrector no devolvio la lista 'errores'."

    errores = []
    descartados = 0
    for bruto in brutos:
        error = _a_error(bruto)
        if error is None:
            descartados += 1
        else:
            errores.append(error)

    nivel = _cadena(datos, "nivel_estimado").strip().upper()
    correccion = Correccion(
        # Sin texto corregido no hay nada que enseñar, pero el turno sigue
        # siendo util: se devuelve el del alumno tal cual.
        texto_corregido=_cadena(datos, "texto_corregido") or texto_alumno,
        errores=tuple(errores),
        # Un nivel inventado se ignora en vez de colarse: mediana_de_niveles
        # ya descarta lo que no reconoce, asi que "" fluye sin contaminar.
        nivel_estimado=nivel if nivel in NIVELES else "",
        fortalezas=_tupla_de_cadenas(datos.get("fortalezas")),
        mejora=_cadena(datos, "mejora"),
    )
    aviso = (
        f"Se descartaron {descartados} error(es) malformados del corrector."
        if descartados else ""
    )
    return correccion, aviso


def _llamar_por_defecto(prompt: str) -> str:
    from src.services.llm_service import build_chat_model

    modelo = build_chat_model("openrouter", cfg.INGLES_MODELO_CORRECTOR, temperature=0)
    return modelo.invoke(prompt).content


def corregir(
    texto: str, llamar: Callable[[str], str] | None = None
) -> tuple[Correccion | None, str]:
    """Corrige una frase del alumno. Devuelve (correccion, aviso).

    Nunca lanza: si el modelo falla o responde cualquier cosa, se devuelve
    None con la explicacion, y la conversacion continua. Un turno sin
    correccion es una molestia; una excepcion es perder la sesion.
    """
    llamar = llamar or _llamar_por_defecto
    try:
        respuesta = llamar(PROMPT_CORRECTOR + texto)
    except Exception as e:  # noqa: BLE001 -- ver docstring
        return None, f"No se pudo consultar al corrector: {e}"
    return interpretar(respuesta or "", texto)
