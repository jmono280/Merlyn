import os
import sys
import subprocess
from langchain_core.tools import tool
import src.config as cfg


def run_python_sandboxed(code: str) -> str:
    """Ejecuta código Python en un subproceso con un entorno restringido (sin
    heredar variables de entorno con credenciales — ver Riesgo 1 del plan del
    agente). Debe llamarse SOLO tras confirmación explícita del usuario en la
    UI, nunca automáticamente dentro del loop del agente."""
    safe_env = {"PATH": os.environ.get("PATH", "")}
    try:
        result = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            timeout=cfg.AGENT_TOOL_TIMEOUT,
            env=safe_env,
        )
        output = (result.stdout or "") + (("\nSTDERR:\n" + result.stderr) if result.stderr else "")
        output = output[: cfg.AGENT_MAX_OUTPUT_CHARS]
        return output or "(sin salida)"
    except subprocess.TimeoutExpired:
        return f"Error: la ejecución superó el timeout de {cfg.AGENT_TOOL_TIMEOUT}s."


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
        de confirmación."""
        return (
            "Código recibido y pendiente de confirmación manual del usuario. "
            "Todavía NO se ha ejecutado. Informa al usuario que debe confirmar "
            "la ejecución desde la interfaz antes de tener un resultado."
        )
    return propose_python_code
