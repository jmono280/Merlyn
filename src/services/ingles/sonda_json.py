"""Sonda de JSON: comprobar antes de empezar, no a mitad de sesion.

Mismo espiritu que src/services/sonda.py con el tool-calling del agente. Un
modelo puede prometer que devuelve JSON y no hacerlo, o hacerlo con un
esquema que no es el que se necesita. Descubrirlo en el turno 12 de una
conversacion es caro; descubrirlo al cargar, no.

La sonda no es una prueba sintetica: hace una correccion de verdad, con el
mismo prompt y el mismo parseo que usara la aplicacion. Si pasa aqui, ha
pasado exactamente el camino real.

Sin Streamlit: lo vigila tests/unit/test_capas.py.
"""
import threading
import time
from dataclasses import dataclass
from typing import Callable

import src.config as cfg
from src.services.ingles.correccion import corregir

# Una frase con un fallo obvio y uno solo. Si el modelo devuelve cero errores
# aqui, o no entendio el encargo o no esta corrigiendo.
FRASE_DE_PRUEBA = "I go to the store yesterday."


@dataclass(frozen=True)
class ResultadoSondaJson:
    """`se_ejecuto` distingue las dos causas de soporta=False que el resto del
    dataclass no separa: True si el modelo respondio (y simplemente no
    devolvio el esquema), False si no se llego a hacer la comprobacion --
    excepcion de red, timeout, clave mal configurada. Presentar el segundo
    caso como "este modelo no vale" es acusarlo de algo que no se ha medido.
    Es la misma leccion que ResultadoSonda del agente."""
    soporta: bool
    detalle: str
    segundos: float
    se_ejecuto: bool


def probar_json(
    model_name: str,
    llamar: Callable[[str], str] | None = None,
    timeout: float | None = None,
) -> ResultadoSondaJson:
    """Pide una correccion real y comprueba que vuelve utilizable.

    Es una heuristica de una sola llamada, no una garantia: que pase
    demuestra que el modelo PUEDE devolver el esquema ante una frase simple,
    no que lo haga siempre.

    El plazo acota cuanto tarda ESTA FUNCION en devolver el control, no la
    peticion en si: Python no puede matar un hilo en marcha, asi que si se
    agota, la llamada puede seguir viva en segundo plano sin que nadie lea su
    resultado. El hilo se lanza como daemon para que al menos no impida salir
    al proceso. Mismo compromiso que sonda.py, y por el mismo motivo.
    """
    if timeout is None:
        timeout = cfg.AGENT_TOOL_TIMEOUT
    inicio = time.time()
    caja: dict = {}

    def _llamar():
        try:
            caja["resultado"] = corregir(FRASE_DE_PRUEBA, llamar)
        except Exception as e:  # noqa: BLE001 -- se reporta via caja, no se pierde
            caja["excepcion"] = e

    hilo = threading.Thread(target=_llamar, daemon=True)
    hilo.start()
    hilo.join(timeout=timeout)

    if hilo.is_alive():
        return ResultadoSondaJson(
            soporta=False,
            detalle=(
                f"La sonda no respondio dentro de los {timeout}s de plazo. "
                "La peticion podria seguir en marcha en segundo plano (no se "
                "puede cancelar un hilo ya lanzado), pero ya no se espera mas."
            ),
            segundos=time.time() - inicio,
            se_ejecuto=False,
        )

    if "excepcion" in caja:
        e = caja["excepcion"]
        return ResultadoSondaJson(
            soporta=False,
            detalle=f"La sonda no pudo ejecutarse: {type(e).__name__}: {e}",
            segundos=time.time() - inicio,
            se_ejecuto=False,
        )

    correccion, aviso = caja["resultado"]
    segundos = time.time() - inicio

    if correccion is None:
        # corregir() ya distingue "no pude preguntar" de "respondio mal": si
        # el aviso viene de la llamada, no se ha medido nada del modelo.
        no_se_pudo = aviso.startswith("No se pudo consultar")
        return ResultadoSondaJson(
            soporta=False,
            detalle=aviso,
            segundos=segundos,
            se_ejecuto=not no_se_pudo,
        )

    return ResultadoSondaJson(
        soporta=True,
        detalle=(
            f"{model_name} devolvio el esquema esperado: "
            f"{len(correccion.errores)} error(es), nivel "
            f"{correccion.nivel_estimado or 'sin determinar'}."
        ),
        segundos=segundos,
        se_ejecuto=True,
    )
