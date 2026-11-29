"""Ventanas de consola: ningún hijo de Neutron debe abrir una (2026-10-28).

En modo app (Neutron-app.bat) Neutron no tiene consola: cada `git`, `python` o `pytest`
lanzado sin CREATE_NO_WINDOW abría una ventana de cmd que aparecía y se cerraba. El dueño
lo reportó como «abre muchas ventanas de terminal y no puedo usar la app».
"""

import sys

from puente import procesos


def test_correr_pone_create_no_window(monkeypatch):
    visto = {}

    def falso(args, **kw):
        visto.update(kw)
        return "ok"

    monkeypatch.setattr(procesos.subprocess, "run", falso)
    assert procesos.correr(["git", "status"]) == "ok"
    assert visto["creationflags"] == procesos.SIN_VENTANA


def test_lanzar_pone_create_no_window(monkeypatch):
    visto = {}

    def falso(args, **kw):
        visto.update(kw)
        return "proceso"

    monkeypatch.setattr(procesos.subprocess, "Popen", falso)
    assert procesos.lanzar(["python", "-V"]) == "proceso"
    assert visto["creationflags"] == procesos.SIN_VENTANA


def test_respeta_las_banderas_de_quien_llama(monkeypatch):
    visto = {}

    def falso(args, **kw):
        visto.update(kw)
        return None

    monkeypatch.setattr(procesos.subprocess, "run", falso)
    procesos.correr(["x"], creationflags=1234)
    assert visto["creationflags"] == 1234


def test_correr_de_verdad_funciona():
    r = procesos.correr([sys.executable, "-c", "print('hola')"], capture_output=True, text=True)
    assert r.returncode == 0
    assert "hola" in r.stdout

def test_el_servidor_de_opencode_arranca_con_consola_oculta(monkeypatch, tmp_path):
    """24 servidores y comandos hijos heredan la consola invisible del servidor de OpenCode.
    Con DETACHED_PROCESS (sin consola) cada uno abria su ventana: decenas al delegar una
    tarea (2026-10-28, due?o)."""
    from puente import opencode

    visto = {}
    monkeypatch.setattr(opencode, "LOG", tmp_path / "opencode.log")
    monkeypatch.setattr(opencode.procesos, "lanzar", lambda args, **kw: visto.update(kw))

    opencode._lanzar("opencode-cli.exe", 4096)

    assert visto["creationflags"] & opencode.subprocess.CREATE_NO_WINDOW
    assert not visto["creationflags"] & opencode.subprocess.DETACHED_PROCESS
