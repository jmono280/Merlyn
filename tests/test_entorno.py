"""Verifica que el entorno declarado es el entorno real."""
import sys


def test_dependencias_de_recuperacion_disponibles():
    """pyyaml es necesario para leer el set dorado de evaluacion.

    rank_bm25 se retiro de aqui: la busqueda hibrida (Tasks 7-8) se descarto
    (spec Sec. 2b) porque el corpus `codigo` ya mide MRR=1.0 con densa sola,
    asi que nada en el arbol de imports necesita rank_bm25.
    """
    import yaml  # noqa: F401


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
