"""run_python_sandboxed: directorio de ejecucion aislado (Feature 2) y
grupo de procesos (Feature 2b -- huerfanos en segundo plano).

La mayoria de los tests de este fichero no ejecutan codigo real: se falsea
subprocess.Popen (mismo patron que test_capacidades.py con ollama.show) y la
base de directorios se redirige a tmp_path. Los tests que empiezan por
`test_proceso_real_` son la excepcion deliberada: lanzan subprocesos de
verdad (sin falsear Popen) porque lo que hay que probar es precisamente que
no sobrevive nada tras la llamada -- eso no se puede comprobar con un doble.
Todos usan tmp_path para BASE_EJECUCIONES, nunca el HOME real."""
import json
import os
import re
import threading

import pytest

import src.tools.system_tools as system_tools


def _killpg_falso_sin_proceso(pgid, sig):
    """Doble de os.killpg para los tests que falsean Popen: como esos pids
    no corresponden a ningun proceso real, simula que el grupo ya no existe
    (ProcessLookupError) para que _matar_grupo_de_procesos vuelva enseguida
    en vez de esperar el margen completo entre SIGTERM y SIGKILL."""
    raise ProcessLookupError()


def _parchear_subprocess(monkeypatch, *, stdout="ok", stderr=""):
    """Sustituye subprocess.Popen por un doble que no ejecuta nada de
    verdad, registra los kwargs de cada llamada (en orden) y simula un
    proceso que termina sin problemas (poll() ya no es None, communicate()
    devuelve la salida configurada sin bloquear). Tambien se anula
    os.killpg: el pid falso no corresponde a ningun grupo de procesos real,
    y el codigo de produccion ya limpia el grupo incluso en el camino
    normal (ver _matar_grupo_de_procesos), asi que sin este parche cada
    llamada lanzaria (e ignoraria) un ProcessLookupError real."""
    llamadas = []
    siguiente_pid = [10000]

    class _PopenFalso:
        def __init__(self, cmd, **kwargs):
            llamadas.append(kwargs)
            siguiente_pid[0] += 1
            self.pid = siguiente_pid[0]

        def communicate(self, timeout=None):
            return (stdout, stderr)

        def poll(self):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(system_tools.subprocess, "Popen", _PopenFalso)
    monkeypatch.setattr(system_tools.os, "killpg", _killpg_falso_sin_proceso)
    return llamadas


def test_crea_un_directorio_nuevo_bajo_la_base_configurada(monkeypatch, tmp_path):
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    _parchear_subprocess(monkeypatch)

    _, directorio = system_tools.run_python_sandboxed("print(1)")

    assert directorio.exists()
    assert directorio.is_dir()
    assert directorio.parent == base


def test_subprocess_run_recibe_el_directorio_como_cwd(monkeypatch, tmp_path):
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    llamadas = _parchear_subprocess(monkeypatch)

    _, directorio = system_tools.run_python_sandboxed("print(1)")

    assert len(llamadas) == 1
    assert llamadas[0]["cwd"] == directorio


def test_devuelve_la_salida_junto_al_directorio(monkeypatch, tmp_path):
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    _parchear_subprocess(monkeypatch, stdout="hola\n")

    salida, directorio = system_tools.run_python_sandboxed("print('hola')")

    assert "hola" in salida
    assert directorio.parent == base


def test_dos_ejecuciones_seguidas_con_reloj_real_dan_directorios_distintos(monkeypatch, tmp_path):
    """Sin falsear _marca_de_tiempo: dos llamadas reales, una detras de
    otra, tardan mucho menos de un segundo (la granularidad del sello), asi
    que esta es la prueba que de verdad demuestra que no colisionan -- no
    una que fuerce dos sellos distintos y esconda el problema."""
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    _parchear_subprocess(monkeypatch)

    _, directorio1 = system_tools.run_python_sandboxed("print(1)")
    _, directorio2 = system_tools.run_python_sandboxed("print(2)")

    assert directorio1 != directorio2
    assert directorio1.exists()
    assert directorio2.exists()


def test_dos_ejecuciones_en_el_mismo_sello_no_colisionan(monkeypatch, tmp_path):
    """Fuerza el caso limite exacto: dos llamadas que caen en el mismo
    sello de tiempo (segundo). Deben terminar en directorios distintos, no
    en el mismo -- la segunda no puede ver ni pisar los ficheros de la
    primera."""
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    monkeypatch.setattr(system_tools, "_marca_de_tiempo", lambda: "20260101-120000")
    _parchear_subprocess(monkeypatch)

    _, directorio1 = system_tools.run_python_sandboxed("print(1)")
    (directorio1 / "a.txt").write_text("de la primera ejecucion")
    _, directorio2 = system_tools.run_python_sandboxed("print(2)")

    assert directorio1 != directorio2
    assert directorio2.exists()
    assert list(directorio2.iterdir()) == []


def test_directorio_se_llama_con_el_formato_aaaammdd_hhmmss(monkeypatch, tmp_path):
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    monkeypatch.setattr(system_tools, "_marca_de_tiempo", lambda: "20260315-093000")
    _parchear_subprocess(monkeypatch)

    _, directorio = system_tools.run_python_sandboxed("print(1)")

    assert directorio.name == "20260315-093000"


def test_timeout_tambien_devuelve_el_directorio(monkeypatch, tmp_path):
    """El aviso de timeout no debe perder el directorio: sin el la UI no
    puede decir donde miro el proceso antes de que lo mataran.

    Simula un timeout genuino: communicate() se queda bloqueado de verdad
    (como un proceso real que no termina) y poll() dice que el proceso
    principal sigue vivo durante todo el sondeo, asi que
    _ejecutar_con_limite_de_tiempo debe agotar el timeout configurado y
    reportarlo como tal -- no como huerfano en pipes."""
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    monkeypatch.setattr(system_tools.cfg, "AGENT_TOOL_TIMEOUT", 0.1)
    monkeypatch.setattr(system_tools, "_MARGEN_SIGTERM", 0.05)
    monkeypatch.setattr(system_tools, "_GRACIA_LECTURA_FINAL", 0.05)
    monkeypatch.setattr(system_tools.os, "killpg", _killpg_falso_sin_proceso)

    class _PopenFalsoQueNuncaTermina:
        def __init__(self, cmd, **kwargs):
            self.pid = 424242

        def communicate(self, timeout=None):
            # Bloquea de verdad, sin fin: igual que communicate() con un
            # proceso real que nunca suelta los pipes.
            threading.Event().wait()

        def poll(self):
            return None  # el proceso principal sigue "vivo" todo el rato

        def kill(self):
            pass

    monkeypatch.setattr(system_tools.subprocess, "Popen", _PopenFalsoQueNuncaTermina)

    salida, directorio = system_tools.run_python_sandboxed("import time; time.sleep(999)")

    assert "timeout" in salida.lower()
    assert directorio.exists()


def test_si_no_se_puede_crear_el_directorio_no_lanza_y_avisa(monkeypatch, tmp_path):
    """mkdir puede fallar de verdad (HOME de solo lectura, disco lleno,
    permisos). Eso no debe llegar como excepcion cruda hasta el boton de la
    UI -- debe degradar al mismo contrato (texto, directorio) que las demas
    rutas, con un mensaje legible sobre que paso y donde se intento
    escribir."""
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    llamadas = _parchear_subprocess(monkeypatch)

    def mkdir_que_falla(self, *args, **kwargs):
        raise PermissionError("permiso denegado")

    monkeypatch.setattr(system_tools.Path, "mkdir", mkdir_que_falla)

    salida, directorio = system_tools.run_python_sandboxed("print(1)")

    assert "permiso denegado" in salida
    assert str(base) in salida
    assert directorio == base
    assert llamadas == []


# ── Reproduccion del defecto real: subprocess.run solo mata al hijo directo,
# nunca a lo que ese hijo haya lanzado. Estos tests usan procesos de verdad
# (nada de dobles) porque la propiedad a comprobar -- "no queda nada vivo
# tras la llamada" -- no se puede demostrar con un mock. Se mantienen
# rapidos (duermen segundos, no minutos) para que, si el aserto falla a
# mitad, el proceso huerfano se muera solo enseguida y no quede colgado.

def test_proceso_real_hijo_en_segundo_plano_no_sobrevive_y_el_mensaje_no_miente(monkeypatch, tmp_path):
    """Reproduce el reporte: el codigo lanza un nieto (via Popen) que
    hereda los pipes de stdout/stderr y sigue vivo cuando el hijo directo
    ya termino. Tras la llamada, ese nieto debe estar muerto -- y el
    mensaje no debe decir que hubo timeout, porque el codigo SI termino a
    tiempo (lo unico lento fue drenar los pipes heredados)."""
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    monkeypatch.setattr(system_tools.cfg, "AGENT_TOOL_TIMEOUT", 1)

    codigo = (
        "import subprocess, sys, json\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(4)'])\n"
        "print(json.dumps({'pid': p.pid}))\n"
    )

    salida, directorio = system_tools.run_python_sandboxed(codigo)

    assert directorio.exists()
    assert "supero el timeout" not in salida.lower()
    assert "superó el timeout" not in salida.lower()

    m = re.search(r"\{.*\}", salida)
    assert m, f"no se encontro el pid del nieto en la salida: {salida!r}"
    pid_nieto = json.loads(m.group(0))["pid"]

    with pytest.raises(ProcessLookupError):
        os.kill(pid_nieto, 0)


def test_proceso_real_timeout_genuino_sigue_avisando_y_no_deja_nada_vivo(monkeypatch, tmp_path):
    """Cuando el codigo de verdad se pasa del timeout (no hay hijos raros
    de por medio, simplemente tarda mas de la cuenta), el aviso de timeout
    sigue siendo correcto -- y el proceso principal no debe seguir vivo
    despues de la llamada."""
    import subprocess as subprocess_real

    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    monkeypatch.setattr(system_tools.cfg, "AGENT_TOOL_TIMEOUT", 1)

    pids = []
    Popen_real = subprocess_real.Popen

    def popen_que_registra_el_pid(*args, **kwargs):
        proc = Popen_real(*args, **kwargs)
        pids.append(proc.pid)
        return proc

    monkeypatch.setattr(system_tools.subprocess, "Popen", popen_que_registra_el_pid)

    salida, directorio = system_tools.run_python_sandboxed("import time; time.sleep(30)")

    assert "timeout" in salida.lower()
    assert directorio.exists()
    assert pids, "no se registro el pid del proceso lanzado"

    with pytest.raises(ProcessLookupError):
        os.kill(pids[0], 0)


def test_proceso_real_ejecucion_normal_sin_hijos_da_la_salida_esperada(monkeypatch, tmp_path):
    """Caso simple, de extremo a extremo, sin falsear nada: debe seguir
    comportandose igual que antes de tocar la funcion."""
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)

    salida, directorio = system_tools.run_python_sandboxed("print('hola mundo')")

    assert "hola mundo" in salida
    assert directorio.exists()
    assert directorio.parent == base


# ── estadisticas_ejecuciones (Feature C2: visibilidad de ~/.merlyn/ejecuciones) ──
# Nada aqui borra directorios -- la funcion es solo lectura, ver su
# docstring. Los tests comprueban que cuenta y suma bien, no que decida
# nada sobre limpieza (no hay tal decision).


def test_sin_base_de_ejecuciones_devuelve_cero_y_cero(tmp_path, monkeypatch):
    """BASE_EJECUCIONES aun no existe (nunca se confirmo una ejecucion):
    no debe lanzar, y el resultado debe ser (0, 0), no un error."""
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", tmp_path / "nunca-creada")

    numero, total_bytes = system_tools.estadisticas_ejecuciones()

    assert (numero, total_bytes) == (0, 0)


def test_cuenta_directorios_y_suma_el_tamano_de_sus_ficheros(tmp_path, monkeypatch):
    base = tmp_path / "ejecuciones"
    base.mkdir()
    d1 = base / "20260101-120000"
    d2 = base / "20260101-120001"
    d1.mkdir()
    d2.mkdir()
    (d1 / "salida.txt").write_bytes(b"a" * 10)
    (d2 / "salida.csv").write_bytes(b"b" * 25)
    (d2 / "sub").mkdir()
    (d2 / "sub" / "otro.txt").write_bytes(b"c" * 5)
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)

    numero, total_bytes = system_tools.estadisticas_ejecuciones()

    assert numero == 2
    assert total_bytes == 10 + 25 + 5
