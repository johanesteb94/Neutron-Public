"""La app y el MCP pueden quedar corriendo código viejo sin avisar: version() lo dice en palabras
simples y reiniciar_app pone la app al día. Git, psutil, subprocess y httpx van simulados: nada se
reinicia de verdad y los datos van a tmp_path."""

import json
import os

from puente import version


class _R:
    """Falso subprocess.CompletedProcess: lo que devuelve git simulado."""

    def __init__(self, stdout="", returncode=0):
        self.stdout = stdout
        self.returncode = returncode


class _Proc:
    """Falso psutil.Process: nombre, cmdline y árbol de hijos que se pueden matar."""

    def __init__(self, pid, name, cmdline, hijos=()):
        self.pid = pid
        self.info = {"pid": pid, "name": name, "cmdline": cmdline}
        self._hijos = list(hijos)
        self.muerto = False

    def children(self, recursive=True):
        return self._hijos

    def kill(self):
        self.muerto = True


def _sin_tareas(monkeypatch):
    """Ninguna tarea en curso ni en cola, con una conexión falsa (no toca la base real)."""
    monkeypatch.setattr(version.registro, "conectar",
                        lambda: type("Con", (), {"close": lambda self: None})())
    monkeypatch.setattr(version.registro, "tareas", lambda con, limite=200: [])


def _git_fake(mcp="abc123", app="def456", actual="xyz789"):
    """git simulado: HEAD fijo y, para cada commit, cuántos commits nuevos hay."""
    nuevos = {mcp: "1 mcp uno\n2 mcp dos\n", app: "3 app uno\n", actual: ""}

    def fake(*args):
        if args and args[0] == "rev-parse":
            return _R(stdout=actual + "\n")
        if args and args[0] == "log":
            base = args[2].split("..")[0]
            return _R(stdout=nuevos.get(base, ""))
        return _R(stdout="", returncode=1)
    return fake


def test_estado_cuenta_los_commits_nuevos_del_mcp_y_de_la_app(monkeypatch, tmp_path):
    monkeypatch.setattr(version, "DATOS", tmp_path)
    monkeypatch.setattr(version, "COMMIT_AL_ARRANCAR", "abc123")
    monkeypatch.setattr(version, "_git", _git_fake())
    monkeypatch.setattr(version.psutil, "pid_exists", lambda pid: True)
    (tmp_path / "app_version.json").write_text(
        json.dumps({"commit": "def456", "pid": 1234, "inicio": "08:30"}), encoding="utf-8")

    e = version.estado()

    assert e["disco"]["commit"] == "xyz789"
    assert e["mcp"]["nuevos"] == 2
    assert e["app"]["vivo"] is True and e["app"]["nuevos"] == 1
    assert e["app"]["titulos"] == ["3 app uno"]


def test_estado_dice_cuando_el_pid_de_la_app_ya_no_existe(monkeypatch, tmp_path):
    monkeypatch.setattr(version, "DATOS", tmp_path)
    monkeypatch.setattr(version, "COMMIT_AL_ARRANCAR", "abc123")
    monkeypatch.setattr(version, "_git", _git_fake())
    monkeypatch.setattr(version.psutil, "pid_exists", lambda pid: False)
    (tmp_path / "app_version.json").write_text(
        json.dumps({"commit": "def456", "pid": 9999, "inicio": "08:30"}), encoding="utf-8")

    e = version.estado()

    assert e["app"]["vivo"] is False
    assert "no está corriendo" in version.texto(e)


def test_texto_al_dia_sin_cambios():
    e = {"disco": {"commit": "xyz", "nuevos": 0, "titulos": []},
         "mcp": {"commit": "xyz", "nuevos": 0, "titulos": [], "hora": "10:00"},
         "app": {"commit": "xyz", "nuevos": 0, "titulos": [], "vivo": True, "pid": 1, "inicio": "10:00"}}
    assert version.texto(e) == "todo al día"


def test_reiniciar_app_se_niega_con_una_tarea_en_curso_y_sigue_con_forzar(monkeypatch):
    _sin_tareas(monkeypatch)
    monkeypatch.setattr(version.registro, "tareas",
                        lambda con, limite=200: [{"estado": "en_curso", "id": 1}])
    assert "No reinicio" in version.reiniciar_app()

    # forzar=True pasa de las tareas: hay que simular lo que sí toca el resto del flujo.
    monkeypatch.setattr(version.psutil, "process_iter", lambda *a, **k: [])
    monkeypatch.setattr(version.subprocess, "Popen", lambda *a, **k: None)
    monkeypatch.setattr(version.time, "sleep", lambda s: None)
    monkeypatch.setattr(version.httpx, "get",
                        lambda *a, **k: type("R", (), {"status_code": 200})())
    assert "No reinicio" not in version.reiniciar_app(forzar=True)


def test_reiniciar_app_mata_solo_neutron_app_y_relanza_con_ruta_completa(monkeypatch, tmp_path):
    _sin_tareas(monkeypatch)
    hijo = _Proc(2, "python.exe", ["python", "panel.py"])
    app = _Proc(1, "cmd.exe", ["cmd", "/c", "C:\\ruta\\Neutron-app.bat"], hijos=[hijo])
    otra = _Proc(3, "cmd.exe", ["cmd", "/c", "otra.bat"])
    monkeypatch.setattr(version.psutil, "process_iter", lambda *a, **k: [app, otra])

    lanzados = []
    monkeypatch.setattr(version.subprocess, "Popen",
                        lambda args, **kw: lanzados.append((args, kw)) or None)
    monkeypatch.setattr(version.time, "sleep", lambda s: None)
    monkeypatch.setattr(version.httpx, "get",
                        lambda *a, **k: type("R", (), {"status_code": 200})())

    version.reiniciar_app()

    assert app.muerto and hijo.muerto and not otra.muerto
    assert len(lanzados) == 1
    args, kw = lanzados[0]
    assert args == ["cmd", "/c", "start", "", str(version.RAIZ / "Neutron-app.bat")]
    assert kw["cwd"] == version.RAIZ
    assert kw["creationflags"] == (version.subprocess.DETACHED_PROCESS
                                   | version.subprocess.CREATE_NEW_PROCESS_GROUP)


def test_anotar_app_escribe_el_json(monkeypatch, tmp_path):
    monkeypatch.setattr(version, "DATOS", tmp_path)
    monkeypatch.setattr(version, "_commit_actual", lambda: "abc123")

    version.anotar_app()

    datos = json.loads((tmp_path / "app_version.json").read_text(encoding="utf-8"))
    assert datos["commit"] == "abc123"
    assert datos["pid"] == os.getpid()
    assert "inicio" in datos


def test_una_verificacion_corriendo_tambien_frena_el_reinicio(monkeypatch):
    """Una tarea «por revisar» puede seguir corriendo su verificación completa: cortarla causó el #80."""
    _sin_tareas(monkeypatch)
    monkeypatch.setattr(version.registro, "tareas",
                        lambda con, limite=200: [{"estado": "por_revisar", "id": 5}])
    from puente import laboratorio
    monkeypatch.setattr(laboratorio, "verificacion_en_curso", lambda tid, con=None: {"id": 9} if tid == 5 else None)
    assert "No reinicio" in version.reiniciar_app()


def test_no_se_reinicia_desde_dentro_de_la_app(monkeypatch):
    """El MCP de OpenCode cuelga del árbol de la app: matarlo antes de relanzar la dejaría apagada."""
    import os
    _sin_tareas(monkeypatch)
    yo = _Proc(os.getpid(), "python.exe", ["python", "servidor_mcp.py"])
    app = _Proc(1, "cmd.exe", ["cmd", "/c", r"C:\ruta\Neutron-app.bat"], hijos=[yo])
    monkeypatch.setattr(version.psutil, "process_iter", lambda *a, **k: [app])
    lanzados = []
    monkeypatch.setattr(version.subprocess, "Popen", lambda *a, **k: lanzados.append(a))
    assert "desde aquí" in version.reiniciar_app()
    assert not app.muerto and not yo.muerto and lanzados == []
