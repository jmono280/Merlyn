"""Cache en memoria con politica de expulsion LRU (menos usado recientemente)."""
from collections import OrderedDict


class CacheLRU:
    """Mantiene como maximo capacidad elementos, descartando el menos usado.

    A diferencia de una cache con expiracion por tiempo, aqui no importa
    cuanto tiempo lleva una entrada guardada, sino cuando fue accedida por
    ultima vez: al superar la capacidad se descarta la menos reciente.
    """

    def __init__(self, capacidad=128):
        self._capacidad = capacidad
        self._orden = OrderedDict()

    def guardar_en_cache(self, clave, valor):
        """Inserta o actualiza clave, marcandola como la mas reciente."""
        if clave in self._orden:
            self._orden.move_to_end(clave)
        self._orden[clave] = valor
        if len(self._orden) > self._capacidad:
            self._orden.popitem(last=False)

    def leer(self, clave):
        """Devuelve el valor de clave y la marca como recien usada, o None."""
        if clave not in self._orden:
            return None
        self._orden.move_to_end(clave)
        return self._orden[clave]

    def vaciar(self):
        """Reinicia el orden de uso descartando el contenido acumulado por capacidad."""
        self._orden.clear()

    def tamano_actual(self):
        return len(self._orden)

    def claves_mas_antiguas(self, n=1):
        """Devuelve las n claves con menos uso reciente, sin eliminarlas."""
        return list(self._orden.keys())[:n]
