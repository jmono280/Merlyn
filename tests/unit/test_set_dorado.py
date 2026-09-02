"""El set dorado es el instrumento de medida: si esta mal, todo lo demas miente."""
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parents[1]
GOLDEN = RAIZ / "golden" / "retrieval.yaml"
CORPUS = RAIZ / "fixtures" / "corpus"


def cargar_set_dorado():
    return yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))["preguntas"]


def test_el_set_dorado_tiene_las_entradas_esperadas():
    assert len(cargar_set_dorado()) == 15


def test_toda_fuente_esperada_existe_en_el_corpus():
    """Una fuente_esperada mal escrita haria imposible acertar: recall 0 siempre."""
    ficheros = {p.name for p in CORPUS.rglob("*") if p.is_file()}
    for entrada in cargar_set_dorado():
        assert entrada["fuente_esperada"] in ficheros, (
            f"{entrada['fuente_esperada']} no existe en tests/fixtures/corpus/"
        )


def test_todo_corpus_declarado_es_valido():
    for entrada in cargar_set_dorado():
        assert entrada["corpus"] in {"notas", "codigo"}


def test_la_fuente_esperada_vive_en_el_corpus_declarado():
    for entrada in cargar_set_dorado():
        ruta = CORPUS / entrada["corpus"] / entrada["fuente_esperada"]
        assert ruta.is_file(), f"{ruta} no existe"
