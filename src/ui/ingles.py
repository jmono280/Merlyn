"""La pestaña Ingles.

Las correcciones se guardan en el historial como mensajes role="correccion"
con el JSON dentro, igual que el agente guarda sus pasos con role="tool".
Asi la conversacion y sus correcciones viven juntas y se repintan al
recargar, sin inventar un mecanismo nuevo.

Lo que decide algo -- que error se enseña como error y cual como sugerencia
-- vive en funciones puras, para poder probarlo sin levantar Streamlit.
"""
import json

import streamlit as st

import src.config as cfg
from src.services.ingles.modelos import Correccion, Error

MODOS = {
    "escenario": "🎭 Escenario de rol",
}

AVISO_DE_PRIVACIDAD = (
    "Lo que escribas aqui se envia a OpenRouter para corregirlo y para que el "
    "tutor responda. No se queda en tu maquina."
)


def separar_por_confianza(errores, umbral: float | None = None):
    """(seguros, dudosos) segun el umbral de confianza.

    Los dudosos se le enseñan al alumno como sugerencia, pero no cuentan en
    las estadisticas: una diferencia de estilo presentada como error, y
    acumulada durante meses, ensucia el perfil y desorienta.
    """
    if umbral is None:
        umbral = cfg.INGLES_CONFIANZA_MINIMA
    seguros = tuple(e for e in errores if e.confianza >= umbral)
    dudosos = tuple(e for e in errores if e.confianza < umbral)
    return seguros, dudosos


def correccion_a_json(correccion: Correccion) -> str:
    return json.dumps({
        "texto_corregido": correccion.texto_corregido,
        "nivel_estimado": correccion.nivel_estimado,
        "fortalezas": list(correccion.fortalezas),
        "mejora": correccion.mejora,
        "errores": [{
            "regla": e.regla, "tipo": e.tipo, "original": e.original,
            "correccion": e.correccion, "explicacion": e.explicacion,
            "confianza": e.confianza,
        } for e in correccion.errores],
    })


def correccion_desde_json(texto: str) -> Correccion | None:
    """Reconstruye una correccion guardada. None si el registro esta corrupto.

    Un registro ilegible no puede tumbar la pagina entera: el resto del
    historial sigue siendo util.
    """
    try:
        datos = json.loads(texto)
        errores = tuple(
            Error(regla=e["regla"], tipo=e["tipo"], original=e["original"],
                  correccion=e["correccion"], explicacion=e["explicacion"],
                  confianza=float(e["confianza"]))
            for e in datos.get("errores", [])
        )
        return Correccion(
            texto_corregido=datos.get("texto_corregido", ""),
            errores=errores,
            nivel_estimado=datos.get("nivel_estimado", ""),
            fortalezas=tuple(datos.get("fortalezas", ())),
            mejora=datos.get("mejora", ""),
        )
    except (TypeError, ValueError, KeyError):
        return None


def _pintar_correccion(correccion: Correccion) -> None:
    seguros, dudosos = separar_por_confianza(correccion.errores)
    etiqueta = (
        f"📝 Corrección — {len(seguros)} error(es)" if seguros
        else "📝 Corrección — sin errores"
    )
    with st.expander(etiqueta, expanded=bool(seguros)):
        if correccion.texto_corregido:
            st.markdown(f"**{correccion.texto_corregido}**")
        for error in seguros:
            st.markdown(
                f"❌ ~~{error.original}~~ → **{error.correccion}**  \n"
                f"&nbsp;&nbsp;{error.explicacion}  \n"
                f"&nbsp;&nbsp;`{error.regla}`",
                unsafe_allow_html=True,
            )
        for error in dudosos:
            # Otro icono a proposito: es una sugerencia, no un error, y no
            # cuenta en las estadisticas.
            st.markdown(
                f"💡 *Posible mejora:* {error.original} → **{error.correccion}**  \n"
                f"&nbsp;&nbsp;{error.explicacion}",
                unsafe_allow_html=True,
            )
        if correccion.fortalezas:
            st.caption("✅ " + " · ".join(correccion.fortalezas))
        if correccion.mejora:
            st.caption("🎯 " + correccion.mejora)


def render_historial_ingles(historial) -> None:
    """Pinta la conversacion y sus correcciones."""
    for mensaje in historial:
        rol = mensaje["role"]
        if rol == "correccion":
            correccion = correccion_desde_json(mensaje["content"])
            if correccion is None:
                st.caption("📝 (corrección ilegible)")
            else:
                _pintar_correccion(correccion)
        else:
            with st.chat_message(rol):
                st.markdown(mensaje["content"])


def _falta_configuracion() -> str:
    """Que impide usar la pestaña, o cadena vacia si no falta nada."""
    if not cfg.OPENROUTER_API_KEY:
        return ("Falta la clave de OpenRouter. Ponla en **Configuración → Claves "
                "de API**: el corrector necesita un modelo grande.")
    if not cfg.INGLES_MODELO_CORRECTOR:
        return ("Falta elegir el modelo corrector. Ponlo en **Configuración → "
                "Profesor de inglés** (p. ej. `openai/gpt-4o-mini`).")
    if not cfg.INGLES_MODELO_TUTOR:
        return ("Falta elegir el modelo del tutor en **Configuración → Profesor "
                "de inglés**.")
    return ""


def _conversacion(history_db) -> int:
    """La conversacion dedicada del profesor, kind='ingles'.

    Separada de las de Chatear y de las del Agente por el mismo motivo que
    aquellas: el sidebar de Conversaciones no debe mezclarlas, y
    search_messages no debe encontrarlas.
    """
    if "ingles_conversation_id" not in st.session_state:
        previas = history_db.get_conversations(kind="ingles")
        st.session_state.ingles_conversation_id = (
            previas[0]["id"] if previas
            else history_db.create_conversation("🎓 Inglés", kind="ingles")
        )
    return st.session_state.ingles_conversation_id


def render_pestana_ingles(history_db, progreso) -> None:
    from src.services.ingles.semillas import semilla_escenario
    from src.services.ingles.sesion import procesar_turno

    st.title("🎓 Profesor de inglés")

    problema = _falta_configuracion()
    if problema:
        st.warning(problema)
        return

    conv_id = _conversacion(history_db)
    perfil = progreso.perfil()

    columna_nivel, columna_racha, columna_errores = st.columns(3)
    columna_nivel.metric("Nivel estimado", perfil.nivel)
    columna_racha.metric("Días seguidos", perfil.dias_racha)
    columna_errores.metric("Errores registrados", perfil.total_errores)

    # ── Escenario ─────────────────────────────────────────────────────────────
    st.sidebar.markdown("**🎭 Modo de práctica**")
    st.sidebar.selectbox(
        "Modo", options=list(MODOS), format_func=lambda m: MODOS[m],
        key="ingles_modo", label_visibility="collapsed",
    )
    situacion = st.sidebar.text_input(
        "Situación (opcional)", placeholder="pedir cita en el médico",
        key="ingles_situacion",
    )
    if st.sidebar.button("🎲 Nuevo escenario", width="stretch"):
        with st.spinner("Preparando el escenario..."):
            st.session_state.ingles_semilla = semilla_escenario(situacion)
        # Un escenario nuevo es una conversacion nueva: mezclarlo con el
        # anterior confundiria al tutor y al alumno.
        history_db.clear_history(conv_id)
        st.session_state.ingles_sesion_id = progreso.abrir_sesion("escenario")
        st.session_state.ingles_niveles = []
        st.rerun()

    if "ingles_semilla" not in st.session_state:
        st.info("Pulsa **🎲 Nuevo escenario** en la barra lateral para empezar.")
        st.caption(AVISO_DE_PRIVACIDAD)
        return

    semilla = st.session_state.ingles_semilla
    with st.expander("🎭 Escenario", expanded=True):
        st.markdown(semilla.material)
    st.caption(AVISO_DE_PRIVACIDAD)

    if perfil.peores:
        st.sidebar.markdown("**🎯 A mejorar**")
        for regla, fallos in perfil.peores:
            st.sidebar.caption(f"`{regla}` · {fallos}")

    # ── Conversacion ──────────────────────────────────────────────────────────
    historial = history_db.get_history(conv_id, limit=200)
    render_historial_ingles(historial)

    texto = st.chat_input("Write in English...", key="ingles_input")
    if not texto:
        return

    history_db.save_message(conv_id, "user", texto)
    with st.chat_message("user"):
        st.markdown(texto)

    with st.spinner("Corrigiendo y respondiendo..."):
        resultado = procesar_turno(
            texto=texto,
            semilla=semilla,
            progreso=progreso,
            historial=[m for m in historial if m["role"] in ("user", "assistant")],
            sesion_id=st.session_state.get("ingles_sesion_id"),
        )

    if resultado.correccion is not None:
        history_db.save_message(
            conv_id, "correccion", correccion_a_json(resultado.correccion)
        )
        nivel = resultado.correccion.nivel_estimado
        if nivel:
            st.session_state.setdefault("ingles_niveles", []).append(nivel)
            # Se cierra en cada turno con la mediana acumulada: si la sesion
            # nunca se cerrara (cerrar el navegador no dispara nada), el
            # nivel no llegaria a registrarse jamas.
            if st.session_state.get("ingles_sesion_id"):
                progreso.cerrar_sesion(
                    st.session_state.ingles_sesion_id,
                    st.session_state.ingles_niveles,
                )
    if resultado.respuesta_tutor:
        history_db.save_message(conv_id, "assistant", resultado.respuesta_tutor)
    if resultado.aviso:
        st.warning(resultado.aviso)
    st.rerun()


def aviso_de_plantilla(plantilla: str) -> str:
    """Que advertir sobre la plantilla del tutor, o cadena vacia si esta bien.

    Se avisa, no se bloquea: es la herramienta del usuario y puede querer
    probar sin adaptacion. Pero tiene que enterarse, porque sin {debiles} el
    tutor conversa exactamente igual de bien y deja de enseñar -- un fallo
    que de otro modo no daria ninguna señal.
    """
    from src.services.ingles.tutor import huecos_ausentes

    # Vacia significa "usa la de por defecto", que si adapta: avisar aqui
    # seria una falsa alarma justo cuando todo esta bien.
    if not (plantilla or "").strip():
        return ""
    ausentes = huecos_ausentes(plantilla)
    if not ausentes:
        return ""
    huecos = ", ".join("{" + h + "}" for h in sorted(ausentes))
    return (
        f"⚠️ Tu plantilla no usa {huecos}. El tutor conversará igual, pero "
        "dejará de dirigir la práctica hacia tus errores. El panel de progreso "
        "seguirá midiendo."
    )
