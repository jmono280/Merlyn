"""Enrutado de fichero a corpus y eleccion de splitter. Funciones puras, sin Ollama."""
from langchain_core.documents import Document

from src.services.troceado import corpus_para, splitter_para, trocear


def test_las_extensiones_de_codigo_van_al_corpus_codigo():
    for ruta in ["a.py", "b.js", "c.ts", "d.java", "e.go", "f.rs", "g.rb",
                 "h.php", "i.cpp", "j.c", "k.cs"]:
        assert corpus_para(ruta) == "codigo", ruta


def test_el_resto_va_al_corpus_notas():
    for ruta in ["cv.pdf", "notas.md", "datos.csv", "info.txt", "contrato.docx"]:
        assert corpus_para(ruta) == "notas", ruta


def test_el_enrutado_ignora_mayusculas_en_la_extension():
    assert corpus_para("Modulo.PY") == "codigo"


def test_el_enrutado_funciona_con_rutas_completas():
    assert corpus_para("/home/u/proyecto/src/servicio.py") == "codigo"
    assert corpus_para("/home/u/docs/informe.pdf") == "notas"


def test_cada_corpus_usa_su_tamano_de_fragmento():
    assert splitter_para("a.py")._chunk_size == 1500
    assert splitter_para("a.md")._chunk_size == 800


def test_el_troceado_de_python_no_parte_la_cabecera_de_una_funcion():
    codigo = "\n\n".join(
        f"def funcion_{i}(a, b):\n    " + "\n    ".join([f"x{j} = a + b + {j}" for j in range(40)])
        for i in range(6)
    )
    trozos = trocear([Document(page_content=codigo, metadata={"source": "m.py"})], "m.py")
    assert len(trozos) > 1, "el fixture debe generar varios fragmentos"
    for t in trozos:
        # Ninguna linea 'def' puede quedar cortada a medias
        for linea in t.page_content.splitlines():
            if linea.startswith("def "):
                assert linea.rstrip().endswith(":"), f"cabecera partida: {linea!r}"


def test_el_troceado_conserva_los_metadatos_de_origen():
    doc = Document(page_content="hola " * 500, metadata={"source": "n.md", "extra": 1})
    for t in trocear([doc], "n.md"):
        assert t.metadata["source"] == "n.md"
        assert t.metadata["extra"] == 1
