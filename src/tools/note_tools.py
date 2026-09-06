"""Tool de PROPUESTA de notas para el agente. Sigue el mismo patron que
build_propose_code_tool (src/tools/system_tools.py) porque ese patron ya
funciona y es el que el usuario eligio: la tool en si NO escribe nada,
solo deja constancia de la propuesta para que la UI (main.py) pida
confirmacion manual y, si se aprueba, llame a guardar_nota_en_disco() e
indexe por fuera del grafo de LangGraph. Asi el modelo nunca puede
encadenar escrituras por su cuenta -- igual que hoy no puede encadenar
ejecuciones de codigo (ver Riesgo 2 del plan del agente, citado en
system_tools.py).
"""
import os
import re
from pathlib import Path

from langchain_core.tools import tool

# Cualquier caracter que no sea letra/digito/punto/guion/guion-bajo se
# sustituye por '_'. Deliberadamente estricto (whitelist, no blacklist):
# una blacklist siempre puede olvidar un caracter especial nuevo, una
# whitelist no puede dejar pasar nada que no haya previsto.
_CARACTERES_SEGUROS = re.compile(r"[^A-Za-z0-9._-]+")

_NOMBRE_POR_DEFECTO = "nota"
_LONGITUD_MAXIMA = 100


def sanitizar_nombre_fichero(titulo: str) -> str:
    """Convierte un titulo arbitrario -- lo propone el modelo, puede ser
    literalmente cualquier cosa, incluyendo '../../algo', barras, bytes
    nulos o quedar vacio -- en un nombre de fichero plano y seguro, SIN
    extension.

    Orden deliberado:
    1. Quitar bytes nulos: truncan nombres de fichero en el sistema de
       ficheros real: real y algunas rutas de codigo los rechazan
       directamente con ValueError.
    2. os.path.basename(): descarta cualquier componente de directorio
       ('../../etc/passwd' -> 'passwd', '/a/b/c' -> 'c', 'a/b/../c' ->
       'c'). Esto es lo que garantiza que el resultado nunca pueda
       escapar del directorio en el que se escriba despues, pase lo que
       pase en el resto de la funcion.
    3. Sustituir cualquier caracter fuera de la whitelist por '_'.
    4. Pelar puntos y guiones bajos de los extremos: un nombre que
       empiece por punto es un fichero oculto en POSIX, y un titulo que
       fuera solo puntos ('....') sobrevive el basename intacto pero no
       es un nombre util.
    5. Si no queda nada usable, devolver 'nota' a secas -- el llamador
       (guardar_nota_en_disco) anade la extension y, si hace falta para
       no pisar un fichero existente, un sufijo numerico.
    """
    titulo = (titulo or "").replace("\x00", "")
    base = os.path.basename(titulo.strip())
    base = _CARACTERES_SEGUROS.sub("_", base)
    base = base.strip("._")
    base = base or _NOMBRE_POR_DEFECTO
    return base[:_LONGITUD_MAXIMA]


def _ruta_disponible(directorio: Path, nombre_base: str, extension: str) -> Path:
    """Nunca sobrescribe: si '<nombre_base><extension>' ya existe en
    `directorio`, prueba '<nombre_base>-2<extension>',
    '<nombre_base>-3<extension>'... hasta encontrar uno libre. El
    usuario no debe perder una nota anterior solo porque el modelo
    reutilizo un titulo (mismo motivo que _nuevo_directorio_ejecucion en
    system_tools.py, aunque alli el conflicto es por sello de tiempo y
    aqui por nombre)."""
    candidato = directorio / f"{nombre_base}{extension}"
    intento = 2
    while candidato.exists():
        candidato = directorio / f"{nombre_base}-{intento}{extension}"
        intento += 1
    return candidato


def guardar_nota_en_disco(titulo: str, contenido: str, directorio) -> Path:
    """Escribe la nota como '.md' dentro de `directorio` (documents/ en
    produccion) con un nombre derivado y saneado de `titulo`, sin
    sobrescribir nada existente. Devuelve la ruta final escrita.

    NO indexa: eso lo hace el llamador (main.py) despues de esta
    llamada, reutilizando src.services.ingest.add_documents (que ya
    sabe rutar '.md' al corpus 'notas' via
    src.services.troceado.corpus_para -- no hay que repetir esa logica
    aqui).

    Debe llamarse SOLO tras confirmacion explicita del usuario en la
    UI, nunca automaticamente dentro del loop del agente -- mismo
    contrato que run_python_sandboxed en system_tools.py.

    El nombre nunca puede escapar de `directorio`: sanitizar_nombre_fichero
    ya descarta cualquier componente de ruta del titulo (ver su
    docstring), asi que la ruta final es siempre
    `directorio / "<algo_sin_barras>.md"`."""
    directorio = Path(directorio)
    directorio.mkdir(parents=True, exist_ok=True)
    nombre_base = sanitizar_nombre_fichero(titulo)
    ruta = _ruta_disponible(directorio, nombre_base, ".md")
    ruta.write_text(contenido or "", encoding="utf-8")
    return ruta


def confirmar_nota(titulo: str, contenido: str, directorio, indexar) -> str:
    """Guarda la nota ya aprobada por el usuario e indexa, y devuelve el
    mensaje que se escribira en la conversacion.

    Atrapa cualquier fallo a proposito: guardar una nota no puede tumbar la
    pagina entera y perder el turno del agente con ella. El error se cuenta en
    el historial, que es donde el usuario lo va a buscar.
    """
    try:
        ruta = guardar_nota_en_disco(titulo, contenido, directorio)
        indexar()
        return f"**Nota guardada e indexada:** `{ruta.name}`"
    except Exception as e:  # noqa: BLE001 -- ver docstring
        return f"**No se pudo guardar la nota:** {e}"


def build_propose_note_tool():
    """Tool que el agente puede invocar para PROPONER una nota dentro
    del loop de LangGraph. No escribe nada -- solo deja constancia de la
    propuesta para que la UI (main.py) pida confirmacion manual y, si se
    aprueba, llame a guardar_nota_en_disco() e indexe por fuera del
    grafo. La escritura real nunca debe ocurrir automaticamente dentro
    del loop del agente."""
    @tool
    def guardar_nota(titulo: str, contenido: str) -> str:
        """Propon guardar una nota de texto (Markdown) con un titulo y
        un contenido. NO se guarda automaticamente: el usuario debe
        confirmarlo manualmente en la interfaz antes de escribirse a
        disco e indexarse en el corpus de notas. No afirmes haber
        guardado la nota ni inventes un resultado de guardado -- solo
        indica que queda pendiente de confirmacion del usuario."""
        return (
            "Nota recibida y pendiente de confirmacion manual del usuario. "
            "Todavia NO se ha guardado ni indexado. Informa al usuario que "
            "debe confirmar el guardado desde la interfaz antes de darla "
            "por guardada."
        )
    return guardar_nota
