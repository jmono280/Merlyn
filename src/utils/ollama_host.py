"""Servidor Ollama activo: local (por defecto) o uno remoto.

`cfg.OLLAMA_HOST_ACTIVO` es None en local -- y entonces todo se comporta
exactamente como antes: las librerias usan su valor por defecto, que lee
`OLLAMA_HOST` o cae en 127.0.0.1:11434 -- o la URL base del servidor remoto.

Sin Streamlit: lo vigila tests/unit/test_capas.py.
"""
from urllib.parse import urlsplit

import ollama

import src.config as cfg

PUERTO_POR_DEFECTO = 11434
# Limite para las consultas cortas (listar, ps, show, descargar). No se aplica
# al chat: un limite total cortaria generaciones largas. Sin limite, un
# servidor apagado dejaria la interfaz colgada esperando.
TIMEOUT_CONSULTA_S = 10


def normalizar_host(texto) -> str | None:
    """'192.168.1.50' -> 'http://192.168.1.50:11434'. None si no es valido.

    Acepta IP o nombre, con o sin esquema y con o sin puerto. Descarta
    cualquier ruta: el formato antiguo de OLLAMA_API_URL era
    '.../api/generate', que no es una direccion base valida para los clientes.
    """
    if not isinstance(texto, str):
        return None
    texto = texto.strip()
    if not texto or any(c.isspace() for c in texto):
        return None
    if "://" not in texto:
        texto = "http://" + texto
    try:
        partes = urlsplit(texto)
        puerto = partes.port or PUERTO_POR_DEFECTO
    except ValueError:
        return None
    if partes.scheme not in ("http", "https") or not partes.hostname:
        return None
    host = f"[{partes.hostname}]" if ":" in partes.hostname else partes.hostname
    return f"{partes.scheme}://{host}:{puerto}"


def host_activo() -> str | None:
    """URL base del servidor remoto, o None si se usa el local."""
    return cfg.OLLAMA_HOST_ACTIVO or None


def api():
    """Objeto con ps/show/list/generate hacia el servidor activo.

    En local devuelve el propio modulo `ollama`, igual que antes de existir
    el modo remoto; en remoto, un Client con limite de tiempo.
    """
    host = host_activo()
    if host is None:
        return ollama
    return ollama.Client(host=host, timeout=TIMEOUT_CONSULTA_S)


def probar_conexion(host: str) -> tuple[bool, str]:
    """(ok, detalle) tras pedirle la lista de modelos a `host`. Nunca propaga."""
    try:
        respuesta = ollama.Client(host=host, timeout=TIMEOUT_CONSULTA_S).list()
        n = len(getattr(respuesta, "models", None) or [])
        return True, f"Conectado: {n} modelo(s) disponibles."
    except Exception as e:  # noqa: BLE001 -- probar no puede tumbar la interfaz
        return False, f"No se pudo conectar a {host}: {type(e).__name__}"
