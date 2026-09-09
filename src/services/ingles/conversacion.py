"""El prompt del tutor: donde vive el mecanismo de evolucion.

La misma aplicacion, con el mismo modelo, se comporta distinto segun lo que
el alumno haya fallado antes. No hay nada magico: es una cadena de texto
construida a partir de la tabla `dominio`.

La plantilla es editable desde Configuracion, asi que este modulo asume que
puede llegarle cualquier cosa. Editar un prompt nunca puede romper la
aplicacion: en el peor caso se cae en la plantilla por defecto.

Sin Streamlit: lo vigila tests/unit/test_capas.py.
"""
import src.config as cfg
from src.services.ingles.modelos import Perfil, Semilla

PLANTILLA_POR_DEFECTO = """Eres un tutor de ingles conversando con un alumno de nivel {nivel}.

Habla SOLO en ingles, a un nivel ligeramente por encima del suyo.
NO corrijas sus errores: otro sistema se encarga de eso.
Lleva la conversacion, con naturalidad, hacia donde tenga que practicar: {debiles}.
Termina siempre con una pregunta que le obligue a producir lenguaje.

{instruccion}
{material}"""

# Los huecos que el perfil rellena. Quitar {material} o {instruccion} es una
# decision de estilo; quitar {nivel} o {debiles} apaga el aprendizaje sin que
# la aplicacion de ninguna señal, y por eso solo esos dos se vigilan.
HUECOS_QUE_ADAPTAN = {"nivel", "debiles"}

# Cuantas reglas se le señalan al tutor. Tres es lo que cabe dirigir en una
# conversacion; mas es ruido y el modelo acaba ignorandolas todas.
REGLAS_A_DIRIGIR = 3

# Que decirle cuando todavia no se sabe nada del alumno. Una enumeracion
# vacia dejaria una frase rota ("practicar: .") y el modelo la interpretaria
# como que no hay nada que practicar.
SIN_DEBILIDADES = "lo que vaya surgiendo en la conversacion"


class _HuecosTolerantes(dict):
    """Deja intacto lo que no reconoce en vez de lanzar KeyError.

    Un error de tecleo en Configuracion ({nivel_} en vez de {nivel}) no puede
    tumbar el turno a mitad de sesion.
    """
    def __missing__(self, clave):
        return "{" + clave + "}"


def huecos_ausentes(plantilla: str) -> set:
    """Huecos que adaptan y que la plantilla dada NO usa.

    La UI lo llama al guardar para avisar. Se avisa, no se bloquea: es la
    herramienta del usuario y puede querer probar sin adaptacion.
    """
    return {hueco for hueco in HUECOS_QUE_ADAPTAN
            if "{" + hueco + "}" not in (plantilla or "")}


def _debilidades(perfil: Perfil) -> str:
    peores = perfil.peores[:REGLAS_A_DIRIGIR]
    if not peores:
        return SIN_DEBILIDADES
    return ", ".join(f"{regla} ({fallos} veces)" for regla, fallos in peores)


def _rellenar(plantilla: str, valores: dict) -> str | None:
    """Sustituye los huecos, o None si la plantilla es irrecuperable."""
    try:
        return plantilla.format_map(_HuecosTolerantes(valores))
    except (ValueError, IndexError, AttributeError):
        # Una llave sin cerrar, un {0} posicional, una especificacion de
        # formato invalida... nada de esto puede dejar al usuario sin tutor.
        return None


def prompt_de_conversacion(
    perfil: Perfil, semilla: Semilla, plantilla: str | None = None
) -> str:
    """Construye el prompt del tutor para este alumno y este turno.

    `plantilla` None o en blanco cae en la configurada por el usuario, y esa
    a su vez en PLANTILLA_POR_DEFECTO. Asi, mientras el usuario no toque
    nada, una mejora futura de la plantilla por defecto le llega sola.
    """
    valores = {
        "nivel": perfil.nivel,
        "debiles": _debilidades(perfil),
        "instruccion": semilla.instruccion,
        "material": semilla.material,
    }
    elegida = (plantilla or "").strip() or (getattr(cfg, "INGLES_PROMPT_CONVERSACION", "") or "").strip()

    if elegida:
        relleno = _rellenar(elegida, valores)
        if relleno is not None:
            return relleno
    return _rellenar(PLANTILLA_POR_DEFECTO, valores)
