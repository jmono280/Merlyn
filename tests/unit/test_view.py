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
        # Lista aparte (no altera la forma de `llamadas`, que ya tienen
        # asserts fijados en 2-tupla) con el valor de solo_gratis de cada
        # llamada, en orden.
        self.solo_gratis_valores = []

    def get_available_models(self, provider, solo_con_tools=False, solo_gratis=False):
        self.llamadas.append((provider, solo_con_tools))
        self.solo_gratis_valores.append(solo_gratis)
        return self._modelos if solo_con_tools else self._modelos_sin_filtro


class _ModelManagerFalsoOpenrouter(_ModelManagerFalso):
    """Variante que ademas expone openrouter_en_vivo, tal como lo hace el
    ModelManager real tras consultar src.models.openrouter."""

    def __init__(self, modelos, en_vivo):
        super().__init__(modelos)
        self.openrouter_en_vivo = en_vivo


def _parchear_streamlit(
    monkeypatch,
    *,
    provider="ollama",
    selected_model="algun-modelo",
    memoria_sistema=(9.8, 14.7),
    modelos_cargados=(),
    solo_gratis_checkbox=False,
):
    """Sustituye las funciones de streamlit que usa show_model_selection por
    dobles deterministas. Devuelve (avisos, botones, capciones,
    checkboxes): avisos acumula los mensajes pasados a st.warning; botones
    acumula (label, disabled) de cada llamada a st.button, en orden;
    capciones acumula el texto de cada st.caption, en orden (Feature 1:
    RAM y modelos cargados); checkboxes acumula (label, key) de cada
    llamada a st.checkbox, en orden -- lo usan los tests de "Solo modelos
    gratuitos" para comprobar que aparece solo para openrouter y que cada
    pestaña recibe una key distinta.

    `solo_gratis_checkbox` es el valor que devuelve el doble de
    st.checkbox, como si el usuario lo hubiera marcado o no.

    Tambien parchea src.utils.recursos (memoria_sistema/modelos_cargados)
    para no tocar el sistema real ni Ollama real desde estos tests: mismo
    motivo por el que test_recursos.py falsea ollama.ps directamente."""
    avisos = []
    botones = []
    capciones = []
    checkboxes = []
    monkeypatch.setattr(view_mod.st, "radio", lambda *a, **k: provider)
    monkeypatch.setattr(view_mod.st, "selectbox", lambda *a, **k: selected_model)
    monkeypatch.setattr(view_mod.st, "text_input", lambda *a, **k: "0.8")
    monkeypatch.setattr(view_mod.st, "number_input", lambda *a, **k: k.get("value", 1))
    monkeypatch.setattr(view_mod.st, "warning", lambda msg: avisos.append(msg))
    monkeypatch.setattr(view_mod.st, "caption", lambda msg: capciones.append(msg))
    monkeypatch.setattr(view_mod.recursos, "memoria_sistema", lambda: memoria_sistema)
    modelos_cargados_valor = None if modelos_cargados is None else list(modelos_cargados)
    monkeypatch.setattr(view_mod.recursos, "modelos_cargados", lambda: modelos_cargados_valor)

    def fake_button(label, **kwargs):
        botones.append((label, kwargs.get("disabled", False)))
        return False

    monkeypatch.setattr(view_mod.st, "button", fake_button)

    def fake_checkbox(label, **kwargs):
        checkboxes.append((label, kwargs.get("key")))
        return solo_gratis_checkbox

    monkeypatch.setattr(view_mod.st, "checkbox", fake_checkbox)
    return avisos, botones, capciones, checkboxes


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
    avisos, _, _, _ = _parchear_streamlit(monkeypatch, selected_model=None)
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
    avisos, _, _, _ = _parchear_streamlit(monkeypatch, selected_model=None)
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
    avisos, _, _, _ = _parchear_streamlit(monkeypatch, selected_model=None)
    mm = _ModelManagerFalso([])
    v = View(mm)

    v.show_model_selection(solo_con_tools=False)

    assert avisos == []


def test_aviso_no_salta_para_huggingface_aunque_la_lista_venga_vacia(monkeypatch):
    """El aviso menciona Ollama explicitamente porque solo ese proveedor
    tiene metadatos que filtrar; no debe aparecer para huggingface aunque
    la lista este vacia y el filtro este activo (ahi no filtra nada, ver
    test_model_manager_no_filtra_proveedores_sin_metadatos)."""
    avisos, _, _, _ = _parchear_streamlit(monkeypatch, provider="huggingface", selected_model=None)
    mm = _ModelManagerFalso([])
    v = View(mm)

    v.show_model_selection(solo_con_tools=True)

    assert avisos == []


def test_boton_cargar_deshabilitado_si_no_hay_modelo_seleccionado(monkeypatch):
    """Con la lista filtrada vacia, el selectbox no selecciona nada
    (selected_model=None). Sin esta proteccion el boton seguia habilitado
    y pulsarlo llamaba a la sonda con model_name=None, mostrando un error
    desconcertante sobre un modelo llamado 'None'."""
    _, botones, _, _ = _parchear_streamlit(monkeypatch, selected_model=None)
    mm = _ModelManagerFalso([])
    v = View(mm)

    v.show_model_selection(solo_con_tools=True)

    cargar = [disabled for (label, disabled) in botones if "Cargar" in label]
    assert cargar == [True]


def test_boton_cargar_habilitado_si_hay_modelo_seleccionado_y_no_esta_cargado(monkeypatch):
    """La correccion del hallazgo anterior no debe deshabilitar el boton en
    el caso normal: hay un modelo seleccionado y ninguno cargado todavia."""
    _, botones, _, _ = _parchear_streamlit(monkeypatch, selected_model="llama3.2")
    mm = _ModelManagerFalso(["llama3.2"])
    v = View(mm)

    v.show_model_selection(solo_con_tools=True, is_model_loaded=False)

    cargar = [disabled for (label, disabled) in botones if "Cargar" in label]
    assert cargar == [False]


def test_muestra_ram_disponible_y_total(monkeypatch):
    """Feature 1: la primera linea informa cuanta RAM libre hay sobre el
    total, tal como la especifico el usuario: '9.8 GB libres de 14.7 GB'."""
    _, _, capciones, _ = _parchear_streamlit(monkeypatch, memoria_sistema=(9.8, 14.7))
    v = View(_ModelManagerFalso(["llama3.2"]))

    v.show_model_selection()

    ram = [c for c in capciones if "RAM" in c]
    assert ram == ["🧠 RAM: 9.8 GB libres de 14.7 GB"]


def test_sin_modelos_cargados_lo_dice_explicitamente(monkeypatch):
    """modelos_cargados() == [] significa que se pregunto a Ollama y no
    hay ninguno cargado: no es lo mismo que no haber podido preguntar."""
    _, _, capciones, _ = _parchear_streamlit(monkeypatch, modelos_cargados=[])
    v = View(_ModelManagerFalso(["llama3.2"]))

    v.show_model_selection()

    ollama_caption = [c for c in capciones if c.startswith("📦")]
    assert ollama_caption == ["📦 Ollama: sin modelos cargados"]


def test_lista_los_modelos_cargados_con_su_tamano(monkeypatch):
    _, _, capciones, _ = _parchear_streamlit(
        monkeypatch,
        modelos_cargados=[("llama3.2", 2.6), ("llama3.1:8b", 5.6)],
    )
    v = View(_ModelManagerFalso(["llama3.2"]))

    v.show_model_selection()

    ollama_caption = [c for c in capciones if c.startswith("📦")]
    assert ollama_caption == ["📦 Ollama: llama3.2 (2.6 GB) · llama3.1:8b (5.6 GB)"]


def test_ollama_inalcanzable_no_lanza_y_lo_dice_sin_afirmar_que_no_hay_modelos(monkeypatch):
    """None (fallo cerrado de recursos.modelos_cargados) debe traducirse en
    un mensaje legible que reconozca que no se pudo consultar -- nunca en
    una excepcion, y nunca en la misma frase que 'sin modelos cargados',
    que afirmaria algo que no se sabe."""
    _, _, capciones, _ = _parchear_streamlit(monkeypatch, modelos_cargados=None)
    v = View(_ModelManagerFalso(["llama3.2"]))

    v.show_model_selection()

    ollama_caption = [c for c in capciones if c.startswith("📦")]
    assert len(ollama_caption) == 1
    assert ollama_caption[0] != "📦 Ollama: sin modelos cargados"
    assert ollama_caption[0].strip() != "📦 Ollama:"


def test_openrouter_en_vivo_no_muestra_aviso_de_fallback(monkeypatch):
    """Cuando el catalogo vino de la API en este momento no hay nada que
    avisar: mostrar un aviso de fallback aqui seria un falso positivo."""
    avisos, _, capciones, _ = _parchear_streamlit(monkeypatch, provider="openrouter", selected_model="openai/gpt-4o-mini")
    mm = _ModelManagerFalsoOpenrouter(["openai/gpt-4o-mini"], en_vivo=True)
    v = View(mm)

    v.show_model_selection()

    assert avisos == []
    assert not any("fallback" in c.lower() or "sin conexion" in c.lower() for c in capciones)


def test_openrouter_sin_conexion_avisa_que_la_lista_es_el_fallback(monkeypatch):
    """openrouter_en_vivo=False significa que no se pudo consultar la API
    y lo que se ve es la lista fija de cfg.OPENROUTER_MODELS. Presentarla
    sin decir nada la haria pasar por el catalogo real -- exactamente el
    tipo de fallo silencioso que este proyecto viene eliminando."""
    _, _, capciones, _ = _parchear_streamlit(monkeypatch, provider="openrouter", selected_model="openai/gpt-4o-mini")
    mm = _ModelManagerFalsoOpenrouter(["openai/gpt-4o-mini"], en_vivo=False)
    v = View(mm)

    v.show_model_selection()

    assert any("openai/gpt-4o-mini" not in c and c for c in capciones)  # hay alguna caption normal ademas
    assert any(
        "no se pudo" in c.lower() or "sin conexion" in c.lower() or "fallback" in c.lower()
        for c in capciones
    )


def test_openrouter_sin_atributo_en_vivo_no_rompe(monkeypatch):
    """Un ModelManager que no expone openrouter_en_vivo (p.ej. los dobles
    de otras pruebas de este fichero) no debe hacer explotar la vista: se
    trata como 'no se sabe', no como 'en vivo' ni como 'fallback'."""
    avisos, _, _, _ = _parchear_streamlit(monkeypatch, provider="openrouter", selected_model="algun-modelo")
    mm = _ModelManagerFalso(["algun-modelo"])
    v = View(mm)

    v.show_model_selection()

    assert avisos == []


def test_ram_y_modelos_se_muestran_entre_el_selector_y_el_boton_de_cargar(monkeypatch):
    """Posicion exigida por el diseno: despues del selectbox de modelo y
    antes del boton 'Cargar Modelo'."""
    eventos = []
    _, botones, capciones, _ = _parchear_streamlit(monkeypatch, selected_model="llama3.2")
    monkeypatch.setattr(
        view_mod.st, "selectbox", lambda *a, **k: (eventos.append("selectbox"), "llama3.2")[1]
    )
    monkeypatch.setattr(
        view_mod.st, "caption", lambda msg: (eventos.append("caption"), capciones.append(msg))
    )

    def fake_button(label, **kwargs):
        eventos.append(f"button:{label}")
        botones.append((label, kwargs.get("disabled", False)))
        return False

    monkeypatch.setattr(view_mod.st, "button", fake_button)
    v = View(_ModelManagerFalso(["llama3.2"]))

    v.show_model_selection()

    indice_selectbox = eventos.index("selectbox")
    indice_cargar = eventos.index("button:🚀 Cargar Modelo")
    indices_caption = [i for i, e in enumerate(eventos) if e == "caption"]
    assert len(indices_caption) == 2
    assert indice_selectbox < min(indices_caption)
    assert max(indices_caption) < indice_cargar


# ── Checkbox "Solo modelos gratuitos" ───────────────────────────────────────
# Hermana de solo_con_tools: mismo mecanismo (filtro opcional que se
# reenvia a get_available_models), pero solo tiene sentido para
# openrouter -- ollama y huggingface no tienen precio que consultar.


def test_checkbox_gratis_aparece_solo_para_openrouter(monkeypatch):
    _, _, _, checkboxes = _parchear_streamlit(monkeypatch, provider="openrouter", selected_model="openai/gpt-4o-mini")
    v = View(_ModelManagerFalsoOpenrouter(["openai/gpt-4o-mini"], en_vivo=True))

    v.show_model_selection()

    assert len(checkboxes) == 1
    assert checkboxes[0][0] == "Solo modelos gratuitos"


def test_checkbox_gratis_no_aparece_para_ollama(monkeypatch):
    _, _, _, checkboxes = _parchear_streamlit(monkeypatch, provider="ollama")
    v = View(_ModelManagerFalso(["llama3.2"]))

    v.show_model_selection()

    assert checkboxes == []


def test_checkbox_gratis_no_aparece_para_huggingface(monkeypatch):
    _, _, _, checkboxes = _parchear_streamlit(monkeypatch, provider="huggingface")
    v = View(_ModelManagerFalso(["modelo.gguf"]))

    v.show_model_selection()

    assert checkboxes == []


def test_checkbox_gratis_usa_keys_distintas_entre_chatear_y_agente(monkeypatch):
    """show_model_selection lo llaman dos instancias de View distintas --
    una por la pestaña Chatear (solo_con_tools=False) y otra por Agente
    (solo_con_tools=True). Sin una key distinta para cada una, Streamlit
    haria que las dos casillas compartieran el mismo valor en
    session_state."""
    _, _, _, checkboxes_chatear = _parchear_streamlit(monkeypatch, provider="openrouter", selected_model="openai/gpt-4o-mini")
    v_chatear = View(_ModelManagerFalsoOpenrouter(["openai/gpt-4o-mini"], en_vivo=True))
    v_chatear.show_model_selection(solo_con_tools=False)

    _, _, _, checkboxes_agente = _parchear_streamlit(monkeypatch, provider="openrouter", selected_model="openai/gpt-4o-mini")
    v_agente = View(_ModelManagerFalsoOpenrouter(["openai/gpt-4o-mini"], en_vivo=True))
    v_agente.show_model_selection(solo_con_tools=True)

    key_chatear = checkboxes_chatear[0][1]
    key_agente = checkboxes_agente[0][1]
    assert key_chatear is not None
    assert key_agente is not None
    assert key_chatear != key_agente


def test_checkbox_gratis_marcado_se_reenvia_a_get_available_models(monkeypatch):
    _parchear_streamlit(
        monkeypatch, provider="openrouter", selected_model="openrouter/free", solo_gratis_checkbox=True
    )
    mm = _ModelManagerFalsoOpenrouter(["openrouter/free"], en_vivo=True)
    v = View(mm)

    v.show_model_selection()

    assert mm.solo_gratis_valores == [True]


def test_checkbox_gratis_desmarcado_se_reenvia_como_false(monkeypatch):
    _parchear_streamlit(
        monkeypatch, provider="openrouter", selected_model="openai/gpt-4o-mini", solo_gratis_checkbox=False
    )
    mm = _ModelManagerFalsoOpenrouter(["openai/gpt-4o-mini"], en_vivo=True)
    v = View(mm)

    v.show_model_selection()

    assert mm.solo_gratis_valores == [False]


def test_max_history_se_ofrece_en_chatear_no_en_agente(monkeypatch):
    """Max History solo tiene efecto en la pestaña Chatear (main.py lee
    view._max_history al construir el historial); la pestaña Agente pasa
    siempre limit=200 y nunca lee ese atributo. Ofrecerlo tambien en Agente
    prometeria un control decorativo -- misma clase de defecto que
    solo_con_tools y el checkbox de gratuitos ya resuelven condicionalmente."""
    etiquetas = []
    _parchear_streamlit(monkeypatch, selected_model="llama3.2")

    def fake_number_input(label, **kwargs):
        etiquetas.append(label)
        return kwargs.get("value", 1)

    monkeypatch.setattr(view_mod.st, "number_input", fake_number_input)

    v_chatear = View(_ModelManagerFalso(["llama3.2"]))
    v_chatear.show_model_selection(solo_con_tools=False)
    assert "Max History" in etiquetas

    etiquetas.clear()
    v_agente = View(_ModelManagerFalso(["llama3.2"]))
    v_agente.show_model_selection(solo_con_tools=True)
    assert "Max History" not in etiquetas


def test_checkbox_gratis_no_afecta_a_ollama_aunque_este_marcado_en_otra_llamada(monkeypatch):
    """Como no se muestra para ollama, get_available_models debe recibir
    solo_gratis=False por defecto -- no hay casilla que pueda haberlo
    puesto en True."""
    _parchear_streamlit(monkeypatch, provider="ollama", solo_gratis_checkbox=True)
    mm = _ModelManagerFalso(["llama3.2"])
    v = View(mm)

    v.show_model_selection()

    assert mm.solo_gratis_valores == [False]
