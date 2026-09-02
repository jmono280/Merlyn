"""Calculo de recargos por pago fuera de plazo."""
from datetime import timedelta


def calcular_recargo(importe, dias_de_retraso):
    """Recargo del 2% si hay retraso, mas 0.5% adicional por cada semana completa."""
    if dias_de_retraso <= 0:
        return 0.0
    semanas_completas = dias_de_retraso // 7
    porcentaje = 0.02 + 0.005 * semanas_completas
    return round(importe * porcentaje, 2)


def fecha_limite_de_pago(fecha_emision, dias_de_plazo=30):
    """Calcula la fecha limite de pago sumando dias_de_plazo a fecha_emision."""
    return fecha_emision + timedelta(days=dias_de_plazo)


def esta_en_mora(fecha_limite, fecha_actual):
    """Indica si fecha_actual ha superado fecha_limite de pago."""
    return fecha_actual > fecha_limite


def dias_de_retraso(fecha_limite, fecha_actual):
    """Numero de dias transcurridos desde fecha_limite hasta fecha_actual."""
    if fecha_actual <= fecha_limite:
        return 0
    return (fecha_actual - fecha_limite).days
