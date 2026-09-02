"""Validaciones de formato para datos de entrada de usuarios."""
import re

PATRON_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")


def validar_email(direccion):
    """Devuelve True si la direccion tiene forma de email valida."""
    return bool(PATRON_EMAIL.match(direccion or ""))


def validar_nif(nif):
    """Valida el formato de un NIF espanol: 8 digitos y una letra de control."""
    if not nif or len(nif) != 9:
        return False
    numero, letra = nif[:8], nif[8].upper()
    if not numero.isdigit():
        return False
    letras = "TRWAGMYFPDXBNJZSQVHLCKE"
    return letras[int(numero) % 23] == letra


def validar_longitud(texto, minimo=1, maximo=255):
    """Comprueba que la longitud de texto esta dentro del rango permitido."""
    return minimo <= len(texto or "") <= maximo


def validar_telefono(numero):
    """Acepta numeros de telefono espanoles de 9 digitos, con o sin prefijo +34."""
    limpio = numero.replace(" ", "").replace("+34", "")
    return limpio.isdigit() and len(limpio) == 9


class ErrorDeValidacion(Exception):
    """Se lanza cuando un campo no supera las validaciones configuradas."""

    def __init__(self, campo, motivo):
        self.campo = campo
        self.motivo = motivo
        super().__init__(f"{campo}: {motivo}")
