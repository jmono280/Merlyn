"""AgentService._build_tools: cableado de las dos tools nuevas
(leer_fichero, guardar_nota) al selector de herramientas de la UI.

_build_tools no usa `self` (solo managers/enabled_tools/cfg), asi que se
llama directamente sobre la clase sin pasar por __init__ -- eso evita
instanciar un modelo real (build_chat_model) solo para probar que
herramientas entran en la lista.

El caso critico es leer_fichero: debe faltar en la lista tanto si no
esta en enabled_tools como si SI esta pero AGENT_FILES_ROOT esta vacio
-- ese segundo caso es el que de verdad importa (ver
src/tools/file_tools.py): pedir la tool sin haber configurado una raiz
nunca debe darla."""
import src.services.agent_service as agent_service


def _nombres(tools):
    return [t.name for t in tools]


def test_leer_fichero_no_aparece_si_no_esta_en_enabled_tools(monkeypatch):
    monkeypatch.setattr(agent_service.cfg, "AGENT_FILES_ROOT", "/algun/sitio")

    tools = agent_service.AgentService._build_tools(None, {}, ["rag"])

    assert "leer_fichero" not in _nombres(tools)


def test_leer_fichero_no_aparece_si_la_raiz_esta_vacia_aunque_este_pedida(monkeypatch):
    """El caso critico: pedir la tool no basta si no hay raiz configurada."""
    monkeypatch.setattr(agent_service.cfg, "AGENT_FILES_ROOT", "")

    tools = agent_service.AgentService._build_tools(None, {}, ["leer_fichero"])

    assert "leer_fichero" not in _nombres(tools)


def test_leer_fichero_aparece_si_esta_pedida_y_hay_raiz_configurada(tmp_path, monkeypatch):
    monkeypatch.setattr(agent_service.cfg, "AGENT_FILES_ROOT", str(tmp_path))

    tools = agent_service.AgentService._build_tools(None, {}, ["leer_fichero"])

    assert "leer_fichero" in _nombres(tools)


def test_guardar_nota_aparece_si_esta_pedida():
    tools = agent_service.AgentService._build_tools(None, {}, ["guardar_nota"])

    assert "guardar_nota" in _nombres(tools)


def test_guardar_nota_no_aparece_si_no_esta_pedida():
    tools = agent_service.AgentService._build_tools(None, {}, ["rag"])

    assert "guardar_nota" not in _nombres(tools)


def test_ninguna_tool_nueva_aparece_por_defecto_con_las_herramientas_clasicas():
    """Los defaults de la UI no cambian: solo rag/web_search/web_fetch."""
    tools = agent_service.AgentService._build_tools(None, {}, ["rag", "web_search", "web_fetch"])

    nombres = _nombres(tools)
    assert "leer_fichero" not in nombres
    assert "guardar_nota" not in nombres
