"""Carga de configuracion desde variables de entorno y ficheros locales."""
import json
import os


def cargar_configuracion(ruta_por_defecto="config.json"):
    """Combina variables de entorno con un fichero JSON de configuracion.

    Las variables de entorno tienen prioridad sobre los valores del
    fichero. Si el fichero no existe, se devuelve solo lo que haya en el
    entorno para las claves conocidas.
    """
    configuracion = {}
    if os.path.exists(ruta_por_defecto):
        with open(ruta_por_defecto, encoding="utf-8") as f:
            configuracion = json.load(f)
    for clave in list(configuracion.keys()):
        variable_entorno = clave.upper()
        if variable_entorno in os.environ:
            configuracion[clave] = os.environ[variable_entorno]
    return configuracion


def obtener_valor_requerido(configuracion, clave):
    """Devuelve configuracion[clave] o lanza un error claro si falta."""
    if clave not in configuracion:
        raise KeyError(f"falta la clave de configuracion obligatoria: {clave}")
    return configuracion[clave]


def fusionar_configuraciones(base, sobrescritura):
    """Combina dos diccionarios de configuracion, priorizando sobrescritura."""
    resultado = dict(base)
    resultado.update(sobrescritura)
    return resultado


class ConfiguracionInvalida(Exception):
    """Se lanza cuando la configuracion cargada no pasa las comprobaciones minimas."""
    pass
