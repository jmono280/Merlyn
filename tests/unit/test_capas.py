"""La capa de servicios no puede depender de la UI."""
import ast
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
SERVICIOS = RAIZ / "src" / "services"

# El nombre del import y el nombre del paquete en PyPI no siempre
# coinciden: "import bs4" viene de "beautifulsoup4", "import dotenv" de
# "python-dotenv". Sin este mapa, test_todo_import_de_terceros_en_src_esta_en_requirements
# marcaria ambos como no declarados aunque si lo estan.
_ALIAS_IMPORT_A_PAQUETE = {
    "bs4": "beautifulsoup4",
    "dotenv": "python-dotenv",
}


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
    """Ficheros .py reales de la carpeta y sus subcarpetas, sin dotfiles.

    rglob y no glob: services/ tiene subpaquetes (ingles/), y con un glob
    plano quedaban fuera del guardia de capas sin que nadie se enterara.
    El filtro de dotfiles se aplica a cada parte de la ruta, no solo al
    nombre del fichero: asi tampoco entra nada bajo un directorio oculto
    como .venv o .mypy_cache. Path.rglob no filtra los metadatos
    AppleDouble que macOS deja al copiar (p.ej. ._foo.py), que ya rompieron
    esta prueba una vez."""
    return [
        p for p in carpeta.rglob("*.py")
        if not any(parte.startswith(".") for parte in p.relative_to(carpeta).parts)
    ]


def _paquetes_declarados_en_requirements(texto):
    """{nombres normalizados} a partir de requirements.txt: una linea por
    paquete, version fijada con '=='. Normaliza guion/guion-bajo y
    mayusculas para poder comparar contra nombres de import (PyPI trata
    'PyYAML' y 'pyyaml' como el mismo paquete, y pip normaliza '-' y '_'
    entre si)."""
    paquetes = set()
    for linea in texto.splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        nombre = re.split(r"[=<>!~\[;]", linea, maxsplit=1)[0].strip()
        if nombre:
            paquetes.add(nombre.lower().replace("-", "_"))
    return paquetes


def test_todo_import_de_terceros_en_src_esta_en_requirements():
    """Tercera vez que un modulo de src/ importa una libreria de terceros
    sin declararla en requirements.txt: ollama la trajo la rama del
    agente, psutil la del visor de RAM, requests la del catalogo en vivo
    de OpenRouter. Las tres veces funciono en desarrollo porque otra
    dependencia ya la arrastraba de forma transitiva -- streamlit,
    langchain, etc. -- asi que el descuido solo se nota si esa cadena de
    arrastre cambia. Esta prueba lo convierte en un fallo ruidoso aqui
    mismo en vez de un problema que aparece mas tarde, en un entorno
    donde la transitiva no llega."""
    requirements_texto = (RAIZ / "requirements.txt").read_text(encoding="utf-8")
    declarados = _paquetes_declarados_en_requirements(requirements_texto)
    stdlib = sys.stdlib_module_names

    faltantes = []
    for ruta in sorted((RAIZ / "src").rglob("*.py")):
        if ruta.name.startswith("."):
            continue
        for nombre in imports_de(ruta):
            if nombre in stdlib or nombre == "src":
                continue
            alias = _ALIAS_IMPORT_A_PAQUETE.get(nombre, nombre)
            if alias.lower().replace("-", "_") not in declarados:
                faltantes.append(f"{ruta.relative_to(RAIZ)} importa '{nombre}'")

    assert not faltantes, (
        "import de terceros sin declarar en requirements.txt:\n" + "\n".join(faltantes)
    )


def test_ningun_servicio_importa_streamlit():
    rutas = ficheros_python_de(SERVICIOS)
    assert rutas, f"no se encontro ningun fichero .py en {SERVICIOS}"
    for ruta in rutas:
        # La ruta relativa y no ruta.name: ahora que se mira dentro de los
        # subpaquetes, habra varios modelos.py y decir solo el nombre no
        # bastaria para encontrar al infractor.
        assert "streamlit" not in imports_de(ruta), (
            f"{ruta.relative_to(RAIZ)} importa streamlit"
        )


def test_el_guardia_de_capas_mira_dentro_de_los_subpaquetes(tmp_path):
    """services/ va a tener subpaquetes (ingles/), y un glob no recursivo los
    dejaria fuera del guardia sin que nadie se entere: el modulo importaria
    streamlit, la prueba de arriba seguiria en verde y la separacion de capas
    se romperia en silencio. Fija tambien el filtro de dotfiles, que ya mordio
    una vez con los metadatos AppleDouble de macOS."""
    (tmp_path / "modulo_raiz.py").write_text("x = 1", encoding="utf-8")
    subpaquete = tmp_path / "subpaquete"
    subpaquete.mkdir()
    (subpaquete / "modulo_hondo.py").write_text("import streamlit", encoding="utf-8")
    (subpaquete / "._applefile.py").write_bytes(b"\x00\x00")

    encontrados = {ruta.name for ruta in ficheros_python_de(tmp_path)}

    assert encontrados == {"modulo_raiz.py", "modulo_hondo.py"}


def test_medir_usa_recuperador_real(monkeypatch):
    """El instrumento primario de evaluacion (tests/eval/medir.py) debe
    pasar por src.services.retrieval.Recuperador, no por una
    reimplementacion propia de la logica de recuperacion.

    Este instrumento fue encontrado divergiendo de produccion cuatro veces
    en este proyecto -- la ultima vez en la Task 9 (Ruling L), cuando
    retiro el fallback silencioso del umbral en `Recuperador` pero la
    copia manual en `medir.py` se quedo midiendo el comportamiento
    anterior. Sin un test que lo fije, nada impide que un refactor futuro
    vuelva a divergir en silencio. Se sustituye `Recuperador` por un
    centinela (en vez de mockear metodos internos) para comprobar
    exactamente el contrato que le importa a este test: que
    `construir_recuperador_actual` instancia la clase real con los
    managers recibidos y le delega la llamada."""
    from tests.eval import medir

    llamadas = {}

    class _RecuperadorCentinela:
        def __init__(self, managers):
            llamadas["managers"] = managers

        def recuperar(self, pregunta, corpus, k=None):
            llamadas["recuperar"] = (pregunta, corpus, k)
            from src.services.retrieval import RetrievalResult
            return RetrievalResult(hits=[], empty_reason="centinela de prueba")

    monkeypatch.setattr(medir, "Recuperador", _RecuperadorCentinela)

    managers_de_prueba = {"notas": object()}
    recuperar = medir.construir_recuperador_actual(managers_de_prueba)
    recuperar("una pregunta", "notas", 5)

    assert llamadas.get("managers") is managers_de_prueba, (
        "construir_recuperador_actual no instancio Recuperador(managers) con "
        "los managers recibidos"
    )
    assert llamadas.get("recuperar") == ("una pregunta", "notas", 5), (
        "construir_recuperador_actual no delego la llamada en "
        "Recuperador.recuperar()"
    )
