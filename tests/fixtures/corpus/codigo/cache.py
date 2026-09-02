"""Cache en memoria con expiracion por tiempo."""
import time


class CacheExpirable:
    def __init__(self, ttl_segundos=300):
        self._ttl = ttl_segundos
        self._datos = {}

    def guardar(self, clave, valor):
        self._datos[clave] = (valor, time.time())

    def obtener_si_vigente(self, clave):
        """Devuelve el valor si no ha expirado, o None si expiro o no existe."""
        if clave not in self._datos:
            return None
        valor, guardado_en = self._datos[clave]
        if time.time() - guardado_en > self._ttl:
            del self._datos[clave]
            return None
        return valor

    def invalidar_todo(self):
        self._datos.clear()
