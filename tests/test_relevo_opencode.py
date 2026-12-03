"""Autonomía sin Claude: relevo, Neutron dentro de OpenCode y carpetas que llegan de otro equipo."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from puente import artefactos, doctor, laboratorio, privacidad, registro

RAIZ = Path(__file__).resolve().parent.parent


def _git(carpeta, *args):
    subprocess.run(["git", "-C", str(carpeta), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(artefactos, "CARPETA_NEUTRON", tmp_path / "artefactos")
    r = tmp_path / "proyecto"
    r.mkdir()
    (r / "app.py").write_text("print('hola')\n", encoding="utf-8")
    _git(r, "init", "-q")
    _git(r, "add", "-A")
    _git(r, "commit", "-qm", "inicio")
    return r


def test_el_relevo_queda_para_claude_con_sus_cambios(repo):
    (repo / "app.py").write_text("print('hola mundo')\n", encoding="utf-8")
    (repo / "nuevo.html").write_text("<h1>prueba</h1>", encoding="utf-8")
    tid = laboratorio.entregar("p", "Cambié el saludo y agregué una página", "Falta el test", ruta=str(repo),
                               origen="opencode")
    p = laboratorio.paquete(tid)
    assert p["tipo"] == "relevo" and p["estado"] == "por_revisar" and p["origen"] == "opencode"
    assert set(p["archivos"]) == {"app.py", "nuevo.html"}
    assert "hola mundo" in p["diff"] and "Falta el test" in p["objetivo"]
    assert [a["tipo"] for a in p["artefactos"]] == ["html"]
    assert tid in [x["tarea_id"] for x in laboratorio.pendientes()]


def test_el_relevo_pide_que_se_diga_que_se_hizo(repo):
    with pytest.raises(ValueError):
        laboratorio.entregar("p", "   ", ruta=str(repo))
    with pytest.raises(ValueError):
        laboratorio.entregar("no-registrado-xyz", "algo")  # sin ruta ni proyecto registrado


def test_desde_opencode_no_sale_nada_solo_local(monkeypatch):
    monkeypatch.setattr(privacidad, "privacidad", lambda proyecto="", ruta="": (proyecto, "solo_local"))
    monkeypatch.delenv("NEUTRON_CLIENTE", raising=False)
    assert privacidad.exigir_para_cliente("secreto") == "secreto"  # Claude: sí
    monkeypatch.setenv("NEUTRON_CLIENTE", "opencode")
    assert privacidad.cliente_nube()
    with pytest.raises(privacidad.ErrorPrivacidad):
        privacidad.exigir_para_cliente("secreto")


def _instalador(tmp_path, monkeypatch):
    from puente import instalar  # la lógica de scripts/instalar_claude.py vive aquí (corre también en el .exe)
    monkeypatch.setattr(instalar, "CONFIG_OPENCODE", tmp_path / ".config" / "opencode" / "opencode.json")
    return instalar


def test_neutron_se_registra_en_opencode_sin_pisar_lo_demas(tmp_path, monkeypatch):
    mod = _instalador(tmp_path, monkeypatch)
    assert "registrado" in mod.registrar_en_opencode()
    datos = json.loads(mod.CONFIG_OPENCODE.read_text(encoding="utf-8"))
    n = datos["mcp"]["neutron"]
    assert n["type"] == "local" and n["environment"] == {"NEUTRON_CLIENTE": "opencode", "NEUTRON_PERFIL": "corto"}
    assert n["command"][-1].endswith("servidor_mcp.py")
    datos["model"] = "lo-que-eligio-el-dueno"
    mod.CONFIG_OPENCODE.write_text(json.dumps(datos), encoding="utf-8")
    assert "al día" in mod.registrar_en_opencode()
    assert json.loads(mod.CONFIG_OPENCODE.read_text(encoding="utf-8"))["model"] == "lo-que-eligio-el-dueno"
    mod.CONFIG_OPENCODE.write_text('{ // comentario\n "model": "x" }', encoding="utf-8")
    assert "comentarios" in mod.registrar_en_opencode()  # JSONC: no se toca


def test_confiar_carpetas_solo_las_que_git_rechaza(monkeypatch):
    monkeypatch.setattr(doctor, "carpetas_ajenas", lambda: [r"D:\Neutron Prueba"])
    llamadas = []
    monkeypatch.setattr(doctor.subprocess, "run", lambda args, **kw: llamadas.append(args) or
                        subprocess.CompletedProcess(args, 0))
    assert doctor.confiar_carpetas() == [r"D:\Neutron Prueba"]
    assert llamadas == [["git", "config", "--global", "--add", "safe.directory", "D:/Neutron Prueba"]]


def test_los_worktrees_se_reconectan_si_la_carpeta_cambia_de_lugar(tmp_path, monkeypatch):
    origen = tmp_path / "antes"
    repo, wts = origen / "neutron", origen / "neutron" / "worktrees"
    repo.mkdir(parents=True)
    (repo / "a.txt").write_text("a", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "inicio")
    _git(repo, "worktree", "add", "-q", "-b", "neutron/tarea-1", str(wts / "neutron-1"))
    nuevo = tmp_path / "despues"
    origen.rename(nuevo)  # como si la USB llegara con otra letra
    monkeypatch.setattr(doctor, "RAIZ", nuevo / "neutron")
    monkeypatch.setattr(doctor, "WORKTREES", nuevo / "neutron" / "worktrees")
    monkeypatch.setattr(doctor.catalogo, "listar", lambda: {})
    assert doctor.reparar_worktrees() == ["neutron-1"]
    r = subprocess.run(["git", "-C", str(nuevo / "neutron" / "worktrees" / "neutron-1"), "status", "-s"],
                       capture_output=True, text=True)
    assert r.returncode == 0
    assert doctor.reparar_worktrees() == []  # la segunda vez no hay nada que reparar


def test_descartar_sigue_aunque_la_carpeta_este_bloqueada(tmp_path, monkeypatch):
    """Tarea 57: un proceso con su carpeta de trabajo dentro del worktree hizo fallar
    `git worktree remove` y cortó integrar a la mitad. Ahora la rama se borra igual."""
    from puente import aislamiento
    llamadas = []

    def git_falso(directorio, *args, revisar=True):
        llamadas.append(args[:2])
        if args[:2] == ("worktree", "remove"):
            raise RuntimeError("git worktree remove: Permission denied")
        return ""
    monkeypatch.setattr(aislamiento, "_git", git_falso)
    monkeypatch.setattr(aislamiento.shutil, "rmtree", lambda d, ignore_errors=False: None)  # sigue bloqueada
    (tmp_path / "wt").mkdir()
    assert aislamiento.descartar(str(tmp_path), str(tmp_path / "wt"), "neutron/tarea-9") is False
    assert ("branch", "-D") in llamadas and ("worktree", "prune") in llamadas


def test_el_mcp_no_arranca_dentro_de_una_tarea():
    """El OpenCode de una tarea arrancaba Neutron (config global) y lo dejaba vivo en el worktree."""
    import os
    r = subprocess.run([sys.executable, str(RAIZ / "servidor_mcp.py")], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=60, env={**os.environ, "NEUTRON_EJECUTOR": "1"})
    assert r.returncode == 0 and r.stdout == b""


def test_las_tareas_tienen_a_neutron_apagado_en_su_opencode():
    datos = json.loads((RAIZ / "opencode" / "opencode.json").read_text(encoding="utf-8"))
    assert datos["mcp"]["neutron"] == {"enabled": False}


def test_dentro_de_una_tarea_el_mcp_se_niega(monkeypatch):
    monkeypatch.setenv("NEUTRON_EJECUTOR", "1")
    sys.path.insert(0, str(RAIZ))
    import servidor_mcp
    import anyio
    assert anyio.run(servidor_mcp.proyectos_listar).startswith("RECHAZADO")
