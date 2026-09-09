"""El prompt del tutor.

Aqui vive el mecanismo de evolucion entero: la misma app, con el mismo
modelo, se comporta distinto segun lo que el alumno haya fallado antes. No
hay magia -- es una cadena construida desde la tabla `dominio`.

Y como el usuario puede editar la plantilla, la mitad de las pruebas van a
que una edicion desafortunada no pueda romper nada.
"""
from src.services.ingles.modelos import Perfil, Semilla
from src.services.ingles.conversacion import (
    HUECOS_QUE_ADAPTAN,
    PLANTILLA_POR_DEFECTO,
    huecos_ausentes,
    prompt_de_conversacion,
)

SEMILLA = Semilla(modo="escenario", instruccion="Eres un agente de aduanas.", material="")


def perfil(peores=(), nivel="B1"):
    return Perfil(nivel=nivel, peores=peores, total_errores=sum(n for _, n in peores),
                  dias_racha=1)


PEORES = (("past_simple_irregular", 7), ("preposicion_tiempo", 4),
          ("orden_adjetivos", 2), ("articulo_definido", 1))


# ─── Lo que hace que el tutor enseñe ──────────────────────────────────────────


def test_el_prompt_nombra_las_tres_reglas_mas_falladas():
    """Si dejara de hacerlo, la app seguiria funcionando perfectamente y el
    tutor dejaria de dirigir la practica. Es el peor tipo de fallo que puede
    tener esta funcion, y por eso tiene prueba propia."""
    texto = prompt_de_conversacion(perfil(PEORES), SEMILLA)

    assert "past_simple_irregular" in texto
    assert "preposicion_tiempo" in texto
    assert "orden_adjetivos" in texto


def test_el_prompt_no_abruma_con_la_cuarta_regla():
    """Tres es lo que cabe dirigir en una conversacion; mas es ruido."""
    assert "articulo_definido" not in prompt_de_conversacion(perfil(PEORES), SEMILLA)


def test_el_prompt_lleva_el_nivel_del_alumno():
    assert "B2" in prompt_de_conversacion(perfil(nivel="B2"), SEMILLA)


def test_el_prompt_le_prohibe_corregir():
    """Corregir es trabajo del corrector, en otra llamada y a otra
    temperatura. Un tutor que corrige mientras conversa hace las dos cosas
    mal."""
    assert "NO corrijas" in prompt_de_conversacion(perfil(PEORES), SEMILLA)


def test_el_prompt_incluye_la_semilla():
    texto = prompt_de_conversacion(perfil(), Semilla(
        modo="documento", instruccion="Explica esto en ingles:", material="Vulkan detecta la GPU."
    ))

    assert "Explica esto en ingles:" in texto
    assert "Vulkan detecta la GPU." in texto


def test_el_primer_dia_sin_errores_produce_un_prompt_valido():
    """Perfil vacio: no puede salir una frase rota del tipo 'practicar: .'"""
    texto = prompt_de_conversacion(perfil(), SEMILLA)

    assert texto.strip()
    assert "practicar: ." not in texto
    assert ", ." not in texto        # ni una enumeracion vacia


def test_el_prompt_por_defecto_no_deja_huecos_sin_rellenar():
    texto = prompt_de_conversacion(perfil(PEORES), SEMILLA)

    for hueco in ("{nivel}", "{debiles}", "{instruccion}", "{material}"):
        assert hueco not in texto


# ─── Plantillas editadas por el usuario ───────────────────────────────────────


def test_una_plantilla_propia_se_usa_tal_cual():
    texto = prompt_de_conversacion(perfil(PEORES), SEMILLA,
                             plantilla="Nivel {nivel}. Practica {debiles}.")

    assert texto.startswith("Nivel B1.")
    assert "past_simple_irregular" in texto


def test_una_plantilla_vacia_cae_en_la_de_por_defecto():
    for vacia in ("", "   ", "\n\n", None):
        texto = prompt_de_conversacion(perfil(PEORES), SEMILLA, plantilla=vacia)
        assert "NO corrijas" in texto


def test_un_hueco_inventado_no_tumba_la_sesion():
    """Un error de tecleo en Configuracion no puede reventar el turno. Con
    str.format a secas esto lanzaria KeyError."""
    texto = prompt_de_conversacion(perfil(PEORES), SEMILLA,
                             plantilla="Nivel {nivel}, algo {nivel_} mas.")

    assert "Nivel B1" in texto
    assert "{nivel_}" in texto      # se deja literal, no se inventa nada


def test_una_llave_suelta_no_tumba_la_sesion():
    """'{' sin cerrar hace que format_map lance ValueError."""
    texto = prompt_de_conversacion(perfil(PEORES), SEMILLA, plantilla="Nivel {nivel} y un { suelto")

    assert texto.strip()            # algo utilizable sale


def test_una_plantilla_irrecuperable_cae_en_la_de_por_defecto():
    texto = prompt_de_conversacion(perfil(PEORES), SEMILLA, plantilla="{")

    assert "NO corrijas" in texto


# ─── El aviso al guardar ──────────────────────────────────────────────────────


def test_se_detecta_una_plantilla_que_deja_de_adaptarse():
    """Sin {debiles} el tutor conversa igual de bien y deja de enseñar. La UI
    tiene que poder avisarlo."""
    assert huecos_ausentes("Nivel {nivel}. {instruccion} {material}") == {"debiles"}


def test_la_plantilla_por_defecto_no_tiene_huecos_ausentes():
    assert huecos_ausentes(PLANTILLA_POR_DEFECTO) == set()


def test_solo_se_vigilan_los_huecos_que_adaptan():
    """Quitar {material} es una decision de estilo; quitar {debiles} apaga el
    aprendizaje. Solo lo segundo merece un aviso."""
    assert huecos_ausentes("{nivel} {debiles}") == set()
    assert HUECOS_QUE_ADAPTAN == {"nivel", "debiles"}
