"""El catalogo cerrado de reglas.

Medido contra modelos reales el 2026-09-09: pedirle al modelo un
identificador "estable y reutilizable" en abierto NO produce identificadores
estables. Cuatro frases con el mismo fallo de fondo dieron cuatro nombres
distintos con gpt-4o-mini y tres con gemini-2.5-flash. Con el vocabulario
cerrado, los dos modelos dieron UNO solo, y el mismo.

Sin esto, `dominio` se llena de casos unicos, `peores` no significa nada y
el tutor no puede dirigir la practica: se cae el cimiento de la funcion.
"""
from src.services.ingles.modelos import TIPOS
from src.services.ingles.taxonomia import (
    REGLAS,
    catalogo_para_prompt,
    tipo_de_regla,
)


def test_toda_regla_del_catalogo_tiene_un_tipo_conocido():
    """Si una regla apuntara a un tipo que no existe, el panel la perderia
    al agrupar y nadie se enteraria."""
    for regla, tipo in REGLAS.items():
        assert tipo in TIPOS, f"{regla} apunta a un tipo inexistente: {tipo}"


def test_los_identificadores_son_snake_case_sin_acentos():
    """Van a viajar por prompts, JSON y SQL: cualquier sorpresa ahi es una
    fuente de casi-duplicados."""
    for regla in REGLAS:
        assert regla.islower(), regla
        assert regla.replace("_", "").isalnum(), regla
        assert regla.isascii(), regla


def test_el_catalogo_cubre_los_fallos_tipicos_de_un_hispanohablante():
    """No es una lista generica de gramatica inglesa: es la lista de lo que
    falla quien piensa en español."""
    for imprescindible in (
        "verbo_gerundio_tras_preposicion",   # 'interested in learn'
        "verbo_tercera_persona_s",           # 'he go'
        "pronombre_sujeto_omitido",          # el español lo omite, el ingles no
        "articulo_definido_sobrante",        # 'the life is hard'
        "adjetivo_ed_ing",                   # bored / boring
        "orden_pregunta",                    # 'where you are going?'
        "vocabulario_falso_amigo",           # actually / actualmente
    ):
        assert imprescindible in REGLAS


def test_otro_esta_en_el_catalogo_como_valvula_de_escape():
    """Sin una salida explicita, el modelo se inventa un nombre nuevo -- que
    es justo el problema que este catalogo viene a resolver."""
    assert REGLAS["otro"] == "otro"


def test_el_tipo_se_deduce_del_catalogo_y_no_del_modelo():
    """Una fuente de verdad menos que depender del modelo: si conocemos la
    regla, conocemos su familia."""
    assert tipo_de_regla("verbo_pasado_irregular") == "gramatica"
    assert tipo_de_regla("preposicion_tiempo") == "preposicion"


def test_una_regla_desconocida_cae_en_otro():
    assert tipo_de_regla("gerundio_after_look_forward_to") == "otro"
    assert tipo_de_regla("") == "otro"


def test_el_catalogo_para_el_prompt_lista_todas_las_reglas():
    texto = catalogo_para_prompt()

    for regla in REGLAS:
        assert regla in texto


def test_el_catalogo_para_el_prompt_es_asumible_en_tokens():
    """Va en cada llamada de correccion, asi que su tamaño es dinero.

    Medido el 2026-09-09: 3381 caracteres, ~845 tokens. Con gpt-4o-mini eso
    son $0.000089 por llamada, unas nueve millonesimas de dolar -- el precio
    de que las glosas eviten que el panel dirija la practica al reves. El
    tope existe para que crecer el catalogo sea una decision consciente y no
    una deriva.
    """
    assert len(catalogo_para_prompt()) < 4000


def test_no_hay_reglas_duplicadas_con_distinto_tipo():
    """Un dict no lo permitiria, pero la comprobacion documenta la intencion:
    una regla pertenece a una familia y solo a una."""
    assert len(REGLAS) == len(set(REGLAS))


def test_toda_regla_tiene_glosa():
    """Sin glosa el modelo elige por parecido del nombre. Medido: etiquetaba
    'the life is hard' -> 'life is hard' como articulo_definido_FALTA cuando
    el articulo SOBRA, y su propia explicacion decia lo contrario."""
    from src.services.ingles.taxonomia import GLOSAS

    assert set(GLOSAS) == set(REGLAS)
    for regla, glosa in GLOSAS.items():
        assert glosa.strip(), regla


def test_las_glosas_de_los_pares_opuestos_marcan_la_direccion():
    """falta/sobrante son el par que el modelo confundia."""
    from src.services.ingles.taxonomia import GLOSAS

    assert "FALTA" in GLOSAS["articulo_definido_falta"]
    assert "SOBRA" in GLOSAS["articulo_definido_sobrante"]
