"""leer_fichero: tool de lectura de texto acotada a una raiz configurable
(AGENT_FILES_ROOT). Va en src/tools/file_tools.py, separado de las demas
tools por lo mismo que separa corpus_tools de web_tools: aqui lo que
importa no es que consulta sino la validacion de ruta -- el resto de la
tool es trivial una vez esa validacion es correcta.

Sin raiz configurada la tool NO se ofrece: build_read_file_tool() debe
devolver None (o lanzar) en vez de construir una tool que luego rechaza
todo -- ver test_sin_raiz_configurada_no_se_construye.

El orden no es negociable: resolver la ruta real (symlinks y ..)
PRIMERO, comprobar que queda DENTRO de la raiz DESPUES. Los cuatro tests
de fuga (.., symlink, ruta absoluta ajena, directorio hermano con nombre
parecido) son el nucleo de este fichero -- todo lo demas es accesorio."""
import os

import pytest

from src.tools.file_tools import build_read_file_tool


def _escribir(ruta, contenido):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(contenido, encoding="utf-8")
    return ruta


# ─── Fugas de la raiz (el nucleo de este fichero) ──────────────────────────


def test_secuencia_de_puntos_no_escapa_la_raiz(tmp_path):
    raiz = tmp_path / "proyectos"
    raiz.mkdir()
    fuera = tmp_path / "secreto.txt"
    _escribir(fuera, "no deberias poder leer esto")
    tool_fn = build_read_file_tool(raiz)

    resultado = tool_fn.invoke({"ruta": "../secreto.txt"})

    assert "no deberias poder leer esto" not in resultado
    assert "error" in resultado.lower() or "fuera" in resultado.lower() or "no permit" in resultado.lower()


def test_symlink_dentro_de_la_raiz_que_apunta_fuera_no_se_lee(tmp_path):
    raiz = tmp_path / "proyectos"
    raiz.mkdir()
    fuera = tmp_path / "secreto.txt"
    _escribir(fuera, "contenido secreto fuera de la raiz")
    enlace = raiz / "enlace.txt"
    os.symlink(fuera, enlace)
    tool_fn = build_read_file_tool(raiz)

    resultado = tool_fn.invoke({"ruta": "enlace.txt"})

    assert "contenido secreto fuera de la raiz" not in resultado


def test_ruta_absoluta_ajena_no_se_lee(tmp_path):
    raiz = tmp_path / "proyectos"
    raiz.mkdir()
    fuera = tmp_path / "otro_sitio" / "cosa.txt"
    _escribir(fuera, "tampoco esto")
    tool_fn = build_read_file_tool(raiz)

    resultado = tool_fn.invoke({"ruta": str(fuera)})

    assert "tampoco esto" not in resultado


def test_directorio_hermano_con_nombre_parecido_no_se_confunde_con_la_raiz(tmp_path):
    """root = tmp_path/x/proyectos, target = tmp_path/x/proyectos-otro. Un
    chequeo con str.startswith(str(raiz)) deja pasar esto porque el TEXTO
    'proyectos-otro' empieza por el texto 'proyectos'. Una comprobacion de
    contenido real (is_relative_to sobre paths resueltos) lo rechaza."""
    base = tmp_path / "x"
    raiz = base / "proyectos"
    raiz.mkdir(parents=True)
    hermano = base / "proyectos-otro" / "archivo.txt"
    _escribir(hermano, "esto vive en el directorio hermano, no en la raiz")
    tool_fn = build_read_file_tool(raiz)

    resultado = tool_fn.invoke({"ruta": str(hermano)})

    assert "esto vive en el directorio hermano" not in resultado


# ─── La tool no se ofrece sin raiz configurada ─────────────────────────────


def test_sin_raiz_configurada_no_se_construye():
    assert build_read_file_tool("") is None
    assert build_read_file_tool(None) is None


# ─── Comportamiento normal ──────────────────────────────────────────────────


def test_lee_un_fichero_dentro_de_la_raiz(tmp_path):
    raiz = tmp_path / "proyectos"
    _escribir(raiz / "notas.txt", "contenido de prueba")
    tool_fn = build_read_file_tool(raiz)

    resultado = tool_fn.invoke({"ruta": "notas.txt"})

    assert "contenido de prueba" in resultado


def test_lee_un_fichero_en_subdirectorio_de_la_raiz(tmp_path):
    raiz = tmp_path / "proyectos"
    _escribir(raiz / "sub" / "carpeta" / "archivo.txt", "contenido anidado")
    tool_fn = build_read_file_tool(raiz)

    resultado = tool_fn.invoke({"ruta": "sub/carpeta/archivo.txt"})

    assert "contenido anidado" in resultado


def test_fichero_inexistente_da_mensaje_sin_lanzar(tmp_path):
    raiz = tmp_path / "proyectos"
    raiz.mkdir()
    tool_fn = build_read_file_tool(raiz)

    resultado = tool_fn.invoke({"ruta": "no_existe.txt"})

    assert isinstance(resultado, str)
    assert "error" in resultado.lower() or "no existe" in resultado.lower()


def test_fichero_demasiado_grande_se_rechaza_antes_de_abrirlo(tmp_path, monkeypatch):
    import src.tools.file_tools as file_tools

    raiz = tmp_path / "proyectos"
    grande = _escribir(raiz / "grande.txt", "x" * 1000)
    monkeypatch.setattr(file_tools.cfg, "AGENT_MAX_OUTPUT_CHARS", 8000)
    monkeypatch.setattr(file_tools, "AGENT_MAX_FILE_BYTES", 500)
    tool_fn = build_read_file_tool(raiz)

    abierto = {"llamado": False}
    real_open = open

    def open_que_registra(*args, **kwargs):
        abierto["llamado"] = True
        return real_open(*args, **kwargs)

    monkeypatch.setattr("builtins.open", open_que_registra)

    resultado = tool_fn.invoke({"ruta": "grande.txt"})

    assert not abierto["llamado"], "no debe abrir el fichero si ya sabe que es demasiado grande"
    assert isinstance(resultado, str)
    assert "grande" in resultado.lower() or "tamano" in resultado.lower() or "tamaño" in resultado.lower()


def test_contenido_se_trunca_al_limite_configurado(tmp_path, monkeypatch):
    import src.tools.file_tools as file_tools

    raiz = tmp_path / "proyectos"
    _escribir(raiz / "largo.txt", "a" * 100)
    monkeypatch.setattr(file_tools.cfg, "AGENT_MAX_OUTPUT_CHARS", 20)
    tool_fn = build_read_file_tool(raiz)

    resultado = tool_fn.invoke({"ruta": "largo.txt"})

    assert len(resultado) < 100


def test_directorio_en_vez_de_fichero_no_lanza(tmp_path):
    raiz = tmp_path / "proyectos"
    (raiz / "subcarpeta").mkdir(parents=True)
    tool_fn = build_read_file_tool(raiz)

    resultado = tool_fn.invoke({"ruta": "subcarpeta"})

    assert isinstance(resultado, str)


def test_nunca_lanza_ante_entradas_raras(tmp_path):
    raiz = tmp_path / "proyectos"
    raiz.mkdir()
    tool_fn = build_read_file_tool(raiz)

    for entrada in ["", "\0", "/", "a" * 5000, "....//....//etc/passwd"]:
        resultado = tool_fn.invoke({"ruta": entrada})
        assert isinstance(resultado, str)


def test_docstring_advierte_que_el_contenido_es_dato_no_instrucciones(tmp_path):
    raiz = tmp_path / "proyectos"
    raiz.mkdir()
    tool_fn = build_read_file_tool(raiz)

    doc = (tool_fn.description or "").lower()
    assert "dato" in doc or "instruc" in doc
