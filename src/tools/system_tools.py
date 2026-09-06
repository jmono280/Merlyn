import os
import sys
import signal
import subprocess
import datetime
import threading
import time
from pathlib import Path
from langchain_core.tools import tool
import src.config as cfg

# Margenes de la terminacion escalonada del grupo de procesos (ver
# _matar_grupo_de_procesos): cuanto se espera tras el SIGTERM antes de
# rematar con SIGKILL, y cuanto se espera a que la lectura de los pipes se
# desbloquee tras eso.
_MARGEN_SIGTERM = 2.0
_GRACIA_LECTURA_FINAL = 2.0

# Cada cuanto se sondea si el proceso principal ya termino mientras se
# espera la salida (ver _ejecutar_con_limite_de_tiempo). Un valor pequeno
# para detectar "el codigo ya acabo pero un descendiente bloquea los pipes"
# casi al instante, no al agotar el timeout completo.
_INTERVALO_SONDEO = 0.05

_ESTADO_OK = "ok"
_ESTADO_TIMEOUT = "timeout"
_ESTADO_HUERFANO_EN_PIPES = "huerfano_en_pipes"

# Directorio base para las carpetas de ejecucion (Feature 2). Fuera del
# repositorio a proposito: si el codigo propuesto hace `rm -rf .`, no debe
# poder llevarse el proyecto por delante. Es un atributo de modulo (no una
# constante embebida en la funcion) para poder parchearlo desde los tests
# sin tocar el HOME real (mismo patron que capacidades.ollama).
BASE_EJECUCIONES = Path.home() / ".merlyn" / "ejecuciones"


def _marca_de_tiempo() -> str:
    """Aislado en su propia funcion para poder fijarlo desde los tests y asi
    poder comprobar que dos ejecuciones seguidas no comparten directorio."""
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def _nuevo_directorio_ejecucion() -> Path:
    """Crea y devuelve un directorio nuevo (nunca reutilizado) para esta
    ejecucion, bajo BASE_EJECUCIONES.

    El sello de _marca_de_tiempo() tiene granularidad de segundo, y dos
    confirmaciones seguidas en la UI tardan mucho menos que eso: si dos
    ejecuciones cayeran en el mismo sello y se creara con exist_ok=True,
    compartirian carpeta en silencio y la segunda veria (y podria pisar)
    los ficheros de la primera. Por eso se crea con exist_ok=False y, si el
    nombre ya existe, se reintenta con un sufijo -2, -3, ... hasta dar con
    uno libre: la fecha y hora siguen siendo legibles para quien luego
    busque sus ficheros, y nunca hay dos ejecuciones en el mismo directorio.

    Puede lanzar OSError (permisos, disco lleno, etc.) si ni siquiera el
    primer intento se puede crear: es responsabilidad de quien llama
    (run_python_sandboxed) convertir eso en un mensaje legible.
    """
    marca = _marca_de_tiempo()
    intento = 1
    while True:
        nombre = marca if intento == 1 else f"{marca}-{intento}"
        directorio = BASE_EJECUCIONES / nombre
        try:
            directorio.mkdir(parents=True, exist_ok=False)
            return directorio
        except FileExistsError:
            intento += 1


def estadisticas_ejecuciones() -> tuple[int, int]:
    """Cuenta cuantos directorios de ejecucion hay bajo BASE_EJECUCIONES y
    su tamano total en bytes, sumando todos los ficheros que contengan.

    Solo lectura: nada aqui borra ni modifica esos directorios -- son
    resultados del usuario y la decision de limpiarlos (si alguna vez se
    toma) no es de esta funcion. Existe solo para que la UI pueda mostrar
    que ese directorio crece sin limite (ver main.py, pestaña
    Configuracion), en vez de dejarlo invisible.

    Devuelve (0, 0) si BASE_EJECUCIONES todavia no existe (nunca se ha
    confirmado una ejecucion), en vez de lanzar."""
    if not BASE_EJECUCIONES.is_dir():
        return 0, 0
    directorios = [d for d in BASE_EJECUCIONES.iterdir() if d.is_dir()]
    total_bytes = 0
    for directorio in directorios:
        for ruta in directorio.rglob("*"):
            if ruta.is_file():
                total_bytes += ruta.stat().st_size
    return len(directorios), total_bytes


def _matar_grupo_de_procesos(proc: subprocess.Popen) -> None:
    """Termina TODO el grupo de procesos que arranco `proc`, no solo ese
    proceso. `subprocess.run`/`Popen.communicate(timeout=...)` solo matan al
    hijo directo: si ese hijo lanzo a su vez otro proceso (por ejemplo con
    su propio `subprocess.Popen`), ese nieto sigue vivo despues aunque el
    padre haya terminado o lo hayamos matado -- ese es justo el huerfano que
    este fix elimina.

    Como `proc` se lanzo con `start_new_session=True`, `proc.pid` es tambien
    el identificador del grupo de procesos (pgid): el propio proceso paso a
    ser lider de una sesion nueva, y cualquier descendiente que no haya
    creado la suya propia hereda ese mismo pgid. Matar el grupo entero mata
    a todos esos descendientes de un golpe.

    Escala en dos pasos: primero SIGTERM, para dar oportunidad de cerrar
    limpio y volcar su salida, y si algo del grupo sigue vivo pasado un
    margen breve, remata con SIGKILL.

    SOLO FUNCIONA EN POSIX: `os.killpg` no existe en Windows. Ahi nos
    limitamos a matar el proceso principal (lo maximo que ofrece
    `subprocess` en ese sistema); esto no rompe en Windows, pero tampoco
    limpia huerfanos ahi. El proyecto solo se ejecuta en Linux."""
    if os.name != "posix":
        proc.kill()
        return
    pgid = proc.pid
    try:
        os.killpg(pgid, signal.SIGTERM)
    except ProcessLookupError:
        return
    limite = time.monotonic() + _MARGEN_SIGTERM
    while time.monotonic() < limite:
        try:
            os.killpg(pgid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _ejecutar_con_limite_de_tiempo(proc: subprocess.Popen, timeout: float) -> tuple[str, str, str]:
    """Espera la salida de `proc` sin quedarse ciego ante la diferencia
    entre "el codigo tarda de verdad" y "el codigo ya termino pero dejo un
    descendiente en segundo plano que hereda los pipes de stdout/stderr y
    los mantiene abiertos".

    `proc.communicate(timeout=...)` por si sola NO distingue esos dos
    casos: en ambos se queda esperando hasta agotar el timeout, porque
    espera a que TODOS los que tienen el pipe abierto lo cierren, no solo
    el hijo directo. Esperar el timeout completo y luego limitarse a poner
    una etiqueta distinta seria enmascarar el problema, no arreglarlo (el
    aviso seguiria tardando lo mismo que la mentira original). Por eso esta
    funcion lee en un hilo aparte y, mientras tanto, sondea proc.poll()
    cada _INTERVALO_SONDEO: en cuanto el proceso principal termina, se sabe
    de inmediato -- sin esperar el resto del timeout -- que lo unico que
    falta es drenar pipes bloqueados por un descendiente, y se actua ya
    (matando el grupo entero) en vez de seguir esperando.

    Devuelve (stdout, stderr, estado), con estado uno de:
    - _ESTADO_OK: la lectura termino sola dentro del timeout.
    - _ESTADO_TIMEOUT: el proceso principal seguia vivo cuando se agoto el
      timeout -- timeout genuino del codigo.
    - _ESTADO_HUERFANO_EN_PIPES: el proceso principal ya habia terminado,
      pero algo mantenia los pipes abiertos -- no es un timeout del codigo.

    En los dos ultimos casos se mata el grupo de procesos completo antes de
    devolver el control (ver _matar_grupo_de_procesos), asi que la llamada
    nunca deja nada vivo detras."""
    resultado: dict = {}

    def _leer():
        try:
            resultado["stdout"], resultado["stderr"] = proc.communicate()
        except Exception as e:  # noqa: BLE001 -- solo para no perder el hilo si algo raro pasa
            resultado["excepcion"] = e

    hilo = threading.Thread(target=_leer, daemon=True)
    hilo.start()

    limite = time.monotonic() + timeout
    proceso_ya_termino = False
    while hilo.is_alive():
        restante = limite - time.monotonic()
        if restante <= 0:
            break
        hilo.join(timeout=min(_INTERVALO_SONDEO, restante))
        if not hilo.is_alive():
            break
        if proc.poll() is not None:
            proceso_ya_termino = True
            break

    if not hilo.is_alive():
        return resultado.get("stdout") or "", resultado.get("stderr") or "", _ESTADO_OK

    estado = _ESTADO_HUERFANO_EN_PIPES if proceso_ya_termino else _ESTADO_TIMEOUT
    _matar_grupo_de_procesos(proc)
    hilo.join(timeout=_GRACIA_LECTURA_FINAL)
    if hilo.is_alive():
        # No deberia hacer falta (matar el grupo cierra los pipes), pero
        # por si algo quedo fuera del grupo (otra sesion, otro pgid):
        # rematamos al menos el proceso principal antes de rendirnos.
        proc.kill()
        hilo.join(timeout=_GRACIA_LECTURA_FINAL)
    return resultado.get("stdout") or "", resultado.get("stderr") or "", estado


def _formatear_salida(stdout: str, stderr: str) -> str:
    """Combina stdout/stderr en un unico texto (stdout primero y, si hubo
    stderr, una seccion aparte debajo), truncado al limite configurado."""
    salida = (stdout or "") + (("\nSTDERR:\n" + stderr) if stderr else "")
    salida = salida[: cfg.AGENT_MAX_OUTPUT_CHARS]
    return salida or "(sin salida)"


def run_python_sandboxed(code: str) -> tuple[str, Path]:
    """Ejecuta codigo Python en un subproceso con un entorno restringido (sin
    heredar variables de entorno con credenciales -- ver Riesgo 1 del plan
    del agente) y con el directorio de trabajo (`cwd`) fijado a una carpeta
    nueva y vacia en `~/.merlyn/ejecuciones/`, fuera del repositorio. Esto
    reduce el radio de dano accidental (el codigo no puede pisar los
    archivos del proyecto sin querer) pero NO es una sandbox: el proceso
    sigue corriendo con los permisos del usuario y puede escribir en
    cualquier ruta absoluta si el codigo se lo propone.

    Debe llamarse SOLO tras confirmacion explicita del usuario en la UI,
    nunca automaticamente dentro del loop del agente.

    El requisito es que no quede NADA corriendo tras esta llamada, ni
    siquiera si el codigo del usuario lanza procesos en segundo plano (por
    ejemplo con su propio `subprocess.Popen`). Por eso el proceso se lanza
    en su propia sesion (`start_new_session=True`, POSIX) y, tanto en el
    camino normal como en el de timeout, se termina el grupo de procesos
    completo -- no solo el hijo directo -- antes de devolver el control.
    Ver _matar_grupo_de_procesos para el detalle (y su limitacion en
    sistemas no POSIX).

    El mensaje de error distingue dos situaciones que antes se confundian:
    si el codigo en si se paso del timeout configurado, se avisa de eso; si
    el codigo termino a tiempo pero dejo procesos en segundo plano vivos
    (el caso que antes se reportaba, incorrectamente, como timeout, porque
    esos procesos heredaban los pipes de stdout/stderr y bloqueaban la
    lectura), se avisa de eso otro -- nunca de un timeout que no ocurrio.
    Ver _ejecutar_con_limite_de_tiempo para como se detecta la diferencia
    sin esperar el timeout completo en el segundo caso.

    Devuelve (salida, directorio): `directorio` es la carpeta donde corrio
    el codigo, para que la UI pueda indicar donde quedaron los archivos que
    haya generado. Si ni siquiera se pudo crear ese directorio (permisos,
    disco lleno), `directorio` es BASE_EJECUCIONES -- la carpeta que se
    intento usar como base -- y la salida explica que fallo, en vez de
    dejar subir una excepcion cruda hasta el boton de la UI.
    """
    safe_env = {"PATH": os.environ.get("PATH", "")}
    try:
        directorio = _nuevo_directorio_ejecucion()
    except OSError as e:
        return (
            f"Error: no se pudo crear el directorio de ejecucion en "
            f"{BASE_EJECUCIONES}: {e}",
            BASE_EJECUCIONES,
        )

    proc = subprocess.Popen(
        [sys.executable, "-c", code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=safe_env,
        cwd=directorio,
        start_new_session=(os.name == "posix"),
    )

    stdout, stderr, estado = _ejecutar_con_limite_de_tiempo(proc, cfg.AGENT_TOOL_TIMEOUT)

    if estado == _ESTADO_TIMEOUT:
        return f"Error: la ejecución superó el timeout de {cfg.AGENT_TOOL_TIMEOUT}s.", directorio

    if estado == _ESTADO_HUERFANO_EN_PIPES:
        mensaje = (
            "El código terminó, pero dejó procesos en segundo plano; "
            "se terminaron.\n\n" + _formatear_salida(stdout, stderr)
        )
        return mensaje[: cfg.AGENT_MAX_OUTPUT_CHARS], directorio

    # Camino normal (_ESTADO_OK): el proceso principal ya devolvio su salida
    # y cerro sus descriptores. Aun asi puede haber dejado hijos en segundo
    # plano vivos que ya no escriben a los pipes heredados (por ejemplo si
    # el codigo les redirigio stdout a otro sitio) pero siguen corriendo --
    # se limpia el grupo entero para no dejar nada vivo tras esta funcion.
    _matar_grupo_de_procesos(proc)
    return _formatear_salida(stdout, stderr), directorio


def build_propose_code_tool():
    """Tool que el agente puede invocar para PROPONER código Python dentro del
    loop de LangGraph. No ejecuta nada — solo deja constancia de la propuesta
    para que la UI (main.py) pida confirmación manual y, si se aprueba, corra
    run_python_sandboxed por fuera del grafo. Así la ejecución real nunca
    ocurre automáticamente dentro del loop del agente (Riesgo 2 del plan)."""
    @tool
    def propose_python_code(code: str) -> str:
        """Propón código Python para resolver la tarea. NO se ejecuta
        automáticamente: el usuario debe confirmarlo manualmente en la
        interfaz antes de correr. No afirmes haber ejecutado el código ni
        muestres resultados inventados — solo indica que queda pendiente
        de confirmación.

        Si se confirma, el codigo corre con el directorio de trabajo fijado
        a una carpeta nueva y vacia, distinta en cada ejecucion y fuera del
        repositorio del usuario: cualquier archivo que el codigo escriba con
        una ruta relativa (por ejemplo `open("salida.csv", "w")`) aparecera
        ahi, no en el directorio desde el que se lanzo la aplicacion. La UI
        muestra esa ruta despues de ejecutar. Esto no es una sandbox: el
        codigo puede leer o escribir cualquier ruta absoluta a la que el
        usuario tenga acceso."""
        return (
            "Código recibido y pendiente de confirmación manual del usuario. "
            "Todavía NO se ha ejecutado. Informa al usuario que debe confirmar "
            "la ejecución desde la interfaz antes de tener un resultado."
        )
    return propose_python_code
