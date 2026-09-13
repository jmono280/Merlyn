"""LLMService captura las metricas de la llamada que acaba de hacer.

Tiene que vivir aqui y no en la interfaz porque la cadena del chat termina
en StrOutputParser: los trozos que llegan a main.py son texto plano y los
metadatos ya se han perdido. Medido el 2026-09-13.

Y la regla de siempre: medir no puede tumbar una conversacion.
"""
import pytest

from src.services.llm_service import LLMService


class TrozoFalso:
    """Doble de AIMessageChunk: soporta + como los de LangChain."""

    def __init__(self, content, response_metadata=None):
        self.content = content
        self.response_metadata = response_metadata or {}
        self.usage_metadata = None

    def __add__(self, otro):
        return TrozoFalso(
            self.content + otro.content,
            {**self.response_metadata, **otro.response_metadata},
        )


METRICAS_OLLAMA = {
    "total_duration": 2237368539, "load_duration": 1700969712,
    "prompt_eval_count": 36, "prompt_eval_duration": 223517000,
    "eval_count": 10, "eval_duration": 311719000,
}


class CadenaFalsa:
    def __init__(self, trozos):
        self._trozos = trozos

    def stream(self, _entrada):
        yield from self._trozos


@pytest.fixture
def servicio(monkeypatch):
    # El modelo falso tiene que ser encadenable con | como los de LangChain,
    # porque LLMService construye dos cadenas en el constructor.
    from langchain_core.runnables import RunnableLambda

    monkeypatch.setattr("src.services.llm_service.build_chat_model",
                        lambda *a, **k: RunnableLambda(lambda x: x))
    return LLMService(provider="ollama", model_name="gemma3:4b")


def test_al_terminar_el_stream_quedan_las_metricas(servicio):
    servicio._cadena_cruda = CadenaFalsa([
        TrozoFalso("Hola "), TrozoFalso("mundo", METRICAS_OLLAMA), TrozoFalso(""),
    ])

    texto = "".join(servicio.stream_response("x"))

    assert texto == "Hola mundo"
    assert servicio.ultimas_metricas.gen_tok_s == pytest.approx(32.1, abs=0.5)
    assert servicio.ultimas_metricas.modelo == "gemma3:4b"
    assert servicio.ultimas_metricas.proveedor == "ollama"


def test_las_metricas_se_limpian_al_empezar_una_llamada_nueva(servicio):
    """Si no, una llamada sin metricas mostraria las de la anterior y
    parecerian frescas."""
    servicio._cadena_cruda = CadenaFalsa([TrozoFalso("a", METRICAS_OLLAMA)])
    list(servicio.stream_response("x"))
    assert servicio.ultimas_metricas is not None

    servicio._cadena_cruda = CadenaFalsa([TrozoFalso("b")])
    list(servicio.stream_response("y"))

    assert servicio.ultimas_metricas is None


def test_un_stream_sin_metadatos_no_rompe_el_chat(servicio):
    """Proveedores que no dan nada: la respuesta tiene que llegar igual."""
    servicio._cadena_cruda = CadenaFalsa([TrozoFalso("sin "), TrozoFalso("datos")])

    assert "".join(servicio.stream_response("x")) == "sin datos"


def test_si_medir_falla_la_respuesta_sigue_llegando(servicio, monkeypatch):
    """Lo que no puede pasar bajo ningun concepto: perder la conversacion por
    culpa del contador."""
    monkeypatch.setattr("src.services.llm_service.extraer",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    servicio._cadena_cruda = CadenaFalsa([TrozoFalso("a", METRICAS_OLLAMA)])

    assert "".join(servicio.stream_response("x")) == "a"
    assert servicio.ultimas_metricas is None


def test_un_stream_vacio_no_deja_metricas(servicio):
    servicio._cadena_cruda = CadenaFalsa([])

    assert "".join(servicio.stream_response("x")) == ""
    assert servicio.ultimas_metricas is None
