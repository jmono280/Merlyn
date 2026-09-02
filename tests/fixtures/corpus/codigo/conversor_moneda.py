"""Conversion entre divisas usando tipos de cambio fijos de referencia."""

TIPOS_DE_CAMBIO = {
    "USD": 1.08,
    "GBP": 0.86,
    "JPY": 163.50,
}


def convertir_a_euros(cantidad, moneda_origen):
    """Convierte cantidad desde moneda_origen a euros usando el tipo fijo."""
    if moneda_origen == "EUR":
        return cantidad
    if moneda_origen not in TIPOS_DE_CAMBIO:
        raise ValueError(f"moneda no soportada: {moneda_origen}")
    return round(cantidad / TIPOS_DE_CAMBIO[moneda_origen], 2)


def convertir_desde_euros(cantidad_euros, moneda_destino):
    """Convierte una cantidad en euros a moneda_destino."""
    if moneda_destino == "EUR":
        return cantidad_euros
    if moneda_destino not in TIPOS_DE_CAMBIO:
        raise ValueError(f"moneda no soportada: {moneda_destino}")
    return round(cantidad_euros * TIPOS_DE_CAMBIO[moneda_destino], 2)


def monedas_soportadas():
    """Lista las monedas para las que hay tipo de cambio configurado."""
    return sorted(TIPOS_DE_CAMBIO.keys()) + ["EUR"]


class TipoDeCambioNoDisponible(Exception):
    """Se lanza cuando se pide convertir una moneda sin tipo de cambio configurado."""
    pass
