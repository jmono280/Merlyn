"""guardar_nota: sigue el patron de build_propose_code_tool
(system_tools.py) al pie de la letra. La tool en si NO escribe nada --
solo dejar constancia de la propuesta para que la UI (main.py) pida
confirmacion manual, y solo entonces se llama a guardar_nota_en_disco()
por fuera del grafo de LangGraph.

Lo que de verdad hay que probar aqui es el saneado del nombre de
fichero: el titulo lo propone el modelo, puede ser literalmente
cualquier cosa (incluida una fuga de ruta), y el fichero resultante debe
quedar siempre dentro del directorio que se le pasa a
guardar_nota_en_disco -- nunca fuera, nunca sobrescribiendo algo que ya
existia."""
from pathlib import Path

from src.tools.note_tools import (
    build_propose_note_tool,
    confirmar_nota,
    guardar_nota_en_disco,
    sanitizar_nombre_fichero,
)


# ─── La tool de propuesta no escribe nada ──────────────────────────────────


def test_la_tool_no_escribe_ningun_fichero(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    tool_fn = build_propose_note_tool()

    resultado = tool_fn.invoke({"titulo": "Mi nota", "contenido": "contenido cualquiera"})

    assert isinstance(resultado, str)
    assert list(tmp_path.rglob("*.md")) == []


def test_la_tool_deja_claro_que_esta_pendiente_de_confirmacion():
    tool_fn = build_propose_note_tool()

    resultado = tool_fn.invoke({"titulo": "T", "contenido": "C"})

    assert "pendiente" in resultado.lower() or "confirm" in resultado.lower()
    assert "no se ha guardado" in resultado.lower() or "no se ha guardad" in resultado.lower()


def test_la_tool_nunca_lanza_con_entradas_raras():
    tool_fn = build_propose_note_tool()
    for titulo, contenido in [("", ""), ("../../etc/passwd", "x"), ("\0", "\0"), ("a" * 5000, "b" * 5000)]:
        resultado = tool_fn.invoke({"titulo": titulo, "contenido": contenido})
        assert isinstance(resultado, str)


# ─── Saneado del nombre de fichero ──────────────────────────────────────────


def test_titulo_normal_produce_nombre_legible():
    assert sanitizar_nombre_fichero("Reunion de abril") == "Reunion_de_abril"


def test_titulo_con_fuga_de_ruta_no_produce_componentes_de_directorio():
    nombre = sanitizar_nombre_fichero("../../algo")
    assert "/" not in nombre
    assert ".." not in nombre


def test_titulo_con_barras_no_produce_componentes_de_directorio():
    nombre = sanitizar_nombre_fichero("carpeta/subcarpeta/nombre")
    assert "/" not in nombre


def test_titulo_con_bytes_nulos_no_lanza_y_los_quita():
    nombre = sanitizar_nombre_fichero("mala\x00idea")
    assert "\x00" not in nombre


def test_titulo_vacio_o_solo_puntos_cae_a_un_nombre_por_defecto():
    assert sanitizar_nombre_fichero("") not in ("", ".", "..")
    assert sanitizar_nombre_fichero("....") not in ("", ".", "..", "....")
    assert sanitizar_nombre_fichero("/") != ""


def test_titulo_absoluto_no_escapa():
    nombre = sanitizar_nombre_fichero("/etc/passwd")
    assert nombre == "etc_passwd" or "/" not in nombre


# ─── Escritura real: nunca escapa, nunca sobrescribe ───────────────────────


def test_guardar_nota_en_disco_escribe_dentro_del_directorio_dado(tmp_path):
    directorio = tmp_path / "documents"

    ruta = guardar_nota_en_disco("Mi nota de prueba", "contenido de la nota", directorio)

    assert ruta.parent == directorio
    assert ruta.suffix == ".md"
    assert ruta.read_text(encoding="utf-8") == "contenido de la nota"


def test_guardar_nota_con_titulo_que_intenta_escapar_queda_dentro_del_directorio(tmp_path):
    directorio = tmp_path / "documents"
    directorio.mkdir()

    ruta = guardar_nota_en_disco("../../fuera", "contenido", directorio)

    assert ruta.parent == directorio
    assert ruta.resolve().is_relative_to(directorio.resolve())
    # Nada se escribio fuera de tmp_path/documents
    assert not (tmp_path / "fuera.md").exists()
    assert not (tmp_path.parent / "fuera.md").exists()


def test_guardar_nota_con_titulo_que_tiene_barras_queda_dentro_del_directorio(tmp_path):
    directorio = tmp_path / "documents"
    directorio.mkdir()

    ruta = guardar_nota_en_disco("a/b/c", "contenido", directorio)

    assert ruta.parent == directorio


def test_guardar_nota_no_sobrescribe_una_existente_anade_sufijo(tmp_path):
    directorio = tmp_path / "documents"
    directorio.mkdir()

    ruta1 = guardar_nota_en_disco("Reunion", "primera version", directorio)
    ruta2 = guardar_nota_en_disco("Reunion", "segunda version", directorio)

    assert ruta1 != ruta2
    assert ruta1.read_text(encoding="utf-8") == "primera version"
    assert ruta2.read_text(encoding="utf-8") == "segunda version"


def test_guardar_nota_tres_veces_seguidas_da_tres_ficheros_distintos(tmp_path):
    directorio = tmp_path / "documents"
    directorio.mkdir()

    rutas = [guardar_nota_en_disco("Igual", f"v{i}", directorio) for i in range(3)]

    assert len(set(rutas)) == 3
    for i, ruta in enumerate(rutas):
        assert ruta.read_text(encoding="utf-8") == f"v{i}"


def test_guardar_nota_crea_el_directorio_si_no_existe(tmp_path):
    directorio = tmp_path / "documents_nuevo"

    ruta = guardar_nota_en_disco("nota", "x", directorio)

    assert directorio.exists()
    assert ruta.exists()


def test_guardar_nota_nunca_lanza_con_titulo_vacio(tmp_path):
    directorio = tmp_path / "documents"

    ruta = guardar_nota_en_disco("", "contenido", directorio)

    assert ruta.parent == directorio
    assert ruta.exists()


# ── confirmar_nota: el paso que la UI ejecuta tras el "Guardar nota" ──────────
# Vivia dentro de un st.button en main.py, donde su rama de error no se podia
# provocar. Guardar mal una nota no debe tumbar la pagina y perder el turno.


def test_confirmar_nota_guarda_indexa_y_nombra_el_fichero(tmp_path):
    indexados = []

    mensaje = confirmar_nota("Vulkan", "Detecta la 760M.", tmp_path, lambda: indexados.append(1))

    assert indexados == [1]
    assert "Vulkan" in mensaje and "guardada e indexada" in mensaje
    assert (tmp_path / "Vulkan.md").read_text(encoding="utf-8") == "Detecta la 760M."


def test_confirmar_nota_informa_del_fallo_al_indexar_sin_propagarlo(tmp_path):
    """La nota ya esta en disco; el fallo posterior se cuenta, no explota."""

    def indexar_roto():
        raise RuntimeError("chroma no responde")

    mensaje = confirmar_nota("Titulo", "cuerpo", tmp_path, indexar_roto)

    assert "No se pudo guardar la nota" in mensaje
    assert "chroma no responde" in mensaje


def test_confirmar_nota_informa_del_fallo_al_escribir(tmp_path):
    fichero = tmp_path / "bloqueado"
    fichero.write_text("no soy un directorio")

    mensaje = confirmar_nota("nota", "x", fichero, lambda: None)

    assert "No se pudo guardar la nota" in mensaje
