"""El contrato de recuperacion: fuentes preservadas y vacio explicito."""
import dataclasses

import pytest

from src.services.retrieval import Hit, RetrievalResult, assemble_context, localizador


def test_localizador_de_pdf_usa_pagina_en_base_1():
    assert localizador({"page": 0, "source": "cv.pdf"}) == "p. 1"
    assert localizador({"page": 4, "source": "cv.pdf"}) == "p. 5"


def test_localizador_cae_a_indice_de_caracter_si_no_hay_pagina():
    assert localizador({"start_index": 928}) == "car. 928"


def test_localizador_vacio_si_no_hay_nada_util():
    assert localizador({}) == ""


def test_localizador_con_pagina_malformada_cae_a_la_siguiente_opcion():
    assert localizador({"page": None, "start_index": 10}) == "car. 10"
    assert localizador({"page": "no-es-un-numero"}) == ""


def test_resultado_vacio_declara_el_motivo():
    r = RetrievalResult(hits=[], empty_reason="nada supero el umbral")
    assert r.hits == []
    assert r.empty_reason == "nada supero el umbral"


def test_resultado_con_hits_no_declara_motivo():
    r = RetrievalResult(hits=[Hit("texto", "a.md", "", 0.5)], empty_reason=None)
    assert r.empty_reason is None


def test_contexto_numerado_incluye_fuente_de_cada_fragmento():
    r = RetrievalResult(
        hits=[
            Hit("primer fragmento", "reunion.md", "", 0.9),
            Hit("segundo fragmento", "cv.pdf", "p. 2", 0.4),
        ],
        empty_reason=None,
    )
    contexto = assemble_context(r)
    assert "[1]" in contexto and "[2]" in contexto
    assert "reunion.md" in contexto
    assert "cv.pdf" in contexto and "p. 2" in contexto
    assert "primer fragmento" in contexto


def test_contexto_vacio_lo_dice_explicitamente():
    """El prompt NUNCA debe recibir un contexto vacio silencioso."""
    contexto = assemble_context(RetrievalResult(hits=[], empty_reason="sin resultados"))
    assert "sin resultados" in contexto or "No se encontro" in contexto
    assert contexto.strip() != ""


def test_hit_es_inmutable():
    h = Hit("t", "s", "l", 1.0)
    with pytest.raises(dataclasses.FrozenInstanceError):
        h.text = "otro"


# ─── Ambiguedad de citas: una fuente con corchetes en el nombre ────────────


def test_una_fuente_con_corchetes_no_se_confunde_con_el_marcador_de_cita():
    """'informe[2].pdf' como fuente del fragmento [1] no debe producir una
    cabecera '[1] informe[2].pdf' donde un lector (o el LLM) no pueda saber
    si '[2]' es parte del nombre de fichero o una segunda cita. Se detecto
    al conectar assemble_context() a la UI (Task 10): antes era un caso
    teorico porque nada mostraba las citas al usuario."""
    r = RetrievalResult(
        hits=[Hit("contenido", "informe[2].pdf", "", 0.9)],
        empty_reason=None,
    )
    contexto = assemble_context(r)
    primera_linea = contexto.splitlines()[0]
    # El marcador real "[1]" abre la linea; los corchetes del nombre de
    # fichero deben llegar escapados, nunca como un "[2]" suelto que
    # pudiera leerse como una segunda cita.
    assert primera_linea.startswith("[1] ")
    assert "\\[2\\]" in primera_linea
    assert "[2]" not in primera_linea.replace("\\[2\\]", "")
