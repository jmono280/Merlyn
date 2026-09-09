"""La memoria del aprendizaje: que fallas, cuanto y desde cuando.

Base propia (~/.merlyn/ingles/progreso.db), separada de chat_history.db a
proposito. El historial dice *que se dijo*; esto dice *que sabes*. Son dos
cosas con vidas distintas: borrar una conversacion no puede costarte meses
de progreso.

Sin Streamlit: lo vigila tests/unit/test_capas.py.
"""
import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path

import src.config as cfg
from src.services.ingles.modelos import Correccion, NIVELES, Perfil

# Con que nivel se habla a alguien de quien todavia no se sabe nada. A2 y no
# A1 porque empezar demasiado abajo aburre a casi cualquiera que ya haya
# estudiado ingles alguna vez, y subir es mas facil que bajar.
NIVEL_DE_PARTIDA = "A2"

# Cuantas sesiones cerradas entran en la mediana del nivel. Suficientes para
# que una tarde mala no te baje de golpe, pocas para que el nivel siga
# reflejando como estas ahora y no como estabas en marzo.
SESIONES_PARA_EL_NIVEL = 5

# Cuantas reglas devuelve el perfil. prompt_de_conversacion usa las tres primeras.
PEORES_EN_EL_PERFIL = 5


def mediana_de_niveles(niveles) -> str | None:
    """Mediana de una lista de niveles del MCER, o None si no hay ninguno valido.

    Mediana y no ultimo valor: un turno atipico -- copiaste una frase de un
    README -- no puede subirte a C1. Con un numero par de muestras se toma el
    menor de los dos centrales, deliberadamente conservador: mas vale quedarse
    corto que hablarle al alumno por encima de lo que entiende.
    """
    posiciones = sorted(NIVELES.index(n) for n in niveles if n in NIVELES)
    if not posiciones:
        return None
    return NIVELES[posiciones[(len(posiciones) - 1) // 2]]


class ProgresoDB:
    def __init__(self, db_path=None):
        self.db_path = Path(db_path if db_path is not None else cfg.INGLES_DB)
        # La carpeta no existe la primera vez que se arranca la app.
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _conectar(self):
        return sqlite3.connect(self.db_path)

    def _init_db(self):
        with self._conectar() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS errores (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    regla        TEXT NOT NULL,
                    tipo         TEXT NOT NULL,
                    original     TEXT NOT NULL,
                    correccion   TEXT NOT NULL,
                    explicacion  TEXT NOT NULL,
                    confianza    REAL NOT NULL,
                    regla_cruda  TEXT NOT NULL DEFAULT '',
                    origen       TEXT NOT NULL DEFAULT 'teclado',
                    contado      INTEGER NOT NULL DEFAULT 1,
                    sesion_id    INTEGER,
                    timestamp    REAL NOT NULL
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS dominio (
                    regla          TEXT PRIMARY KEY,
                    tipo           TEXT NOT NULL,
                    aciertos       INTEGER NOT NULL DEFAULT 0,
                    fallos         INTEGER NOT NULL DEFAULT 0,
                    ultimo_fallo   REAL,
                    proximo_repaso REAL
                )
            ''')
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS sesiones (
                    id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    modo           TEXT NOT NULL,
                    inicio         REAL NOT NULL,
                    fin            REAL,
                    turnos         INTEGER NOT NULL DEFAULT 0,
                    nivel_estimado TEXT
                )
            ''')
            # Migracion: la columna llego con el catalogo cerrado de reglas,
            # despues de que ya existieran bases en ~/.merlyn/ingles/.
            cursor.execute("PRAGMA table_info(errores)")
            columnas = [fila[1] for fila in cursor.fetchall()]
            if "regla_cruda" not in columnas:
                cursor.execute(
                    "ALTER TABLE errores ADD COLUMN regla_cruda TEXT NOT NULL DEFAULT ''"
                )

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_errores_regla ON errores(regla)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_errores_tiempo ON errores(timestamp)")

    # ── Sesiones ──────────────────────────────────────────────────────────────

    def abrir_sesion(self, modo: str, inicio: float | None = None) -> int:
        with self._conectar() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO sesiones (modo, inicio) VALUES (?, ?)",
                (modo, inicio if inicio is not None else time.time()),
            )
            return cursor.lastrowid

    def cerrar_sesion(self, sesion_id: int, niveles=(), fin: float | None = None):
        """Cierra la sesion y le asigna la mediana de los niveles de sus turnos."""
        with self._conectar() as conn:
            conn.execute(
                "UPDATE sesiones SET fin = ?, nivel_estimado = ? WHERE id = ?",
                (
                    fin if fin is not None else time.time(),
                    mediana_de_niveles(niveles),
                    sesion_id,
                ),
            )

    def turnos_de(self, sesion_id: int) -> int:
        with self._conectar() as conn:
            fila = conn.execute(
                "SELECT turnos FROM sesiones WHERE id = ?", (sesion_id,)
            ).fetchone()
            return fila[0] if fila else 0

    # ── Registro ──────────────────────────────────────────────────────────────

    def registrar(
        self,
        correccion: Correccion,
        sesion_id: int | None = None,
        origen: str = "teclado",
        umbral: float | None = None,
    ) -> int:
        """Guarda los errores del turno y devuelve cuantos entraron en `dominio`.

        Todos se guardan en `errores` para poder enseñarlos; solo los que
        superan el umbral de confianza cuentan en `dominio`, que es de donde
        salen el perfil y el panel.
        """
        if umbral is None:
            umbral = cfg.INGLES_CONFIANZA_MINIMA
        ahora = time.time()
        contados = 0

        with self._conectar() as conn:
            cursor = conn.cursor()
            for error in correccion.errores:
                cuenta = error.confianza >= umbral
                cursor.execute(
                    "INSERT INTO errores (regla, tipo, original, correccion, "
                    "explicacion, confianza, regla_cruda, origen, contado, "
                    "sesion_id, timestamp) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (error.regla, error.tipo, error.original, error.correccion,
                     error.explicacion, error.confianza, error.regla_cruda,
                     origen, int(cuenta), sesion_id, ahora),
                )
                if not cuenta:
                    continue
                cursor.execute(
                    "INSERT INTO dominio (regla, tipo, fallos, ultimo_fallo) "
                    "VALUES (?, ?, 1, ?) "
                    "ON CONFLICT(regla) DO UPDATE SET "
                    "  fallos = fallos + 1, ultimo_fallo = excluded.ultimo_fallo",
                    (error.regla, error.tipo, ahora),
                )
                contados += 1

            # Un turno cuenta aunque no tenga ni un error: es practica igual.
            if sesion_id is not None:
                cursor.execute(
                    "UPDATE sesiones SET turnos = turnos + 1 WHERE id = ?",
                    (sesion_id,),
                )
        return contados

    # ── Lectura ───────────────────────────────────────────────────────────────

    def reglas_crudas_frecuentes(self, limite: int = 10):
        """Que nombres propuso el modelo y no estaban en el catalogo.

        Es la lista de candidatos a añadir a taxonomia.py, con datos reales:
        si "otro" engorda, aqui se ve de que esta hecho.
        """
        with self._conectar() as conn:
            filas = conn.execute(
                "SELECT regla_cruda, COUNT(*) FROM errores "
                "WHERE regla_cruda != '' GROUP BY regla_cruda "
                "ORDER BY COUNT(*) DESC LIMIT ?",
                (limite,),
            ).fetchall()
        return tuple((nombre, n) for nombre, n in filas)

    def contar_errores_guardados(self) -> int:
        """Todos los de la tabla, incluidos los que no cuentan por confianza."""
        with self._conectar() as conn:
            return conn.execute("SELECT COUNT(*) FROM errores").fetchone()[0]

    def peores(self, limite: int = PEORES_EN_EL_PERFIL):
        """Las reglas mas falladas, de mas a menos.

        prompt_de_conversacion toma las tres primeras sin volver a ordenar, asi que
        el orden es parte del contrato: si se perdiera, el tutor dirigiria la
        practica al fallo equivocado y nadie se enteraria.
        """
        with self._conectar() as conn:
            filas = conn.execute(
                "SELECT regla, fallos FROM dominio WHERE fallos > 0 "
                "ORDER BY fallos DESC, regla ASC LIMIT ?",
                (limite,),
            ).fetchall()
        return tuple((regla, fallos) for regla, fallos in filas)

    def nivel(self) -> str:
        with self._conectar() as conn:
            filas = conn.execute(
                "SELECT nivel_estimado FROM sesiones "
                "WHERE nivel_estimado IS NOT NULL "
                "ORDER BY COALESCE(fin, inicio) DESC LIMIT ?",
                (SESIONES_PARA_EL_NIVEL,),
            ).fetchall()
        return mediana_de_niveles([f[0] for f in filas]) or NIVEL_DE_PARTIDA

    def dias_racha(self, hoy: date | None = None) -> int:
        """Dias consecutivos con practica, contando hacia atras.

        Se admite empezar en ayer: si la racha se rompiera a las 00:00, antes
        de haber tenido ocasion de practicar, el contador desanimaria justo el
        dia que hay que volver.
        """
        hoy = hoy or date.today()
        with self._conectar() as conn:
            marcas = conn.execute(
                "SELECT COALESCE(fin, inicio) FROM sesiones"
            ).fetchall()
        dias = {date.fromtimestamp(m[0]) for m in marcas if m[0] is not None}
        if not dias:
            return 0

        ayer = hoy - timedelta(days=1)
        if hoy in dias:
            cursor = hoy
        elif ayer in dias:
            cursor = ayer
        else:
            return 0

        racha = 0
        while cursor in dias:
            racha += 1
            cursor -= timedelta(days=1)
        return racha

    def perfil(self, hoy: date | None = None) -> Perfil:
        with self._conectar() as conn:
            total = conn.execute(
                "SELECT COALESCE(SUM(fallos), 0) FROM dominio"
            ).fetchone()[0]
        return Perfil(
            nivel=self.nivel(),
            peores=self.peores(),
            total_errores=total,
            dias_racha=self.dias_racha(hoy=hoy),
        )
