"""Capacidades que un modelo de Ollama declara.

Solo consulta metadatos: no carga el modelo ni genera texto, asi que es barato
y se puede llamar al pintar un desplegable.

IMPORTANTE: declarar la capacidad NO garantiza que funcione. Verificado en este
proyecto contra el entorno real: `qwen2.5-coder:7b` declara
`['completion', 'tools', 'insert']` y aun asi devuelve el tool_call como texto
JSON plano en vez de emitirlo estructurado, mientras que `llama3.2` declara
`['completion', 'tools']` y si lo emite. Este filtro descarta lo imposible; lo
que de verdad funciona lo comprueba la sonda de `src/services/sonda.py`.
"""
import ollama

from src.utils.ollama_host import api


def declara_tools(modelo: str) -> bool:
    """True si el modelo declara la capacidad 'tools'.

    Falla cerrado: si Ollama no responde o el modelo no existe, se considera
    que no la declara. Es preferible ocultar un modelo valido a ofrecer uno
    que no puede usar herramientas.
    """
    try:
        info = api().show(modelo)
        capacidades_declaradas = getattr(info, "capabilities", None)
        # Una cadena no es una lista de capacidades aunque contenga la palabra
        # "tools": "in" sobre un str busca subcadena, no elemento, y dejaria
        # pasar valores como "sin-tools". Solo una coleccion de verdad cuenta.
        if not isinstance(capacidades_declaradas, (list, tuple, set)):
            return False
        return "tools" in capacidades_declaradas
    except Exception:
        return False


def filtrar_por_tools(modelos: list) -> list:
    """Conserva, en el mismo orden, solo los modelos que declaran 'tools'."""
    return [m for m in modelos if declara_tools(m)]
