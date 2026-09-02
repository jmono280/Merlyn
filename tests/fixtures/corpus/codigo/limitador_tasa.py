"""Limitador de tasa (rate limiting) basado en ventana deslizante."""
import time
from collections import deque


class LimitadorDeTasa:
    """Permite como maximo max_peticiones dentro de ventana_segundos."""

    def __init__(self, max_peticiones=100, ventana_segundos=60):
        self._max = max_peticiones
        self._ventana = ventana_segundos
        self._marcas = deque()

    def permitir(self):
        """Devuelve True si la peticion actual esta dentro del limite."""
        ahora = time.time()
        while self._marcas and ahora - self._marcas[0] > self._ventana:
            self._marcas.popleft()
        if len(self._marcas) >= self._max:
            return False
        self._marcas.append(ahora)
        return True

    def peticiones_restantes(self):
        """Numero de peticiones que quedan disponibles en la ventana actual."""
        ahora = time.time()
        while self._marcas and ahora - self._marcas[0] > self._ventana:
            self._marcas.popleft()
        return max(0, self._max - len(self._marcas))

    def tiempo_hasta_siguiente_hueco(self):
        """Segundos que faltan hasta que se libere una peticion en la ventana."""
        if not self._marcas:
            return 0.0
        return max(0.0, self._ventana - (time.time() - self._marcas[0]))


def limitar_por_cliente(limitadores, id_cliente, max_peticiones=100, ventana_segundos=60):
    """Obtiene o crea un LimitadorDeTasa individual por cliente."""
    if id_cliente not in limitadores:
        limitadores[id_cliente] = LimitadorDeTasa(max_peticiones, ventana_segundos)
    return limitadores[id_cliente]
