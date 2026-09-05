"""run_python_sandboxed: directorio de ejecucion aislado (Feature 2).

No ejecuta codigo real ni escribe en el HOME real del usuario: se falsea
subprocess.run (mismo patron que test_capacidades.py con ollama.show) y la
base de directorios se redirige a tmp_path."""
import src.tools.system_tools as system_tools


class _CompletedProcessFalso:
    def __init__(self, stdout="", stderr=""):
        self.stdout = stdout
        self.stderr = stderr


def _parchear_subprocess(monkeypatch, *, stdout="ok", stderr=""):
    """Sustituye subprocess.run por un doble que no ejecuta nada de verdad
    y registra los kwargs de cada llamada, en orden."""
    llamadas = []

    def fake_run(cmd, **kwargs):
        llamadas.append(kwargs)
        return _CompletedProcessFalso(stdout=stdout, stderr=stderr)

    monkeypatch.setattr(system_tools.subprocess, "run", fake_run)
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


def test_dos_ejecuciones_usan_directorios_distintos(monkeypatch, tmp_path):
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    _parchear_subprocess(monkeypatch)
    marcas = iter(["20260101-120000", "20260101-120001"])
    monkeypatch.setattr(system_tools, "_marca_de_tiempo", lambda: next(marcas))

    _, directorio1 = system_tools.run_python_sandboxed("print(1)")
    _, directorio2 = system_tools.run_python_sandboxed("print(2)")

    assert directorio1 != directorio2
    assert directorio1.exists()
    assert directorio2.exists()


def test_directorio_se_llama_con_el_formato_aaaammdd_hhmmss(monkeypatch, tmp_path):
    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)
    monkeypatch.setattr(system_tools, "_marca_de_tiempo", lambda: "20260315-093000")
    _parchear_subprocess(monkeypatch)

    _, directorio = system_tools.run_python_sandboxed("print(1)")

    assert directorio.name == "20260315-093000"


def test_timeout_tambien_devuelve_el_directorio(monkeypatch, tmp_path):
    """El aviso de timeout no debe perder el directorio: sin el la UI no
    puede decir donde miro el proceso antes de que lo mataran."""
    import subprocess as subprocess_real

    base = tmp_path / "ejecuciones"
    monkeypatch.setattr(system_tools, "BASE_EJECUCIONES", base)

    def fake_run_timeout(cmd, **kwargs):
        raise subprocess_real.TimeoutExpired(cmd=cmd, timeout=kwargs.get("timeout"))

    monkeypatch.setattr(system_tools.subprocess, "run", fake_run_timeout)

    salida, directorio = system_tools.run_python_sandboxed("import time; time.sleep(999)")

    assert "timeout" in salida.lower()
    assert directorio.exists()
