"""Modo texto pegado: validar antes de gastar una llamada.

Traer un correo o un README propio y recibir la correccion, sin que la
conversacion se ponga en marcha. La parte que apaga la charla vive en
sesion.procesar_turno(con_tutor=False); aqui solo esta la comprobacion
previa, que es pura y por tanto facil de probar.

Sin Streamlit: lo vigila tests/unit/test_capas.py.
"""
import src.config as cfg

# Se lee al importar para que los tests puedan compararlo sin tocar config.
MAX_CARACTERES_POR_DEFECTO = cfg.INGLES_MAX_CARACTERES


def validar_texto(texto: str | None, max_caracteres: int | None = None) -> str:
    """Que impide corregir este texto, o cadena vacia si no hay nada.

    Se comprueba antes de llamar al corrector: cobrar por corregir la nada, o
    corregir medio texto en silencio, son dos formas distintas de malgastar
    el dinero y la confianza del alumno.
    """
    if max_caracteres is None:
        max_caracteres = cfg.INGLES_MAX_CARACTERES
    texto = (texto or "").strip()
    if not texto:
        return "Escribe o pega algo antes de corregir."
    sobran = len(texto) - max_caracteres
    if sobran > 0:
        return (
            f"El texto tiene {len(texto)} caracteres y el límite son "
            f"{max_caracteres}: sobran {sobran}. Córtalo en partes — no se "
            "recorta solo, porque corregir media redacción te haría creer que "
            "la otra mitad estaba bien."
        )
    return ""
