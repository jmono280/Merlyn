"""Selector Local / Remoto de Ollama en View.show_model_selection.

Mismo patron que test_view.py: se falsean las funciones st.* y el
ModelManager. st.session_state se sustituye por un dict para ver que se
guarda en el."""
import pytest

import src.config as cfg
import src.ui.view as view_mod
from src.ui.view import View
from tests.unit.test_view import _ModelManagerFalso, _parchear_streamlit


@pytest.fixture(autouse=True)
def _estado(monkeypatch):
    monkeypatch.setattr(view_mod.st, "session_state", {})
    monkeypatch.setattr(cfg, "OLLAMA_HOST_ACTIVO", None)
    monkeypatch.setattr(cfg, "OLLAMA_REMOTE_HOST", "")


def _preparar(monkeypatch, *, modo="Local", ip="", provider="ollama", boton_probar=False, modelos=("m1",)):
    avisos, botones, capciones, _ = _parchear_streamlit(monkeypatch, provider=provider)
    etiquetas_radio = []
    errores, exitos, infos = [], [], []

    def radio(label, *a, **k):
        etiquetas_radio.append(label)
        return provider if label == "Proveedor:" else modo

    def text_input(label, *a, **k):
        return ip if "IP" in label else "0.8"

    def boton(label, **k):
        botones.append((label, k.get("disabled", False)))
        return boton_probar and "Probar" in label

    # Como el real: con la lista vacia, selectbox devuelve None.
    monkeypatch.setattr(view_mod.st, "selectbox",
                        lambda label, options=(), **k: options[0] if options else None)
    monkeypatch.setattr(view_mod.st, "radio", radio)
    monkeypatch.setattr(view_mod.st, "text_input", text_input)
    monkeypatch.setattr(view_mod.st, "button", boton)
    monkeypatch.setattr(view_mod.st, "error", lambda m: errores.append(m))
    monkeypatch.setattr(view_mod.st, "success", lambda m: exitos.append(m))
    monkeypatch.setattr(view_mod.st, "info", lambda m: infos.append(m))
    manager = _ModelManagerFalso(list(modelos))
    return manager, dict(radios=etiquetas_radio, botones=botones, errores=errores,
                         exitos=exitos, infos=infos, capciones=capciones)


def test_en_local_no_pide_ip_y_no_hay_host_activo(monkeypatch):
    manager, visto = _preparar(monkeypatch, modo="Local")
    acciones = View(manager).show_model_selection()
    assert "Servidor Ollama:" in visto["radios"]
    assert cfg.OLLAMA_HOST_ACTIVO is None
    assert view_mod.st.session_state["ollama_host_activo"] is None
    assert manager.llamadas  # sigue listando modelos, como siempre
    assert acciones["ollama_ip_nueva"] is None


def test_en_remoto_activa_el_host_normalizado_y_pide_guardar_la_ip(monkeypatch):
    manager, visto = _preparar(monkeypatch, modo="Remoto", ip="192.168.1.50")
    acciones = View(manager).show_model_selection()
    assert cfg.OLLAMA_HOST_ACTIVO == "http://192.168.1.50:11434"
    assert view_mod.st.session_state["ollama_host_activo"] == "http://192.168.1.50:11434"
    assert acciones["ollama_ip_nueva"] == "http://192.168.1.50:11434"
    assert manager.llamadas


def test_si_la_ip_ya_estaba_guardada_no_pide_guardarla_otra_vez(monkeypatch):
    monkeypatch.setattr(cfg, "OLLAMA_REMOTE_HOST", "http://192.168.1.50:11434")
    manager, _ = _preparar(monkeypatch, modo="Remoto", ip="192.168.1.50")
    assert View(manager).show_model_selection()["ollama_ip_nueva"] is None


@pytest.mark.parametrize("ip", ["", "no valida con espacios", "ftp://x"])
def test_remoto_con_ip_invalida_no_cae_a_local_ni_lista_modelos_locales(monkeypatch, ip):
    manager, visto = _preparar(monkeypatch, modo="Remoto", ip=ip)
    acciones = View(manager).show_model_selection()
    assert manager.llamadas == []  # listaria los modelos de ESTA maquina
    assert cfg.OLLAMA_HOST_ACTIVO is None
    assert acciones["ollama_ip_nueva"] is None
    assert acciones["load"] is False
    assert ("🚀 Cargar Modelo", True) in visto["botones"]
    assert visto["errores"] or visto["infos"]


def test_probar_conexion_informa_del_resultado(monkeypatch):
    monkeypatch.setattr(view_mod.ollama_host, "probar_conexion", lambda h: (True, "Conectado: 3 modelo(s) disponibles."))
    manager, visto = _preparar(monkeypatch, modo="Remoto", ip="192.168.1.50", boton_probar=True)
    View(manager).show_model_selection()
    assert visto["exitos"] == ["Conectado: 3 modelo(s) disponibles."]


def test_probar_conexion_fallida_se_muestra_como_error(monkeypatch):
    monkeypatch.setattr(view_mod.ollama_host, "probar_conexion", lambda h: (False, "No se pudo conectar"))
    manager, visto = _preparar(monkeypatch, modo="Remoto", ip="192.168.1.50", boton_probar=True)
    View(manager).show_model_selection()
    assert visto["errores"] == ["No se pudo conectar"]


@pytest.mark.parametrize("proveedor", ["openrouter", "huggingface"])
def test_el_selector_solo_aparece_con_ollama(monkeypatch, proveedor):
    manager, visto = _preparar(monkeypatch, provider=proveedor)
    View(manager).show_model_selection()
    assert "Servidor Ollama:" not in visto["radios"]


def test_en_remoto_no_se_presenta_la_ram_de_esta_maquina_como_la_del_servidor(monkeypatch):
    manager, visto = _preparar(monkeypatch, modo="Remoto", ip="192.168.1.50")
    View(manager).show_model_selection()
    assert not any("GB libres" in c for c in visto["capciones"])
    assert any("remoto" in c.lower() for c in visto["capciones"])
