"""Revisión antes de desconectar el disco del encuentro (puente/viaje.py).

Repositorios git de verdad en tmp_path y un registro temporal: lo importante es que la revisión
diga en palabras simples qué falta (sin commit, sin sincronizar, en dev o en una tarea a medias)."""

import subprocess

import pytest

from puente import encuentro, registro, viaje

GIT = ["git", "-c", "user.name=prueba", "-c", "user.email=prueba@ejemplo.com"]


def _git(repo, *args, check=True):
    r = subprocess.run([*GIT, "-C", str(repo), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check:
        assert r.returncode == 0, f"git {' '.join(args)}: {r.stdout}{r.stderr}"
    return r


def _commit(repo, mensaje):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", mensaje)


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    """Un proyecto git limpio, un disco conectado y un registro aparte en tmp_path."""
    repo = tmp_path / "proyecto"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "core.autocrlf", "false")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    _commit(repo, "base")

    disco = tmp_path / "disco" / "Neutron-encuentro"
    (disco / "repos").mkdir(parents=True)
    (disco / "datos").mkdir()
    monkeypatch.setattr(encuentro, "buscar", lambda: disco)
    monkeypatch.setattr(encuentro, "repos", lambda: [("orquestador", repo)])
    monkeypatch.setattr(registro, "DATOS", tmp_path)  # tareas.db de la prueba, no la del equipo
    return repo, disco


def test_todo_al_dia_y_disco_conectado(entorno):
    t = viaje.texto(viaje.revisar())
    assert "✓ Disco del encuentro" in t
    assert "✓ orquestador: al día" in t
    assert "Listo para viajar" in t
    assert "Todavía no" not in t


def test_un_archivo_sin_commit(entorno):
    repo, _ = entorno
    (repo / "a.txt").write_text("cambio sin commit\n", encoding="utf-8")
    t = viaje.texto(viaje.revisar())
    assert "✗ orquestador" in t
    assert "a.txt" in t
    assert "haz commit" in t
    assert "Todavía no: 1 cosas" in t


def test_un_commit_que_el_disco_no_tiene(entorno):
    repo, _ = entorno
    base = _git(repo, "rev-parse", "HEAD").stdout.strip()
    (repo / "b.txt").write_text("nuevo\n", encoding="utf-8")
    _commit(repo, "cambio de este equipo")
    _git(repo, "update-ref", "refs/remotes/encuentro/main", base)  # lo último que el disco conoce
    t = viaje.texto(viaje.revisar())
    assert "1 commit que el disco todavía no tiene" in t
    assert "sincroniza" in t
    assert "Todavía no: 1 cosas" in t


def test_una_tarea_en_curso_no_viaja(entorno):
    con = registro.conectar()
    try:
        tid = registro.nueva_tarea(con, proyecto="proyecto", tipo="codigo", titulo="Agregar b",
                                   ejecutor="opencode")
    finally:
        con.close()
    t = viaje.texto(viaje.revisar())
    assert f"Tarea {tid}" in t
    assert "Agregar b" in t
    assert "en curso" in t
    assert f"trae la tarea {tid}" in t


def test_sin_disco_lo_dice_y_revisa_lo_demas(entorno, monkeypatch):
    repo, _ = entorno
    (repo / "a.txt").write_text("cambio sin commit\n", encoding="utf-8")
    monkeypatch.setattr(encuentro, "buscar", lambda: None)
    t = viaje.texto(viaje.revisar())
    assert "No encontré el disco del encuentro" in t
    assert "haz commit" in t
    assert "Listo para viajar" not in t


def test_lo_que_dev_ya_trajo_con_squash_no_cuenta_como_pendiente():
    """06/11: «Traer a mi proyecto» hace squash; los archivos de dev se ven distintos aunque ya estén en el
    proyecto. Solo cuentan los commits sin traer (pendiente_en_dev ya descuenta lo llevado)."""
    from puente import viaje
    base = {"disco": "E:/Neutron-encuentro", "tareas": [],
            "repos": [{"nombre": "p", "ruta": "x", "rama": "main", "sucios": [], "commits": 0,
                       "dev": {"commits": [], "archivos": ["a.py", "b.py"]}}]}
    assert viaje.texto(base).endswith("Listo para viajar")
    base["repos"][0]["dev"] = {"commits": ["abc1234 Agregar b"], "archivos": ["b.py"]}
    texto = viaje.texto(base)
    assert "1 tarea en dev sin traer" in texto and "abc1234 Agregar b" in texto
