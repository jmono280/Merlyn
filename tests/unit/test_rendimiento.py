"""El almacen de metricas: una fila por llamada, resumen por modelo.

Persiste en ~/.merlyn/rendimiento.db para poder comparar gemma3 de hoy con
deepseek-r1 de mañana sin hacerlo todo de una sentada.

Mediana y no media: una sola llamada lenta porque el sistema entro en swap
hundiria el numero de un modelo para siempre.
"""
import pytest

from src.services.metricas_modelo import MetricasLlamada
from src.services.rendimiento import MINIMO_PARA_FIARSE, RendimientoDB, mediana


def metrica(modelo="gemma3:4b", gen_tok_s=30.0, prompt_tok_s=140.0,
            carga_s=None, coste=None, proveedor="ollama", cliente=False, ts=1000.0):
    return MetricasLlamada(
        proveedor=proveedor, modelo=modelo, total_s=2.0, carga_s=carga_s,
        prompt_tokens=30, prompt_tok_s=prompt_tok_s,
        gen_tokens=50, gen_tok_s=gen_tok_s, coste=coste,
        medido_en_cliente=cliente, timestamp=ts,
    )


@pytest.fixture
def db(tmp_path):
    return RendimientoDB(tmp_path / "r.db")


# ─── Mediana ──────────────────────────────────────────────────────────────────


def test_la_mediana_aguanta_una_medicion_catastrofica():
    """El caso real: una llamada entra en swap y tarda diez veces mas. Con
    media, ese modelo queda marcado para siempre."""
    assert mediana([30.0, 31.0, 29.0, 30.5, 2.0]) == 30.0


def test_la_mediana_ignora_los_huecos():
    """None es "no hay dato", y no puede contar como un cero."""
    assert mediana([30.0, None, 32.0, None]) == 31.0


def test_sin_ningun_dato_la_mediana_no_inventa():
    assert mediana([]) is None
    assert mediana([None, None]) is None


def test_la_mediana_con_numero_par_promedia_los_dos_centrales():
    assert mediana([10.0, 20.0]) == 15.0


# ─── Registro y resumen ───────────────────────────────────────────────────────


def test_crear_la_base_dos_veces_no_rompe(tmp_path):
    ruta = tmp_path / "r.db"
    RendimientoDB(ruta)
    assert RendimientoDB(ruta).resumen() == ()


def test_registrar_none_no_hace_nada(db):
    """extraer() devuelve None cuando no hay dato aprovechable; el almacen
    tiene que tragarselo sin crear una fila de ceros."""
    db.registrar(None)

    assert db.resumen() == ()


def test_un_modelo_aparece_con_su_mediana(db):
    for v in (28.0, 30.0, 32.0):
        db.registrar(metrica(gen_tok_s=v))

    (fila,) = db.resumen()

    assert fila.modelo == "gemma3:4b"
    assert fila.llamadas == 3
    assert fila.gen_tok_s == 30.0


def test_cada_modelo_va_en_su_fila(db):
    db.registrar(metrica(modelo="gemma3:4b", gen_tok_s=31.0))
    db.registrar(metrica(modelo="llama3.2:latest", gen_tok_s=22.0))

    assert {f.modelo for f in db.resumen()} == {"gemma3:4b", "llama3.2:latest"}


def test_el_resumen_va_del_mas_rapido_al_mas_lento(db):
    db.registrar(metrica(modelo="lento", gen_tok_s=14.0))
    db.registrar(metrica(modelo="rapido", gen_tok_s=31.0))
    db.registrar(metrica(modelo="medio", gen_tok_s=22.0))

    assert [f.modelo for f in db.resumen()] == ["rapido", "medio", "lento"]


def test_un_modelo_sin_velocidad_medible_va_al_final(db):
    """OpenRouter sin reloj, por ejemplo. No es "el mas lento": es que no se
    sabe, y ponerlo arriba seria mentir."""
    db.registrar(metrica(modelo="sin_dato", gen_tok_s=None))
    db.registrar(metrica(modelo="con_dato", gen_tok_s=10.0))

    assert [f.modelo for f in db.resumen()] == ["con_dato", "sin_dato"]


# ─── La carga, que solo ocurre una vez ────────────────────────────────────────


def test_la_carga_se_queda_con_la_vez_que_de_verdad_cargo(db):
    """Solo la primera llamada carga el modelo; el resto lo encuentra en RAM
    y trae carga_s=None. La mediana de [4.1] es 4.1, no 0."""
    db.registrar(metrica(carga_s=4.1))
    for _ in range(10):
        db.registrar(metrica(carga_s=None))

    assert db.resumen()[0].carga_s == pytest.approx(4.1)


# ─── Coste ────────────────────────────────────────────────────────────────────


def test_el_coste_se_suma_no_se_promedia(db):
    """Lo que se quiere saber es cuanto llevas gastado con ese modelo."""
    for _ in range(3):
        db.registrar(metrica(modelo="gpt-4o-mini", proveedor="openrouter",
                             coste=4.05e-06, cliente=True))

    assert db.resumen()[0].coste_total == pytest.approx(3 * 4.05e-06)


def test_un_modelo_local_no_tiene_coste(db):
    db.registrar(metrica())

    assert db.resumen()[0].coste_total is None


# ─── Fiabilidad del dato ──────────────────────────────────────────────────────


def test_pocas_llamadas_se_marcan_como_poco_fiables(db):
    """Con dos llamadas, "31.8 tok/s" es ruido disfrazado de dato."""
    db.registrar(metrica(modelo="apenas_usado"))
    db.registrar(metrica(modelo="apenas_usado"))
    for _ in range(MINIMO_PARA_FIARSE):
        db.registrar(metrica(modelo="bien_usado"))

    por_modelo = {f.modelo: f for f in db.resumen()}

    assert por_modelo["apenas_usado"].fiable is False
    assert por_modelo["bien_usado"].fiable is True


def test_se_marca_lo_medido_desde_el_cliente(db):
    """Los tiempos de OpenRouter incluyen la red: no son comparables de
    frente con los de Ollama, y la tabla tiene que poder decirlo."""
    db.registrar(metrica(modelo="remoto", proveedor="openrouter", cliente=True))
    db.registrar(metrica(modelo="local"))

    por_modelo = {f.modelo: f for f in db.resumen()}

    assert por_modelo["remoto"].medido_en_cliente is True
    assert por_modelo["local"].medido_en_cliente is False


# ─── Borrado ──────────────────────────────────────────────────────────────────


def test_se_pueden_borrar_las_medidas(db):
    db.registrar(metrica())

    db.borrar()

    assert db.resumen() == ()


def test_se_puede_borrar_solo_un_modelo(db):
    """Para repetir la evaluacion de uno sin perder la de los demas."""
    db.registrar(metrica(modelo="a"))
    db.registrar(metrica(modelo="b"))

    db.borrar(modelo="a")

    assert [f.modelo for f in db.resumen()] == ["b"]


def test_la_carga_real_no_la_entierran_las_llamadas_posteriores():
    """Medido el 2026-09-13 contra gemma3:4b, y lo encontro esta prueba:

        vuelta 1: carga 3.7s   <- la carga de verdad
        vuelta 2: carga 0.3s   <- ya estaba en RAM
        vuelta 3: carga 0.3s
        mediana:  0.3s         <- la columna mentia

    Ollama informa de una load_duration pequeña pero no nula cuando el
    modelo ya esta residente. Con la mediana, dos llamadas "calientes"
    entierran la unica medicion que era una carga de verdad. Se toma el
    maximo: cargar es lo que tardo cuando de verdad cargo.
    """
    import pytest as _pytest
    from src.services.rendimiento import RendimientoDB
    import tempfile, pathlib

    db = RendimientoDB(pathlib.Path(tempfile.mkdtemp()) / "r.db")
    db.registrar(metrica(carga_s=3.7))
    db.registrar(metrica(carga_s=0.3))
    db.registrar(metrica(carga_s=0.3))

    assert db.resumen()[0].carga_s == _pytest.approx(3.7)
