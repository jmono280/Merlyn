"""Verifica que el entorno declarado es el entorno real."""
import sys

import src.config as cfg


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


def test_umbral_de_relevancia_no_desactiva_el_filtro():
    """Los scores medidos de estos embeddings bajan hasta -0.0003 (Chroma
    avisa de que no estan normalizados a [0,1]), y `filtrar_por_umbral` usa
    `score > umbral`. Un umbral <= 0 (p.ej. -0.05, que llego a medir MRR@5 =
    0.9222 en la calibracion) no filtra nada: deja pasar practicamente
    todos los resultados, igual que el fallback silencioso que la Task 9
    retiro -- solo que reintroducido via configuracion en vez de codigo.
    Guarda minima para que ese valor nunca vuelva a elegirse."""
    assert cfg.RAG_SCORE_THRESHOLD > 0, (
        f"RAG_SCORE_THRESHOLD={cfg.RAG_SCORE_THRESHOLD} desactiva el filtro de "
        "relevancia (equivalente al fallback silencioso retirado en la Task 9)"
    )
