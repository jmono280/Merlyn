"""Los contratos del profesor de ingles.

modelos.py es casi pura declaracion, asi que aqui solo se fijan las dos
propiedades que si cambiarian el comportamiento si se perdieran: que el
registro de una correccion no se pueda mutar despues de crearlo, y que un
turno sin correccion sea representable.
"""
import dataclasses

import pytest

from src.services.ingles.modelos import (
    Correccion,
    Error,
    Perfil,
    ResultadoTurnoIngles,
    Semilla,
)


def un_error(**cambios):
    campos = {
        "regla": "past_simple_irregular",
        "tipo": "gramatica",
        "original": "I go yesterday",
        "correccion": "I went yesterday",
        "explicacion": "El pasado de 'go' es 'went'.",
        "confianza": 0.95,
    }
    campos.update(cambios)
    return Error(**campos)


def una_correccion(**cambios):
    campos = {
        "texto_corregido": "I went yesterday.",
        "errores": (un_error(),),
        "nivel_estimado": "B1",
        "fortalezas": ("Buen orden de palabras", "Vocabulario variado"),
        "mejora": "Repasa los pasados irregulares.",
    }
    campos.update(cambios)
    return Correccion(**campos)


# ─── Inmutabilidad ────────────────────────────────────────────────────────────
# Igual que Hit en retrieval.py: una correccion es un dato observado, no un
# objeto que nadie deba retocar despues. Si se pudiera mutar, lo que se guarda
# en progreso.db podria dejar de coincidir con lo que se le enseño al alumno.


@pytest.mark.parametrize("construir, campo, valor", [
    (un_error, "confianza", 0.1),
    (un_error, "regla", "otra_cosa"),
    (una_correccion, "nivel_estimado", "C2"),
])
def test_una_correccion_no_se_puede_retocar_despues(construir, campo, valor):
    objeto = construir()

    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(objeto, campo, valor)


def test_los_errores_de_una_correccion_son_una_tupla_no_una_lista():
    """Congelar el dataclass no basta si dentro hay una lista: se podria
    hacer correccion.errores.append(...) sin que nadie proteste."""
    assert isinstance(una_correccion().errores, tuple)


# ─── Semilla ──────────────────────────────────────────────────────────────────


def test_una_semilla_no_necesita_material_ni_fuente():
    """El modo escenario trae el material dentro de la instruccion; el modo
    documento es el unico que cita una fuente."""
    semilla = Semilla(modo="escenario", instruccion="Eres un agente de aduanas.")

    assert semilla.material == ""
    assert semilla.fuente == ""


# ─── Perfil ───────────────────────────────────────────────────────────────────


def test_un_perfil_del_primer_dia_es_representable():
    """Sin errores todavia. prompt_del_tutor tiene que poder construirse con
    esto, asi que no puede exigir peores no vacio."""
    perfil = Perfil(nivel="A2", peores=(), total_errores=0, dias_racha=0)

    assert perfil.peores == ()
    assert perfil.nivel == "A2"


# ─── Resultado del turno ──────────────────────────────────────────────────────


def test_un_turno_sin_correccion_es_representable():
    """Si el corrector falla, la conversacion tiene que poder continuar con un
    aviso en vez de caerse: por eso correccion admite None."""
    resultado = ResultadoTurnoIngles(
        respuesta_tutor="Tell me more about that.",
        correccion=None,
        aviso="El corrector no devolvio JSON valido.",
    )

    assert resultado.correccion is None
    assert resultado.aviso
