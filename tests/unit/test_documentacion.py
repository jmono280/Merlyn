"""El Readme no puede documentar lo que ya no existe."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
README = (RAIZ / "Readme.md").read_text(encoding="utf-8")


def test_el_readme_no_ofrece_una_interfaz_retirada():
    assert "nicegui_app.py" not in README
    assert "NiceGUI" not in README


def test_el_readme_no_referencia_modulos_borrados():
    for muerto in ["local_rag.py", "theme.py", "get_context_from_query"]:
        assert muerto not in README, f"el Readme menciona {muerto}, que ya no existe"


def test_el_readme_documenta_los_dos_corpus():
    assert "notas" in README and "codigo" in README


def test_el_readme_explica_como_medir():
    assert "tests.eval.medir" in README
