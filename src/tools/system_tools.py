import os
import sys
import subprocess
import datetime
from pathlib import Path
from langchain_core.tools import tool
import src.config as cfg

# Directorio base para las carpetas de ejecucion (Feature 2). Fuera del
# repositorio a proposito: si el codigo propuesto hace `rm -rf .`, no debe
# poder llevarse el proyecto por delante. Es un atributo de modulo (no una
# constante embebida en la funcion) para poder parchearlo desde los tests
# sin tocar el HOME real (mismo patron que capacidades.ollama).
BASE_EJECUCIONES = Path.home() / ".merlyn" / "ejecuciones"


def _marca_de_tiempo() -> str:
    """Aislado en su propia funcion para poder fijarlo desde los tests y asi
    poder comprobar que dos ejecuciones seguidas no comparten directorio."""
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def _nuevo_directorio_ejecucion() -> Path:
    """Crea (si hace falta) y devuelve un directorio nuevo para esta
    ejecucion, bajo BASE_EJECUCIONES."""
    directorio = BASE_EJECUCIONES / _marca_de_tiempo()
    directorio.mkdir(parents=True, exist_ok=True)
    return directorio


def run_python_sandboxed(code: str) -> tuple[str, Path]:
    """Ejecuta codigo Python en un subproceso con un entorno restringido (sin
    heredar variables de entorno con credenciales -- ver Riesgo 1 del plan
    del agente) y con el directorio de trabajo (`cwd`) fijado a una carpeta
    nueva y vacia en `~/.merlyn/ejecuciones/`, fuera del repositorio. Esto
    reduce el radio de dano accidental (el codigo no puede pisar los
    archivos del proyecto sin querer) pero NO es una sandbox: el proceso
    sigue corriendo con los permisos del usuario y puede escribir en
    cualquier ruta absoluta si el codigo se lo propone.

    Debe llamarse SOLO tras confirmacion explicita del usuario en la UI,
    nunca automaticamente dentro del loop del agente.

    Devuelve (salida, directorio): `directorio` es la carpeta donde corrio
    el codigo, para que la UI pueda indicar donde quedaron los archivos que
    haya generado.
    """
    safe_env = {"PATH": os.environ.get("PATH", "")}
    directorio = _nuevo_directorio_ejecucion()
    try:
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=cfg.AGENT_TOOL_TIMEOUT,
            env=safe_env,
            cwd=directorio,
        )
        output = (result.stdout or "") + (("\nSTDERR:\n" + result.stderr) if result.stderr else "")
        output = output[: cfg.AGENT_MAX_OUTPUT_CHARS]
        return output or "(sin salida)", directorio
    except subprocess.TimeoutExpired:
        return f"Error: la ejecución superó el timeout de {cfg.AGENT_TOOL_TIMEOUT}s.", directorio


def build_propose_code_tool():
    """Tool que el agente puede invocar para PROPONER código Python dentro del
    loop de LangGraph. No ejecuta nada — solo deja constancia de la propuesta
    para que la UI (main.py) pida confirmación manual y, si se aprueba, corra
    run_python_sandboxed por fuera del grafo. Así la ejecución real nunca
    ocurre automáticamente dentro del loop del agente (Riesgo 2 del plan)."""
    @tool
    def propose_python_code(code: str) -> str:
        """Propón código Python para resolver la tarea. NO se ejecuta
        automáticamente: el usuario debe confirmarlo manualmente en la
        interfaz antes de correr. No afirmes haber ejecutado el código ni
        muestres resultados inventados — solo indica que queda pendiente
        de confirmación.

        Si se confirma, el codigo corre con el directorio de trabajo fijado
        a una carpeta nueva y vacia, distinta en cada ejecucion y fuera del
        repositorio del usuario: cualquier archivo que el codigo escriba con
        una ruta relativa (por ejemplo `open("salida.csv", "w")`) aparecera
        ahi, no en el directorio desde el que se lanzo la aplicacion. La UI
        muestra esa ruta despues de ejecutar. Esto no es una sandbox: el
        codigo puede leer o escribir cualquier ruta absoluta a la que el
        usuario tenga acceso."""
        return (
            "Código recibido y pendiente de confirmación manual del usuario. "
            "Todavía NO se ha ejecutado. Informa al usuario que debe confirmar "
            "la ejecución desde la interfaz antes de tener un resultado."
        )
    return propose_python_code
