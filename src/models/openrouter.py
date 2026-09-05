"""Catalogo en vivo de modelos de OpenRouter.

Hermano de src/models/capacidades.py: alli se filtra por la capacidad
'tools' que Ollama declara sobre modelos locales; aqui se filtra por el
mismo criterio ("tools" en supported_parameters) pero sobre el catalogo
publico de OpenRouter (https://openrouter.ai/api/v1/models). Ese endpoint
no requiere autenticacion: nunca se le manda OPENROUTER_API_KEY.

Sin Streamlit a proposito. La guia de Streamlit del proyecto recomienda
@st.cache_data(ttl=...) para cargas caras, pero esa decoracion vive en la
capa de app y engancharia este modulo al framework. Este modulo debe
poder importarse y probarse sin arrancar la UI, y servir a cualquier
llamador (la vista, un futuro CLI, los tests), asi que el cache con TTL
se implementa aqui a mano, en Python puro.
"""
import time
from typing import NamedTuple

import requests

_URL_MODELOS = "https://openrouter.ai/api/v1/models"
_TIMEOUT_SEGUNDOS = 10
# 10 minutos: Streamlit vuelve a ejecutar el script entero en cada
# interaccion del usuario (un clic, un cambio de radio), asi que sin
# cache el desplegable de modelos golpearia la red en cada rerun.
_CACHE_TTL_SEGUNDOS = 600

_cache = {"catalogo_crudo": None, "expira_en": 0.0}


class ResultadoCatalogo(NamedTuple):
    """modelos: ids de OpenRouter, ya filtrados si se pidio.

    en_vivo: True si `modelos` viene del catalogo real (recien pedido o
    servido desde el cache); False si la peticion fallo, expiro por
    timeout o vino con una forma inesperada. Existe para que quien llama
    pueda distinguir "esto es lo que hay ahora mismo" de "no se pudo
    preguntar, esto es un resultado vacio" -- el mismo problema que
    resuelve el None de recursos.modelos_cargados(), aqui resuelto con un
    booleano explicito porque el resultado real nunca es None, solo puede
    estar vacio de dos maneras distintas.
    """
    modelos: list
    en_vivo: bool


def limpiar_cache() -> None:
    """Vacia el cache. Lo usan los tests para que un caso no contamine
    al siguiente; produccion no necesita llamarlo nunca."""
    _cache["catalogo_crudo"] = None
    _cache["expira_en"] = 0.0


def _pedir_catalogo_crudo() -> list | None:
    """Un GET al catalogo publico. Devuelve la lista cruda de entradas
    ('data') o None si la peticion fallo (red, timeout, HTTP de error) o
    si la respuesta no tiene la forma esperada. Nunca propaga la
    excepcion ni devuelve [] cuando en realidad no se supo nada: [] y
    None significan cosas distintas para quien llama, igual que en
    src/utils/recursos.py.
    """
    try:
        respuesta = requests.get(_URL_MODELOS, timeout=_TIMEOUT_SEGUNDOS)
        respuesta.raise_for_status()
        cuerpo = respuesta.json()
    except Exception:
        return None

    if not isinstance(cuerpo, dict):
        return None
    datos = cuerpo.get("data")
    if not isinstance(datos, list):
        # Falta 'data' o no es una lista: forma inesperada de la
        # respuesta, no "catalogo vacio verificado".
        return None
    return datos


def _a_numero(valor) -> float | None:
    """Convierte a float si `valor` es un numero de verdad; None si no.

    El catalogo de OpenRouter manda los precios como texto (p.ej.
    "0.0000002"), no como float, asi que hay que parsear la cadena en vez
    de comparar tipos directamente. Pero bool es subclase de int en
    Python (isinstance(False, int) es True, y False == 0): si se dejara
    pasar, un pricing malformado como {"prompt": False} colaria un
    "gratis" falso. Se excluye a proposito antes de aceptar int/float.
    """
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)):
        return float(valor)
    if isinstance(valor, str):
        try:
            return float(valor)
        except ValueError:
            return None
    return None


def _es_gratis(entrada: dict) -> bool:
    """True solo si el precio declarado es exactamente cero en ambos
    lados (prompt y completion).

    Se decide por el campo 'pricing', no por el sufijo ':free' del id: la
    medicion contra el catalogo real (ver test_openrouter.py) encontro 19
    ids con ese sufijo y 22 modelos con precio realmente cero -- el
    sufijo no es fiable, ni para incluir de mas ni de menos.

    Falla cerrado: 'pricing' ausente, no es un diccionario, le faltan las
    claves, algun valor es None o no se puede convertir a numero, o es
    negativo -- ninguno de esos casos cuenta como gratis. El riesgo es
    cobrar por algo que la UI presento como gratuito, asi que un precio
    desconocido o con forma rara nunca debe pasar el filtro.
    """
    pricing = entrada.get("pricing")
    if not isinstance(pricing, dict):
        return False
    prompt = _a_numero(pricing.get("prompt"))
    completion = _a_numero(pricing.get("completion"))
    if prompt is None or completion is None:
        return False
    return prompt == 0 and completion == 0


def _extraer_ids(datos: list, solo_con_tools: bool, solo_gratis: bool = False) -> list:
    """De cada entrada cruda, su id -- y si se pide, solo las que
    declaran 'tools' en supported_parameters y/o son gratis segun
    'pricing'. Una entrada malformada (no es un diccionario, no tiene id,
    o supported_parameters no es una coleccion) se descarta en vez de
    romper el resto del listado. Los dos filtros se combinan: con ambos
    activos solo pasan los modelos que cumplen los dos a la vez."""
    ids = []
    for entrada in datos:
        if not isinstance(entrada, dict):
            continue
        id_modelo = entrada.get("id")
        if not isinstance(id_modelo, str) or not id_modelo:
            continue
        if solo_con_tools:
            parametros = entrada.get("supported_parameters")
            # Igual que en capacidades.declara_tools: solo una coleccion
            # de verdad cuenta. Una cadena "tools" no es ["tools"]; "in"
            # sobre un str buscaria subcadena, no elemento, y dejaria
            # pasar valores malformados como "sin-tools".
            if not isinstance(parametros, (list, tuple, set)):
                continue
            if "tools" not in parametros:
                continue
        if solo_gratis and not _es_gratis(entrada):
            continue
        ids.append(id_modelo)
    return ids


def _catalogo_desde_cache() -> list | None:
    """Catalogo crudo si el cache sigue vivo; None si expiro o esta vacio."""
    if _cache["catalogo_crudo"] is None:
        return None
    if time.monotonic() >= _cache["expira_en"]:
        return None
    return _cache["catalogo_crudo"]


def obtener_modelos(solo_con_tools: bool = False, solo_gratis: bool = False) -> ResultadoCatalogo:
    """Ids del catalogo de OpenRouter, filtrados por 'tools' y/o 'gratis'
    si se pide. Los dos filtros se combinan: con ambos activos, solo
    quedan los modelos que cumplen los dos a la vez.

    El catalogo crudo (sin filtrar) es lo que se cachea; el filtro se
    aplica siempre sobre esa copia, para que llamar con distintas
    combinaciones de solo_con_tools/solo_gratis dentro del mismo TTL no
    dependa de con que valores se lleno el cache la primera vez.
    """
    datos = _catalogo_desde_cache()
    if datos is None:
        datos = _pedir_catalogo_crudo()
        if datos is None:
            return ResultadoCatalogo(modelos=[], en_vivo=False)
        _cache["catalogo_crudo"] = datos
        _cache["expira_en"] = time.monotonic() + _CACHE_TTL_SEGUNDOS

    return ResultadoCatalogo(
        modelos=_extraer_ids(datos, solo_con_tools, solo_gratis), en_vivo=True
    )
