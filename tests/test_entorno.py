"""Verifica que el entorno declarado es el entorno real."""
import sys


def test_dependencias_de_recuperacion_disponibles():
    """rank_bm25 y pyyaml son necesarios para la busqueda hibrida y el set dorado."""
    import rank_bm25  # noqa: F401
    import yaml       # noqa: F401


def test_version_de_python_coincide_con_la_declarada():
    declarada = open(".python-version").read().strip()
    real = f"{sys.version_info.major}.{sys.version_info.minor}"
    assert declarada.startswith(real), (
        f".python-version declara {declarada} pero el interprete es {real}"
    )


def test_fusion_no_depende_de_langchain_deprecado():
    """Las piezas sunset/deprecadas no deben acabar en el arbol de imports."""
    import src.services.vectors  # noqa: F401
    assert "langchain_classic" not in sys.modules
