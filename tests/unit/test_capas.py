"""La capa de servicios no puede depender de la UI."""
import ast
import inspect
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


def test_vectors_ya_no_expone_los_metodos_retirados_en_task_10():
    """get_context_from_query tiraba fuente/pagina/score (sustituido por
    Recuperador + assemble_context); load_retriever usaba
    search_type='similarity_score_threshold', roto con los embeddings de
    Ollama sin normalizar. Ninguno de los dos debe seguir en ChromaManager."""
    from src.services.vectors import ChromaManager
    assert not hasattr(ChromaManager, "get_context_from_query")
    assert not hasattr(ChromaManager, "load_retriever")


def test_ingest_add_documents_ya_no_acepta_el_parametro_chroma_muerto():
    """El parametro `chroma` de ingest.add_documents se aceptaba pero nunca
    se leia: cada corpus construye su propio ChromaManager internamente
    (ver src.config.CORPORA). Mantenerlo en la firma sugeria falsamente
    que enrutaba la indexacion."""
    from src.services.ingest import add_documents
    parametros = inspect.signature(add_documents).parameters
    assert "chroma" not in parametros


def test_nicegui_retirado():
    assert not (RAIZ / "nicegui_app.py").exists()
    assert not (RAIZ / "src" / "ui" / "theme.py").exists()
    assert "nicegui" not in (RAIZ / "requirements.txt").read_text()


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


def test_la_pestana_agente_filtra_por_capacidad_y_sondea():
    """Red estructural, no prueba de comportamiento.

    Solo comprueba que las cadenas 'solo_con_tools=True' y
    'probar_tool_calling' siguen presentes en main.py. Eso es deliberadamente
    debil en ambas direcciones: un refactor que preserve el comportamiento
    pero mueva este bloque a otro modulo lo haria fallar sin motivo, y una
    rotura del cableado que conserve las cadenas literales (p.ej. invertir
    los argumentos de probar_tool_calling, o calcular el flag desde una
    variable que da False) lo dejaria pasar igual. Se conserva solo como red
    contra un borrado accidental de la pieza entera -- las pruebas de
    comportamiento reales (que el filtro se reenvie de verdad a
    get_available_models, que el aviso de lista vacia salte en la condicion
    correcta, que el boton de carga se deshabilite sin modelo seleccionado)
    viven en tests/unit/test_view.py.
    """
    fuente = (RAIZ / "main.py").read_text(encoding="utf-8")
    assert "solo_con_tools=True" in fuente
    assert "probar_tool_calling" in fuente


def test_main_de_medir_no_usa_la_replica_historica():
    """El cuerpo de main() (la ruta que se ejecuta por defecto con
    `.venv/bin/python -m tests.eval.medir`) no debe nombrar la replica
    historica -- solo la ruta primaria (Recuperador real). La replica se
    conserva bajo `construir_recuperador_baseline_historico` para
    reproducir la linea base bajo demanda (`--baseline-historico`, ver
    `medir._constructor_segun_argv`), pero main() delega esa eleccion en
    esa funcion en vez de nombrar la replica directamente, para que este
    test pueda seguir garantizando que el comportamiento por defecto es
    siempre el camino real."""
    from tests.eval import medir

    fuente_main = inspect.getsource(medir.main)
    assert "construir_recuperador_baseline_historico" not in fuente_main
    assert "construir_recuperador_actual" in fuente_main or "_constructor_segun_argv" in fuente_main


def test_no_queda_el_parche_cosmetico_del_json_crudo():
    """El filtro y la sonda paran a un modelo que falla de forma
    sistematica en emitir tool_calls (el caso real: qwen2.5-coder:7b, que
    devuelve el JSON como texto en cada llamada). No cubren un fallo
    ocasional de un modelo por lo demas capaz -- el caso que motivo el
    parche original, atribuido a llama3.2 -- porque la sonda es una sola
    llamada, no una garantia sobre toda una conversacion (ver
    src/services/sonda.py). Esa brecha se acepta a cambio de dejar de
    tratar el sintoma: si ocurre, el usuario vera el texto crudo como si
    fuera la respuesta.

    Detectar la cadena a posteriori trataba el sintoma y enmascararia
    cualquier fallo nuevo bajo un mensaje generico. Se comprueban dos
    cosas distintas y ninguna es redundante con la otra: que no quede el
    mecanismo de deteccion (`startswith`) y que no quede el mensaje de
    aviso que mostraba al usuario, con sus tildes reales -- una
    reintroduccion del mismo aviso con otra forma de detectarlo (una
    regex, por ejemplo) no tocaria "startswith" pero si dejaria este
    texto, y esta asercion la seguiria cazando.
    """
    fuente = (RAIZ / "main.py").read_text(encoding="utf-8")
    assert "startswith" not in fuente, "queda deteccion de JSON crudo en main.py"
    assert "no generó un tool_call válido" not in fuente
