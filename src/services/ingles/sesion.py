"""Un turno completo del tutor: corregir, registrar y responder.

Dos llamadas al modelo y no una, a proposito: corregir quiere temperatura 0
y formato rigido, conversar quiere temperatura alta y naturalidad.
Mezclarlas da un tutor que corrige mal y ademas conversa como un robot.

El orden importa. Se corrige y se registra ANTES de responder, para que el
tutor pueda reaccionar al fallo del turno en curso y no al del anterior.

Ninguna de las dos llamadas puede tumbar a la otra: si falla el corrector,
se sigue conversando; si falla el tutor, la correccion ya cobrada no se
tira. Los avisos se acumulan y la UI los enseña.

Sin Streamlit: lo vigila tests/unit/test_capas.py.
"""
from typing import Callable

import src.config as cfg
from src.services.ingles.correccion import corregir
from src.services.ingles.modelos import Correccion, ResultadoTurnoIngles, Semilla
from src.services.ingles.conversacion import prompt_de_conversacion

MENSAJES_POR_TURNO = 2   # el del alumno y el del tutor

# Turno sin errores. Sirve para que la practica cuente aunque el corrector
# haya fallado: el alumno ha escrito en ingles igualmente.
_CORRECCION_VACIA = Correccion(
    texto_corregido="", errores=(), nivel_estimado="", fortalezas=(), mejora=""
)


def recortar_historial(historial, max_turnos: int | None = None):
    """Los ultimos turnos del historial, para reinyectarlos al tutor.

    Sin este limite el prompt crece con la conversacion hasta reventar la
    ventana de contexto -- el fallo que tiene Discute, que aplana el
    historial entero en cada turno.
    """
    if max_turnos is None:
        max_turnos = cfg.INGLES_MAX_TURNOS_CTX
    tope = max_turnos * MENSAJES_POR_TURNO
    return historial[-tope:] if len(historial) > tope else historial


def _historial_como_texto(historial) -> str:
    lineas = []
    for mensaje in historial:
        quien = "Student" if mensaje.get("role") == "user" else "Teacher"
        lineas.append(f"{quien}: {mensaje.get('content', '')}")
    return "\n".join(lineas)


def _llamar_conversacion_por_defecto(prompt: str) -> str:
    from src.services.llm_service import build_chat_model

    modelo = build_chat_model("openrouter", cfg.INGLES_MODELO_CONVERSACION, temperature=0.7)
    return modelo.invoke(prompt).content


def procesar_turno(
    texto: str,
    semilla: Semilla,
    progreso,
    historial=(),
    sesion_id: int | None = None,
    origen: str = "teclado",
    plantilla: str | None = None,
    max_turnos: int | None = None,
    con_tutor: bool = True,
    llamar_corrector: Callable[[str], str] | None = None,
    llamar_conversacion: Callable[[str], str] | None = None,
) -> ResultadoTurnoIngles:
    """Procesa lo que el alumno acaba de escribir y devuelve el turno entero.

    `con_tutor=False` corrige y no conversa: es el modo texto pegado, donde
    el alumno trae un correo propio y no quiere que nadie se ponga a charlar
    sobre el. Ahorra ademas la segunda llamada, que en textos largos pesa.
    """
    resultado = ResultadoTurnoIngles()
    avisos = []

    # 1. Corregir y registrar, antes de responder.
    correccion, aviso = corregir(texto, llamar_corrector)
    if aviso:
        avisos.append(aviso)
    if correccion is not None:
        resultado.correccion = correccion
        progreso.registrar(correccion, sesion_id=sesion_id, origen=origen)
    elif sesion_id is not None:
        # El turno cuenta como practica aunque el corrector fallara: el
        # alumno ha escrito en ingles igualmente.
        progreso.registrar(
            _CORRECCION_VACIA, sesion_id=sesion_id, origen=origen
        )

    # 2. Conversar, ya con el perfil actualizado. Salvo que no se quiera.
    if not con_tutor:
        resultado.aviso = " ".join(avisos)
        return resultado

    prompt = prompt_de_conversacion(progreso.perfil(), semilla, plantilla=plantilla)
    recortado = recortar_historial(list(historial), max_turnos)
    if recortado:
        prompt = f"{prompt}\n\nConversation so far:\n{_historial_como_texto(recortado)}"
    prompt = f"{prompt}\n\nStudent: {texto}\nTeacher:"

    llamar = llamar_conversacion or _llamar_conversacion_por_defecto
    try:
        resultado.respuesta = llamar(prompt) or ""
    except Exception as e:  # noqa: BLE001 -- la correccion ya cobrada no se tira
        avisos.append(f"El tutor no pudo responder: {e}")

    resultado.aviso = " ".join(avisos)
    return resultado

