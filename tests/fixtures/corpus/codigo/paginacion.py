"""Utilidades para paginar resultados de consultas grandes."""


def paginar_resultados(elementos, pagina=1, tamano_pagina=20):
    """Devuelve la porcion de elementos correspondiente a la pagina pedida."""
    if pagina < 1:
        raise ValueError("la pagina debe ser mayor o igual a 1")
    inicio = (pagina - 1) * tamano_pagina
    fin = inicio + tamano_pagina
    return elementos[inicio:fin]


def total_de_paginas(total_elementos, tamano_pagina=20):
    """Calcula cuantas paginas hacen falta para mostrar total_elementos."""
    if tamano_pagina <= 0:
        raise ValueError("tamano_pagina debe ser mayor que cero")
    return (total_elementos + tamano_pagina - 1) // tamano_pagina


class CursorDePaginacion:
    """Pagina por cursor opaco en lugar de por numero de pagina.

    Util cuando la coleccion cambia entre peticiones y la paginacion por
    indice numerico produciria elementos repetidos o saltados al insertar
    o eliminar elementos entre una pagina y la siguiente.
    """

    def __init__(self, elementos, tamano_pagina=20):
        self._elementos = elementos
        self._tamano_pagina = tamano_pagina

    def pagina_desde(self, cursor=0):
        """Devuelve la siguiente porcion de elementos y el cursor siguiente."""
        siguientes = self._elementos[cursor:cursor + self._tamano_pagina]
        siguiente_cursor = cursor + len(siguientes)
        return siguientes, siguiente_cursor

    def hay_mas(self, cursor):
        return cursor < len(self._elementos)
