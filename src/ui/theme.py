"""
Tema visual de Merlyn — edita este archivo para cambiar el aspecto de la app.
"""
from nicegui import ui

# ── Paleta de colores ───────────────────────────────────────────────────────────
# Cambia estos valores para modificar el esquema de colores completo.
COLORS = {
    "primary":   "#7c3aed",   # violeta — botones principales, conversación activa
    "secondary": "#5b21b6",   # violeta oscuro
    "accent":    "#a78bfa",   # lavanda — detalles y highlights
    "dark":      "#0d0d1a",   # fondo base
    "positive":  "#10b981",   # verde — éxito
    "negative":  "#ef4444",   # rojo — errores
    "warning":   "#f59e0b",   # ámbar — avisos
    "info":      "#3b82f6",   # azul — información
}

# ── Tipografía ──────────────────────────────────────────────────────────────────
FONT_URL  = "https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap"
FONT_NAME = "Inter"           # cambia por cualquier Google Font

# ── Avatares ────────────────────────────────────────────────────────────────────
AVATAR_USER      = "/assets/user.png"
AVATAR_ASSISTANT = "/assets/robot.png"

# ── Fondo de la app ─────────────────────────────────────────────────────────────
BG_PAGE     = "#0d0d1a"   # fondo general
BG_SIDEBAR  = "#12122a"   # sidebar
BG_CHAT     = "#0f0f20"   # área de chat
BG_CARD     = "#1a1a35"   # tarjetas

# ── CSS personalizado ───────────────────────────────────────────────────────────
# Aquí puedes añadir cualquier regla CSS extra.
CUSTOM_CSS = f"""
/* Evitar scroll global — solo el scroll_area del chat puede desplazarse */
html, body {{ overflow: hidden !important; height: 100% !important; }}

/* Fuente global — excluir iconos y elementos de código para no romper Material Icons ni monospace */
*:not(.material-icons):not(.q-icon):not([class*="notranslate"]):not(code):not(pre):not(kbd):not(samp) {{
    font-family: '{FONT_NAME}', sans-serif;
}}

/* Scrollbar fina y oscura */
::-webkit-scrollbar {{ width: 6px; height: 6px; }}
::-webkit-scrollbar-track {{ background: transparent; }}
::-webkit-scrollbar-thumb {{ background: #3d3d6b; border-radius: 3px; }}
::-webkit-scrollbar-thumb:hover {{ background: #5b5b9e; }}

/* Burbujas de chat */
.q-message-text {{ border-radius: 14px !important; padding: 10px 14px !important; }}
.q-message-name {{ color: #a78bfa !important; font-size: 0.75rem !important; }}
.q-message-stamp {{ color: #6b7280 !important; font-size: 0.7rem !important; }}

/* Markdown dentro de burbujas — listas, código, párrafos */
.nicegui-markdown ul,
.nicegui-markdown ol {{ padding-left: 1.5em !important; margin: 6px 0 !important; }}
.nicegui-markdown ul li {{ list-style: disc !important; }}
.nicegui-markdown ol li {{ list-style: decimal !important; }}
.nicegui-markdown li {{ margin: 2px 0 !important; }}
.nicegui-markdown p {{ margin: 4px 0 !important; }}
.nicegui-markdown pre {{
    background: rgba(0,0,0,0.35) !important;
    border-radius: 6px !important;
    padding: 12px !important;
    overflow-x: auto !important;
    margin: 8px 0 !important;
}}
.nicegui-markdown code {{
    font-family: 'Fira Code', 'Courier New', monospace !important;
    font-size: 0.875em !important;
    background: rgba(0,0,0,0.25) !important;
    border-radius: 3px !important;
    padding: 2px 5px !important;
}}
.nicegui-markdown pre code {{
    background: transparent !important;
    padding: 0 !important;
}}

/* Inputs y selects — texto e iconos visibles en fondo oscuro */
.q-field__control {{ background: #1a1a35 !important; }}
.q-field__label {{ color: #a78bfa !important; }}
.q-field__native, .q-field__input {{ color: #e0e7ff !important; }}
.q-field__marginal {{ color: #a78bfa !important; }}   /* arrow icon */
.q-field--outlined .q-field__control {{ border-color: #3d3d6b !important; }}
.q-field--outlined:hover .q-field__control {{ border-color: #7c3aed !important; }}

/* Tarjetas */
.q-card {{ background: {BG_CARD} !important; border: 1px solid #1e1b4b; }}

/* Expansion header */
.q-expansion-item__header {{ color: #a78bfa !important; }}

/* Separadores */
.q-separator {{ background: #1e1b4b !important; }}

/* Quasar page — sin padding ni altura mínima para que nuestro layout flex tome el control */
.q-page {{ padding: 0 !important; min-height: 0 !important; }}
.q-tab-panels {{ overflow: hidden; }}
.q-tab-panel {{ padding: 0 !important; }}
"""


def apply_theme() -> None:
    """Aplica el tema completo. Llama esto una vez al inicio de la página."""
    ui.colors(**COLORS)
    ui.add_head_html(f'<link href="{FONT_URL}" rel="stylesheet">')
    ui.add_css(CUSTOM_CSS)
    ui.query("body").style(f"background: {BG_PAGE}; color: #e0e7ff;")
