"""RAM disponible y modelos cargados en Ollama.

Funciones puras de datos, sin Streamlit: viven en utils y no en la vista para
poder probarse sin arrancar la UI (ver Feature 1 del visor de RAM). Nacen de
un incidente real: Ollama mantuvo dos modelos cargados a la vez (2.6 GB +
5.6 GB en una maquina de 14 GB), el sistema empezo a hacer swap y la
inferencia se volvio inutilizable. Un numero de RAM libre no lo hubiera
evitado; ver que modelos estan cargados si.
"""
import ollama
import psutil

from src.utils.ollama_host import api

_BYTES_POR_GB = 1024 ** 3


def memoria_sistema() -> tuple[float, float]:
    """Devuelve (disponible_gb, total_gb) segun psutil.virtual_memory()."""
    vm = psutil.virtual_memory()
    return vm.available / _BYTES_POR_GB, vm.total / _BYTES_POR_GB


def modelos_cargados() -> list[tuple[str, float]] | None:
    """Devuelve [(nombre, tamano_gb), ...] de los modelos que Ollama tiene
    cargados en memoria ahora mismo (ollama.ps()).

    Falla cerrado ante cualquier excepcion (Ollama caido, no instalado,
    error de red): devuelve None, NUNCA propaga. None y [] significan cosas
    distintas para quien lee el resultado: [] es "se pregunto a Ollama y no
    hay ningun modelo cargado"; None es "no se pudo preguntar". Confundirlas
    dejaria a la UI afirmando "sin modelos cargados" cuando en realidad no se
    sabe si hay alguno.
    """
    try:
        respuesta = api().ps()
        modelos = getattr(respuesta, "models", None)
        if modelos is None:
            # Falta el atributo 'models': forma inesperada de la respuesta,
            # no "cero modelos". Sin el no hay como saber si hay algo
            # cargado o no, asi que cae del lado del desconocido (None), no
            # del hecho verificado ([]).
            return None
        resultado = []
        for modelo in modelos:
            nombre = getattr(modelo, "model", None) or getattr(modelo, "name", None) or "?"
            tamano_bytes = getattr(modelo, "size", None) or 0
            resultado.append((nombre, tamano_bytes / _BYTES_POR_GB))
        return resultado
    except Exception:
        # Cualquier otra forma inesperada (p.ej. 'models' no iterable)
        # tambien es un desconocido, no una lista vacia verificada.
        return None


def descargar_modelo(proveedor: str, nombre: str | None) -> bool:
    """Pide a Ollama que saque de RAM `nombre` ahora mismo (keep_alive=0).

    Con Ollama el modelo vive en el servidor, no en este proceso: soltar el
    cliente de LangChain no lo libera, y seguiria ocupando RAM hasta que
    expire su keep_alive (medido el 2026-11-27: 2.9 GB que no se liberaban).
    Solo descarga el modelo indicado -- el que Merlyn cargo --, no los
    demas que Ollama tenga cargados para otras aplicaciones.

    Devuelve True si Ollama acepto la peticion, False si no habia nada que
    pedirle (otro proveedor, sin nombre) o si fallo. Nunca propaga: un
    Ollama caido no debe romper el boton de descargar.
    """
    if proveedor != "ollama" or not nombre:
        return False
    try:
        api().generate(model=nombre, prompt="", keep_alive=0)
        return True
    except Exception:
        return False
