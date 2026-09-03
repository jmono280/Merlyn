"""La capa de servicios no puede depender de la UI."""
import ast
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SERVICIOS = RAIZ / "src" / "services"


def imports_de(ruta):
    arbol = ast.parse(ruta.read_text(encoding="utf-8"))
    nombres = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            nombres.update(a.name.split(".")[0] for a in nodo.names)
        elif isinstance(nodo, ast.ImportFrom) and nodo.module:
            nombres.add(nodo.module.split(".")[0])
    return nombres


def ficheros_python_de(carpeta):
    """Ficheros .py reales de la carpeta, sin dotfiles (Path.glob no filtra
    los metadatos AppleDouble que macOS deja al copiar, p.ej. ._foo.py)."""
    return [p for p in carpeta.glob("*.py") if not p.name.startswith(".")]


def test_ningun_servicio_importa_streamlit():
    rutas = ficheros_python_de(SERVICIOS)
    assert rutas, f"no se encontro ningun fichero .py en {SERVICIOS}"
    for ruta in rutas:
        assert "streamlit" not in imports_de(ruta), f"{ruta.name} importa streamlit"


def test_existe_el_modulo_de_ingesta():
    import src.services.ingest as ingest
    assert hasattr(ingest, "add_documents")
    assert hasattr(ingest, "load_document")
    assert hasattr(ingest, "reset_database")


def test_los_helpers_de_chat_viven_en_la_capa_de_ui():
    import src.ui.chat as chat
    assert hasattr(chat, "on_message")
    assert hasattr(chat, "show_chat_history")


def test_local_rag_ya_no_existe():
    assert not (RAIZ / "src" / "utils" / "local_rag.py").exists()


def test_el_smoke_test_de_chroma_fue_sustituido_por_el_arnes():
    """test_chroma.py era un script con prints y sin asserts; lo sustituye tests/eval/."""
    assert not (RAIZ / "src" / "test" / "test_chroma.py").exists()
    assert (RAIZ / "tests" / "eval" / "arnes.py").exists()


def test_nicegui_retirado():
    assert not (RAIZ / "nicegui_app.py").exists()
    assert not (RAIZ / "src" / "ui" / "theme.py").exists()
    assert "nicegui" not in (RAIZ / "requirements.txt").read_text()
