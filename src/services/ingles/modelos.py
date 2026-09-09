"""Contratos del profesor de ingles: lo que viaja entre el corrector, el
perfil, el tutor y la interfaz.

Sin dependencias mas alla de la libreria estandar, y sin Streamlit -- lo
vigila tests/unit/test_capas.py, que desde el commit a173b31 tambien mira
dentro de los subpaquetes de src/services/.
"""
from dataclasses import dataclass

# Niveles del Marco Comun Europeo, de menor a mayor. El orden importa: es lo
# que permite ordenar y sacar la mediana en progreso.nivel_estimado().
NIVELES = ("A1", "A2", "B1", "B2", "C1", "C2")

# Familias de error. Se fijan aqui, y no se dejan al criterio del modelo en
# cada llamada, para que el panel pueda agrupar por tipo sin acabar con
# veinte sinonimos de "gramatica".
# "otro" es el cajon de sastre: si el modelo devuelve un tipo que no esta en
# la lista (p.ej. "grammar" en ingles), el error se conserva ahi en vez de
# descartarse. Perder un fallo real por un matiz de nomenclatura seria tirar
# aprendizaje; inventarle un tipo seria peor.
TIPOS = ("gramatica", "vocabulario", "preposicion", "orden", "registro", "otro")


@dataclass(frozen=True)
class Error:
    """Un fallo concreto, ya identificado con una regla reutilizable.

    `regla` es un identificador estable (past_simple_irregular), no una
    frase: es lo unico que permite contar el mismo fallo a lo largo de los
    meses y graficarlo. Si aqui llegara prosa, el perfil dejaria de poder
    medir nada.
    """
    regla: str
    tipo: str
    original: str
    correccion: str
    explicacion: str
    confianza: float
    # Lo que el modelo propuso cuando no encaja en el catalogo cerrado
    # (taxonomia.py). Vacio si la regla ya era canonica. Sirve para ver que
    # se esta acumulando en "otro" y ampliar el catalogo con datos reales.
    regla_cruda: str = ""


@dataclass(frozen=True)
class Correccion:
    """El veredicto del corrector sobre un turno del alumno.

    Frozen y con `errores` en tupla, igual que Hit en retrieval.py: es un
    dato observado, no un objeto que nadie deba retocar despues. Congelar el
    dataclass no bastaria si dentro hubiera una lista -- se podria hacer
    .errores.append() sin que nadie protestara -- y entonces lo guardado en
    progreso.db podria dejar de coincidir con lo que se le enseño al alumno.
    """
    texto_corregido: str
    errores: tuple[Error, ...]
    nivel_estimado: str
    fortalezas: tuple[str, ...]
    mejora: str


@dataclass(frozen=True)
class Perfil:
    """Lo que el sistema sabe del alumno. Se deriva de progreso.db.

    `peores` viene ordenado de mas fallos a menos, porque prompt_del_tutor
    toma los tres primeros sin volver a ordenar.
    """
    nivel: str
    peores: tuple[tuple[str, int], ...]   # (regla, fallos)
    total_errores: int
    dias_racha: int


@dataclass(frozen=True)
class Semilla:
    """Con que arranca un turno. Lo unico que distingue a los cuatro modos.

    La correccion, el perfil y la adaptacion del tutor son identicos en los
    cuatro; solo cambia como se abre.
    """
    modo: str            # escenario|documento|texto_pegado|ejercicio
    instruccion: str
    material: str = ""
    fuente: str = ""     # el localizador del corpus, solo en modo documento


@dataclass
class ResultadoTurnoIngles:
    """Lo que produjo un turno. Mutable a proposito: se va rellenando.

    `correccion` admite None porque un fallo del corrector no puede tumbar
    la conversacion: se sigue hablando y se avisa.
    """
    respuesta_tutor: str = ""
    correccion: Correccion | None = None
    aviso: str = ""
