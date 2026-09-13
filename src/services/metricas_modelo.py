"""Metricas de velocidad de una llamada, sean cuales sean el proveedor y el modelo.

Medido el 2026-09-13 contra los tres proveedores del proyecto:

- **Ollama** las da nativas y completas en `response_metadata`, en
  nanosegundos, y **sobreviven al streaming**: llegan en el penultimo trozo.
  Son tiempos de la inferencia real, sin red ni cola.
- **OpenRouter** no da tiempos, pero si el coste real de la llamada. La
  velocidad solo se puede estimar desde el cliente, e incluye la red.
- **HuggingFace / LlamaCpp** no dan nada: quedan los tokens y el reloj.

Regla que gobierna el modulo: **None significa "aqui no hay dato"**, nunca
0.0. Un cero dice "tardo cero" o "carga instantanea" y, metido en una
mediana, entierra el dato real del modelo. Ver
test_una_carga_casi_nula_significa_que_ya_estaba_en_ram.

Y una segunda regla: **medir no puede tumbar una conversacion**. Ante
cualquier cosa rara, se devuelve None y se sigue.

Sin Streamlit: lo vigila tests/unit/test_capas.py.
"""
import time
from dataclasses import dataclass

NANOS = 1e9

# Por debajo de esto, load_duration no es una carga: es que el modelo ya
# estaba en RAM. Ollama devuelve unos pocos microsegundos en ese caso.
UMBRAL_CARGA_REAL_S = 0.05


@dataclass(frozen=True)
class MetricasLlamada:
    """Lo que costo una llamada, en tiempo y en dinero.

    `medido_en_cliente` distingue los tiempos de inferencia pura (Ollama) de
    los medidos con el reloj de este proceso, que incluyen red y cola. Sin
    esa marca, comparar un modelo local con uno remoto en la misma columna
    seria comparar cosas distintas sin decirlo.
    """
    proveedor: str
    modelo: str
    total_s: float | None
    carga_s: float | None
    prompt_tokens: int | None
    prompt_tok_s: float | None
    gen_tokens: int | None
    gen_tok_s: float | None
    coste: float | None
    medido_en_cliente: bool
    timestamp: float


def _numero(valor):
    """El valor si es un numero de verdad, None si no. bool no cuenta."""
    if isinstance(valor, bool) or not isinstance(valor, (int, float)):
        return None
    return valor


def _tasa(tokens, segundos):
    """tokens/s, o None si falta algo o el tiempo es cero.

    None y no 0.0: una duracion de cero (respuesta cortisima, cache) no
    significa velocidad nula, significa que no se puede saber.
    """
    tokens = _numero(tokens)
    segundos = _numero(segundos)
    if not tokens or not segundos or segundos <= 0:
        return None
    return tokens / segundos


def _de_ollama(meta: dict):
    """Las seis metricas nativas, o None si esta respuesta no las trae."""
    total_ns = _numero(meta.get("total_duration"))
    if total_ns is None:
        return None

    carga_s = (_numero(meta.get("load_duration")) or 0) / NANOS
    prompt_tokens = _numero(meta.get("prompt_eval_count"))
    gen_tokens = _numero(meta.get("eval_count"))
    return {
        "total_s": total_ns / NANOS,
        # Una carga por debajo del umbral no es una carga: el modelo ya
        # estaba en RAM. Guardarla como 0.0 hundiria la mediana de la
        # columna y enterraria la carga real del modelo.
        "carga_s": carga_s if carga_s >= UMBRAL_CARGA_REAL_S else None,
        "prompt_tokens": prompt_tokens,
        "prompt_tok_s": _tasa(prompt_tokens,
                              (_numero(meta.get("prompt_eval_duration")) or 0) / NANOS),
        "gen_tokens": gen_tokens,
        "gen_tok_s": _tasa(gen_tokens,
                           (_numero(meta.get("eval_duration")) or 0) / NANOS),
        "medido_en_cliente": False,
    }


def _tokens_de_uso(respuesta, meta: dict):
    """(prompt, generados) de donde se pueda: usage_metadata o token_usage."""
    uso = getattr(respuesta, "usage_metadata", None)
    if isinstance(uso, dict):
        entrada = _numero(uso.get("input_tokens"))
        salida = _numero(uso.get("output_tokens"))
        if entrada is not None or salida is not None:
            return entrada, salida
    bruto = meta.get("token_usage")
    if isinstance(bruto, dict):
        return _numero(bruto.get("prompt_tokens")), _numero(bruto.get("completion_tokens"))
    return None, None


def _coste(meta: dict):
    bruto = meta.get("token_usage")
    return _numero(bruto.get("cost")) if isinstance(bruto, dict) else None


def extraer(respuesta, proveedor: str, modelo: str,
            segundos_cliente: float | None = None) -> MetricasLlamada | None:
    """Metricas de una respuesta, o None si no hay nada aprovechable.

    `segundos_cliente` es el reloj de este proceso alrededor de la llamada.
    Ollama lo ignora porque sus tiempos son mejores; el resto lo necesita.

    Devuelve None -- y no una fila de ceros -- cuando no hay dato: registrar
    ceros contaminaria las medianas de la comparacion.
    """
    try:
        meta = getattr(respuesta, "response_metadata", None)
        if not isinstance(meta, dict):
            meta = {}

        campos = _de_ollama(meta)
        if campos is None:
            prompt_tokens, gen_tokens = _tokens_de_uso(respuesta, meta)
            if prompt_tokens is None and gen_tokens is None:
                return None
            campos = {
                "total_s": _numero(segundos_cliente),
                # El modelo ya esta cargado en el servidor del proveedor: la
                # columna no aplica. Un 0.0 haria creer que carga al instante.
                "carga_s": None,
                "prompt_tokens": prompt_tokens,
                "prompt_tok_s": None,   # no hay forma de separarlo de la generacion
                "gen_tokens": gen_tokens,
                "gen_tok_s": _tasa(gen_tokens, segundos_cliente),
                "medido_en_cliente": True,
            }

        return MetricasLlamada(
            proveedor=proveedor,
            modelo=modelo,
            coste=_coste(meta),
            timestamp=time.time(),
            **campos,
        )
    except Exception:  # noqa: BLE001 -- medir no puede tumbar una conversacion
        return None
