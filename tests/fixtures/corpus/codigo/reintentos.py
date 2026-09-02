"""Utilidades de reintento con espera exponencial para llamadas inestables."""
import time


def reintentar_con_backoff(funcion, intentos=3, espera_inicial=0.5, factor=2.0):
    """Ejecuta funcion() reintentando si lanza excepcion.

    Espera espera_inicial segundos tras el primer fallo y multiplica la
    espera por factor en cada intento posterior, hasta agotar los intentos
    configurados. Si el ultimo intento tambien falla, se relanza la
    excepcion original para que la llamada quede visible al invocador.
    """
    ultima_excepcion = None
    espera = espera_inicial
    for intento in range(1, intentos + 1):
        try:
            return funcion()
        except Exception as exc:
            ultima_excepcion = exc
            if intento == intentos:
                break
            time.sleep(espera)
            espera *= factor
    raise ultima_excepcion


class ReintentoAgotado(Exception):
    """Se lanza cuando se agotan los intentos configurados sin exito."""
    pass


def con_reintentos(intentos=3, espera_inicial=0.5):
    """Decorador que aplica reintentar_con_backoff a la funcion decorada."""
    def decorador(funcion):
        def envoltorio(*args, **kwargs):
            return reintentar_con_backoff(
                lambda: funcion(*args, **kwargs),
                intentos=intentos,
                espera_inicial=espera_inicial,
            )
        return envoltorio
    return decorador


def es_error_recuperable(excepcion):
    """Indica si una excepcion de red merece reintentarse o es definitiva."""
    nombre = type(excepcion).__name__
    return nombre in {"ConnectionError", "TimeoutError", "TemporaryFailure"}
