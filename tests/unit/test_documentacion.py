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


def test_el_readme_no_documenta_ajustes_del_agente_ya_retirados():
    """WEB_SEARCH_PROVIDER y AGENT_CODE_REQUIRE_CONFIRM se listaban como
    ajustes disponibles en Configuracion -> Agente, pero esos controles no
    existen: documentarlos le dice al usuario que puede tocar algo que no
    esta ahi."""
    for muerto in ["WEB_SEARCH_PROVIDER", "AGENT_CODE_REQUIRE_CONFIRM"]:
        assert muerto not in README, f"el Readme documenta {muerto}, que ya no es un ajuste del agente"


def test_el_readme_documenta_la_bateria_rapida_sin_ollama():
    """La bateria completa ya incluye una prueba de integracion marcada
    @pytest.mark.ollama: `pytest tests/ -v` deja de ser "no necesita
    Ollama". El Readme debe documentar el camino rapido (-m "not ollama")
    ademas del completo."""
    assert '-m "not ollama"' in README


def test_el_roadmap_no_deja_pendiente_el_trabajo_ya_hecho_de_esta_rama():
    """El roadmap listaba filtro/sonda/timeouts de esta misma rama como
    'pendiente' -- ya esta hecho, y el roadmap no debe decir lo contrario."""
    seccion_roadmap = README.split("## Roadmap")[-1]
    assert "sonda en tiempo de ejecución" not in seccion_roadmap
    assert "filtro por capacidad" not in seccion_roadmap


def test_el_readme_documenta_capacidades_y_sonda_en_la_estructura():
    """La estructura del proyecto enumera src/models/ y src/services/ pero
    le faltaban capacidades.py y sonda.py, que esta rama introdujo."""
    assert "capacidades.py" in README
    assert "sonda.py" in README
