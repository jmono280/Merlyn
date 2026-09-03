"""Guarda que el corpus fijo de evaluacion no cambie de tamano en silencio.

El baseline de recuperacion solo es comparable entre mediciones si el
corpus que se mide es el mismo. Este instrumento ya ha derivado dos veces
(corpus insuficiente, luego corpus ampliado) sin que nada lo detectara.
Se comparan las listas de ficheros ORDENADAS, no solo los recuentos, para
que un fichero anadido y otro borrado no se cancelen entre si.
"""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CORPUS = RAIZ / "fixtures" / "corpus"

FICHEROS_NOTAS_ESPERADOS = sorted([
    "actualizacion-portal-clientes.md",
    "gastos-formacion.md",
    "gastos-material-oficina.md",
    "gastos-viaje-barcelona.md",
    "gastos-viaje-bilbao.md",
    "gastos-viaje-madrid.md",
    "gastos-viaje-sevilla.md",
    "gastos-viaje-valencia.md",
    "gastos-viaje.md",
    "politica-teletrabajo.md",
    "politica-vacaciones.md",
    "reunion-abril.md",
    "reunion-mayo.md",
    "reunion-seguimiento-marketing.md",
    "revision-presupuestos-ti.md",
    "revision-presupuestos.md",
])

FICHEROS_CODIGO_ESPERADOS = sorted([
    "cache.py",
    "cache_lru.py",
    "configuracion.py",
    "conversor_moneda.py",
    "facturacion.py",
    "limitador_tasa.py",
    "paginacion.py",
    "recargos.py",
    "reintentos.py",
    "validaciones.py",
])


def _nombres_de_ficheros(subcarpeta):
    """Nombres de fichero de la subcarpeta, sin dotfiles (Path.iterdir no
    filtra los metadatos AppleDouble que macOS deja al copiar, p.ej.
    ._foo.md, que harian parecer que el corpus cambio sin haber cambiado)."""
    return sorted(
        p.name for p in (CORPUS / subcarpeta).iterdir()
        if p.is_file() and not p.name.startswith(".")
    )


def test_notas_tiene_exactamente_los_16_ficheros_esperados():
    assert _nombres_de_ficheros("notas") == FICHEROS_NOTAS_ESPERADOS


def test_codigo_tiene_exactamente_los_10_ficheros_esperados():
    assert _nombres_de_ficheros("codigo") == FICHEROS_CODIGO_ESPERADOS
