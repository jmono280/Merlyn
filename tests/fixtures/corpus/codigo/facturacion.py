"""Calculo de importes de factura con impuestos y descuentos."""


def aplicar_descuento_por_volumen(importe, unidades):
    """Descuento del 5% a partir de 50 unidades, 12% a partir de 200."""
    if unidades >= 200:
        return importe * 0.88
    if unidades >= 50:
        return importe * 0.95
    return importe


def calcular_total_con_iva(base_imponible, tipo_iva=0.21):
    return round(base_imponible * (1 + tipo_iva), 2)
