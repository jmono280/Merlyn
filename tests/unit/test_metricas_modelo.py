"""Extraer metricas de velocidad de la respuesta de un modelo.

Cada proveedor da cosas distintas, medido el 2026-09-13:

- Ollama las da nativas y completas en response_metadata, en nanosegundos,
  y sobreviven al streaming (llegan en el penultimo trozo).
- OpenRouter no da tiempos pero si el coste real. La velocidad solo se puede
  estimar desde el cliente, e incluye la red.
- HuggingFace/LlamaCpp no dan nada: solo quedan los tokens y el reloj.

Lo que este modulo NO debe hacer es rellenar huecos con ceros: un None dice
"aqui no hay dato", un 0.0 dice "tardo cero", y confundirlos ensucia la
comparacion entre modelos.
"""
import pytest

from src.services.metricas_modelo import MetricasLlamada, extraer


class Respuesta:
    """Doble de AIMessage: solo importan estos dos atributos."""

    def __init__(self, response_metadata=None, usage_metadata=None):
        self.response_metadata = response_metadata or {}
        self.usage_metadata = usage_metadata


OLLAMA = {
    "model": "llama3.2:latest",
    "total_duration": 2237368539,      # 2.237 s
    "load_duration": 1700969712,       # 1.701 s
    "prompt_eval_count": 36,
    "prompt_eval_duration": 223517000,  # 0.2235 s -> 161.1 tok/s
    "eval_count": 10,
    "eval_duration": 311719000,        # 0.3117 s -> 32.1 tok/s
}

OPENROUTER = {
    "model_name": "openai/gpt-4o-mini",
    "token_usage": {"prompt_tokens": 15, "completion_tokens": 3,
                    "total_tokens": 18, "cost": 4.05e-06},
}


# ─── Ollama: todo nativo ──────────────────────────────────────────────────────


def test_de_ollama_salen_las_cuatro_metricas():
    m = extraer(Respuesta(OLLAMA), "ollama", "llama3.2:latest")

    assert m.total_s == pytest.approx(2.2374, abs=1e-3)
    assert m.carga_s == pytest.approx(1.7010, abs=1e-3)
    assert m.prompt_tok_s == pytest.approx(161.1, abs=0.5)
    assert m.gen_tok_s == pytest.approx(32.1, abs=0.5)
    assert m.prompt_tokens == 36
    assert m.gen_tokens == 10
    assert m.medido_en_cliente is False
    assert m.coste is None


def test_ollama_no_necesita_el_reloj_del_cliente():
    """Sus tiempos son de la inferencia real, sin la red ni la cola."""
    m = extraer(Respuesta(OLLAMA), "ollama", "llama3.2:latest", segundos_cliente=99.0)

    assert m.total_s == pytest.approx(2.2374, abs=1e-3)   # no 99


def test_una_duracion_de_cero_no_provoca_una_division_por_cero():
    """Pasa de verdad con respuestas cortisimas o cacheadas."""
    datos = {**OLLAMA, "eval_duration": 0, "prompt_eval_duration": 0}

    m = extraer(Respuesta(datos), "ollama", "x")

    assert m.gen_tok_s is None       # None, no 0.0: no hay dato, no es "cero"
    assert m.prompt_tok_s is None


def test_cero_tokens_generados_no_da_una_velocidad_inventada():
    datos = {**OLLAMA, "eval_count": 0}

    assert extraer(Respuesta(datos), "ollama", "x").gen_tok_s is None


def test_una_carga_casi_nula_significa_que_ya_estaba_en_ram():
    """load_duration ~0 no es "carga instantanea": es que no hubo carga. Si se
    guardara como 0.0, la mediana de la columna se hundiria y la carga real
    del modelo quedaria enterrada."""
    datos = {**OLLAMA, "load_duration": 31000}    # 31 microsegundos

    assert extraer(Respuesta(datos), "ollama", "x").carga_s is None


# ─── OpenRouter: coste si, tiempos no ─────────────────────────────────────────


def test_de_openrouter_sale_el_coste_real():
    m = extraer(Respuesta(OPENROUTER), "openrouter", "openai/gpt-4o-mini",
                segundos_cliente=1.41)

    assert m.coste == pytest.approx(4.05e-06)
    assert m.prompt_tokens == 15
    assert m.gen_tokens == 3


def test_la_velocidad_de_openrouter_se_marca_como_medida_en_cliente():
    """Incluye la red y la cola del proveedor, asi que no es comparable de
    frente con la de Ollama. Se calcula, pero se dice."""
    m = extraer(Respuesta(OPENROUTER), "openrouter", "x", segundos_cliente=1.41)

    assert m.medido_en_cliente is True
    assert m.gen_tok_s == pytest.approx(3 / 1.41, abs=0.01)
    assert m.total_s == pytest.approx(1.41)


def test_openrouter_sin_reloj_no_inventa_una_velocidad():
    m = extraer(Respuesta(OPENROUTER), "openrouter", "x")

    assert m.gen_tok_s is None
    assert m.coste == pytest.approx(4.05e-06)   # el coste si sobrevive


def test_openrouter_no_tiene_tiempo_de_carga():
    """El modelo ya esta cargado en el servidor del proveedor: la columna no
    aplica, y un 0.0 haria creer que carga al instante."""
    m = extraer(Respuesta(OPENROUTER), "openrouter", "x", segundos_cliente=1.4)

    assert m.carga_s is None


# ─── Proveedores sin metricas ─────────────────────────────────────────────────


def test_sin_metadatos_se_tira_de_usage_metadata_y_del_reloj():
    """El caso de HuggingFace/LlamaCpp."""
    r = Respuesta({}, {"input_tokens": 20, "output_tokens": 8})

    m = extraer(r, "huggingface", "algun.gguf", segundos_cliente=4.0)

    assert m.gen_tokens == 8
    assert m.gen_tok_s == pytest.approx(2.0)
    assert m.medido_en_cliente is True
    assert m.carga_s is None


def test_sin_nada_de_nada_se_devuelve_none():
    """Mejor no registrar una llamada que registrar una fila de ceros que
    luego contamina las medianas."""
    assert extraer(Respuesta({}, None), "huggingface", "x") is None


def test_una_respuesta_rota_no_lanza():
    """Medir no puede tumbar una conversacion. Nunca."""
    class Rara:
        response_metadata = "esto deberia ser un dict"
        usage_metadata = 7

    assert extraer(Rara(), "ollama", "x") is None
    assert extraer(None, "ollama", "x") is None


def test_valores_no_numericos_se_ignoran_en_vez_de_reventar():
    datos = {**OLLAMA, "eval_count": "diez", "total_duration": None}

    m = extraer(Respuesta(datos), "ollama", "x", segundos_cliente=3.0)

    assert m is None or m.gen_tok_s is None


# ─── El contrato del dataclass ────────────────────────────────────────────────


def test_las_metricas_no_se_pueden_retocar():
    import dataclasses

    m = extraer(Respuesta(OLLAMA), "ollama", "x")

    with pytest.raises(dataclasses.FrozenInstanceError):
        m.gen_tok_s = 999.0


def test_se_guarda_de_que_modelo_y_proveedor_son():
    m = extraer(Respuesta(OLLAMA), "ollama", "gemma3:4b")

    assert m.proveedor == "ollama"
    assert m.modelo == "gemma3:4b"
    assert m.timestamp > 0
