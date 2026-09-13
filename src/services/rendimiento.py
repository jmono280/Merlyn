"""Almacen de metricas de velocidad: una fila por llamada, resumen por modelo.

Persiste en ~/.merlyn/rendimiento.db, junto a ejecuciones/ e ingles/. Lo que
justifica que persista es poder comparar un modelo probado hoy con otro
probado mañana, sin tener que evaluarlos todos de una sentada.

**Mediana y no media**, en todas las columnas de velocidad: una sola llamada
lenta porque el sistema entro en swap hundiria el numero de un modelo para
siempre. El coste es la excepcion -- ahi lo que se quiere saber es el total
gastado, no el tipico.

Sin Streamlit: lo vigila tests/unit/test_capas.py.
"""
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import src.config as cfg
from src.services.metricas_modelo import MetricasLlamada

# Por debajo de esto, la mediana es ruido disfrazado de dato y la interfaz
# debe decirlo en vez de presentarlo como una medicion.
MINIMO_PARA_FIARSE = 5


def mediana(valores):
    """Mediana de los valores que existan, o None si no hay ninguno.

    Descarta los None en vez de contarlos como cero: un hueco significa "no
    hay dato", y un cero hundiria el resultado.
    """
    limpios = sorted(v for v in valores if isinstance(v, (int, float))
                     and not isinstance(v, bool))
    if not limpios:
        return None
    mitad = len(limpios) // 2
    if len(limpios) % 2:
        return limpios[mitad]
    return (limpios[mitad - 1] + limpios[mitad]) / 2


def _maximo(valores):
    """El mayor de los valores que existan, o None si no hay ninguno."""
    limpios = [v for v in valores if isinstance(v, (int, float))
               and not isinstance(v, bool)]
    return max(limpios) if limpios else None


@dataclass(frozen=True)
class ResumenModelo:
    proveedor: str
    modelo: str
    llamadas: int
    total_s: float | None
    carga_s: float | None
    prompt_tok_s: float | None
    gen_tok_s: float | None
    coste_total: float | None
    medido_en_cliente: bool
    fiable: bool


class RendimientoDB:
    def __init__(self, db_path=None):
        self.db_path = Path(db_path if db_path is not None else cfg.RENDIMIENTO_DB)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _conectar(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        with self._conectar() as conn:
            conn.execute('''
                CREATE TABLE IF NOT EXISTS llamadas (
                    id                INTEGER PRIMARY KEY AUTOINCREMENT,
                    proveedor         TEXT NOT NULL,
                    modelo            TEXT NOT NULL,
                    total_s           REAL,
                    carga_s           REAL,
                    prompt_tokens     INTEGER,
                    prompt_tok_s      REAL,
                    gen_tokens        INTEGER,
                    gen_tok_s         REAL,
                    coste             REAL,
                    medido_en_cliente INTEGER NOT NULL DEFAULT 0,
                    timestamp         REAL NOT NULL
                )
            ''')
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_llamadas_modelo ON llamadas(modelo)"
            )

    def registrar(self, metricas: MetricasLlamada | None) -> None:
        """Guarda una llamada. Un None se ignora en silencio.

        extraer() devuelve None cuando no hay nada aprovechable, y registrar
        una fila de ceros contaminaria las medianas de todo el modelo.
        """
        if metricas is None:
            return
        with self._conectar() as conn:
            conn.execute(
                "INSERT INTO llamadas (proveedor, modelo, total_s, carga_s, "
                "prompt_tokens, prompt_tok_s, gen_tokens, gen_tok_s, coste, "
                "medido_en_cliente, timestamp) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (metricas.proveedor, metricas.modelo, metricas.total_s,
                 metricas.carga_s, metricas.prompt_tokens, metricas.prompt_tok_s,
                 metricas.gen_tokens, metricas.gen_tok_s, metricas.coste,
                 int(metricas.medido_en_cliente), metricas.timestamp),
            )

    def resumen(self):
        """Una fila por modelo, del mas rapido al mas lento.

        Los modelos sin velocidad medible van al final: no son "los mas
        lentos", es que no se sabe, y colocarlos arriba seria mentir.
        """
        with self._conectar() as conn:
            filas = conn.execute(
                "SELECT proveedor, modelo, total_s, carga_s, prompt_tok_s, "
                "gen_tok_s, coste, medido_en_cliente FROM llamadas"
            ).fetchall()

        por_modelo: dict = {}
        for prov, modelo, total, carga, p_tasa, g_tasa, coste, cliente in filas:
            grupo = por_modelo.setdefault(modelo, {
                "proveedor": prov, "total": [], "carga": [], "prompt": [],
                "gen": [], "coste": [], "cliente": False,
            })
            grupo["total"].append(total)
            grupo["carga"].append(carga)
            grupo["prompt"].append(p_tasa)
            grupo["gen"].append(g_tasa)
            if coste is not None:
                grupo["coste"].append(coste)
            grupo["cliente"] = grupo["cliente"] or bool(cliente)

        resumenes = [
            ResumenModelo(
                proveedor=g["proveedor"],
                modelo=modelo,
                llamadas=len(g["total"]),
                total_s=mediana(g["total"]),
                # El maximo, no la mediana. Medido el 2026-09-13 con
                # gemma3:4b: la carga real fue 3.7s y las dos llamadas
                # siguientes, ya con el modelo en RAM, informaron de 0.3s.
                # La mediana de [3.7, 0.3, 0.3] es 0.3 y enterraba el unico
                # dato que era una carga de verdad. Cargar es lo que tardo
                # cuando de verdad cargo.
                carga_s=_maximo(g["carga"]),
                prompt_tok_s=mediana(g["prompt"]),
                gen_tok_s=mediana(g["gen"]),
                # El coste se suma: interesa cuanto llevas gastado, no el
                # gasto tipico de una llamada.
                coste_total=sum(g["coste"]) if g["coste"] else None,
                medido_en_cliente=g["cliente"],
                fiable=len(g["total"]) >= MINIMO_PARA_FIARSE,
            )
            for modelo, g in por_modelo.items()
        ]
        # None al final: -inf los pondria arriba, y "no se sabe" no es "lento".
        resumenes.sort(
            key=lambda r: (r.gen_tok_s is None, -(r.gen_tok_s or 0))
        )
        return tuple(resumenes)

    def borrar(self, modelo: str | None = None) -> None:
        """Borra todo, o solo un modelo para repetir su evaluacion."""
        with self._conectar() as conn:
            if modelo is None:
                conn.execute("DELETE FROM llamadas")
            else:
                conn.execute("DELETE FROM llamadas WHERE modelo = ?", (modelo,))
