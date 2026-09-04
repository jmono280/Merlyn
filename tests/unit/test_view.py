"""Comportamiento de View.show_model_selection: reenvio del filtro
solo_con_tools, el aviso de lista vacia y el boton de carga.

No dibuja Streamlit real: se monkeypatchean las funciones st.* que usa
src.ui.view (mismo patron que test_capacidades.py con ollama.show), y se
inyecta un ModelManager falso que registra con que argumentos lo llamaron
en vez de hablar con Ollama de verdad (mismo patron que el _ModeloDoble de
test_sonda.py)."""
import src.ui.view as view_mod
from src.ui.view import View


class _ModelManagerFalso:
    """Doble de ModelManager: devuelve una lista fija segun solo_con_tools
    y registra cada llamada a get_available_models (provider,
    solo_con_tools).

    `modelos_sin_filtro` distingue, para el aviso de lista vacia, "Ollama
    listo algo pero el filtro lo vacio" de "Ollama no listo nada": por
    defecto es igual a `modelos` (el caso comun en los tests que no
    ejercitan esa distincion)."""

    def __init__(self, modelos, modelos_sin_filtro=None):
        self._modelos = modelos
        self._modelos_sin_filtro = modelos if modelos_sin_filtro is None else modelos_sin_filtro
        self.llamadas = []

    def get_available_models(self, provider, solo_con_tools=False):
        self.llamadas.append((provider, solo_con_tools))
        return self._modelos if solo_con_tools else self._modelos_sin_filtro


def _parchear_streamlit(monkeypatch, *, provider="ollama", selected_model="algun-modelo"):
    """Sustituye las funciones de streamlit que usa show_model_selection por
    dobles deterministas. Devuelve (avisos, botones): avisos acumula los
    mensajes pasados a st.warning; botones acumula (label, disabled) de
    cada llamada a st.button, en orden."""
    avisos = []
    botones = []
    monkeypatch.setattr(view_mod.st, "radio", lambda *a, **k: provider)
    monkeypatch.setattr(view_mod.st, "selectbox", lambda *a, **k: selected_model)
    monkeypatch.setattr(view_mod.st, "text_input", lambda *a, **k: "0.8")
    monkeypatch.setattr(view_mod.st, "number_input", lambda *a, **k: k.get("value", 1))
    monkeypatch.setattr(view_mod.st, "warning", lambda msg: avisos.append(msg))

    def fake_button(label, **kwargs):
        botones.append((label, kwargs.get("disabled", False)))
        return False

    monkeypatch.setattr(view_mod.st, "button", fake_button)
    return avisos, botones


def test_solo_con_tools_true_se_reenvia_a_get_available_models(monkeypatch):
    """La pestaña Agente pasa solo_con_tools=True; tiene que llegar intacto
    a ModelManager.get_available_models, no perderse ni invertirse."""
    _parchear_streamlit(monkeypatch)
    mm = _ModelManagerFalso(["llama3.2"])
    v = View(mm)

    v.show_model_selection(solo_con_tools=True)

    assert mm.llamadas == [("ollama", True)]


def test_sin_el_argumento_no_se_reenvia_como_true(monkeypatch):
    """Chatear llama a show_model_selection sin solo_con_tools. Es lo que
    la protege de heredar el filtro de Agente: el default debe seguir
    siendo False, no True."""
    _parchear_streamlit(monkeypatch)
    mm = _ModelManagerFalso(["llama3.2", "qwen2.5-coder", "nomic-embed-text"])
    v = View(mm)

    v.show_model_selection()

    assert mm.llamadas == [("ollama", False)]


def test_aviso_de_lista_vacia_salta_con_filtro_activo_ollama_y_lista_vacia(monkeypatch):
    """Las tres condiciones a la vez: solo_con_tools=True, proveedor
    ollama, lista filtrada vacia -- pero Ollama si listo modelos (solo
    que ninguno declara 'tools'). Es el caso que deja al usuario sin
    ningun modelo elegible y necesita saber por que; la version sin
    filtrar no vacia es lo que distingue este caso del siguiente test."""
    avisos, _ = _parchear_streamlit(monkeypatch, selected_model=None)
    mm = _ModelManagerFalso([], modelos_sin_filtro=["qwen2.5-coder"])
    v = View(mm)

    v.show_model_selection(solo_con_tools=True)

    assert len(avisos) == 1
    assert "tools" in avisos[0]


def test_aviso_dice_que_ollama_no_listo_nada_si_la_lista_sin_filtrar_tambien_esta_vacia(monkeypatch):
    """Lista filtrada vacia Y lista sin filtrar vacia: no se consulto
    ningun metadato de capacidad porque no habia ningun modelo que
    consultar (Ollama caido, `ollama` no encontrado, ningun modelo
    descargado). El aviso de "ningun modelo declara tools" seria falso en
    sus dos afirmaciones aqui -- no debe aparecer -- y en su lugar debe
    decir algo cierto sobre no poder listar modelos."""
    avisos, _ = _parchear_streamlit(monkeypatch, selected_model=None)
    mm = _ModelManagerFalso([], modelos_sin_filtro=[])
    v = View(mm)

    v.show_model_selection(solo_con_tools=True)

    assert len(avisos) == 1
    assert "tools" not in avisos[0]
    assert "Ollama" in avisos[0]


def test_aviso_no_salta_si_el_filtro_esta_desactivado_aunque_la_lista_venga_vacia(monkeypatch):
    """Una lista vacia por otro motivo (Ollama caido, ningun modelo
    instalado) no debe disparar el aviso de 'ningun modelo declara tools'
    cuando ni siquiera se pidio el filtro -- seria un diagnostico falso."""
    avisos, _ = _parchear_streamlit(monkeypatch, selected_model=None)
    mm = _ModelManagerFalso([])
    v = View(mm)

    v.show_model_selection(solo_con_tools=False)

    assert avisos == []


def test_aviso_no_salta_para_huggingface_aunque_la_lista_venga_vacia(monkeypatch):
    """El aviso menciona Ollama explicitamente porque solo ese proveedor
    tiene metadatos que filtrar; no debe aparecer para huggingface aunque
    la lista este vacia y el filtro este activo (ahi no filtra nada, ver
    test_model_manager_no_filtra_proveedores_sin_metadatos)."""
    avisos, _ = _parchear_streamlit(monkeypatch, provider="huggingface", selected_model=None)
    mm = _ModelManagerFalso([])
    v = View(mm)

    v.show_model_selection(solo_con_tools=True)

    assert avisos == []


def test_boton_cargar_deshabilitado_si_no_hay_modelo_seleccionado(monkeypatch):
    """Con la lista filtrada vacia, el selectbox no selecciona nada
    (selected_model=None). Sin esta proteccion el boton seguia habilitado
    y pulsarlo llamaba a la sonda con model_name=None, mostrando un error
    desconcertante sobre un modelo llamado 'None'."""
    _, botones = _parchear_streamlit(monkeypatch, selected_model=None)
    mm = _ModelManagerFalso([])
    v = View(mm)

    v.show_model_selection(solo_con_tools=True)

    cargar = [disabled for (label, disabled) in botones if "Cargar" in label]
    assert cargar == [True]


def test_boton_cargar_habilitado_si_hay_modelo_seleccionado_y_no_esta_cargado(monkeypatch):
    """La correccion del hallazgo anterior no debe deshabilitar el boton en
    el caso normal: hay un modelo seleccionado y ninguno cargado todavia."""
    _, botones = _parchear_streamlit(monkeypatch, selected_model="llama3.2")
    mm = _ModelManagerFalso(["llama3.2"])
    v = View(mm)

    v.show_model_selection(solo_con_tools=True, is_model_loaded=False)

    cargar = [disabled for (label, disabled) in botones if "Cargar" in label]
    assert cargar == [False]
