"""Integrar no deja pasar una llave, token o contraseña que un ejecutor haya escrito en el código
(regla 3 de desarrollo-seguro): los secretos no se escriben. Solo se revisan las líneas que la tarea
agrega (su diff contra la base); lo que ya estaba en la base no frena la integración."""

import subprocess
from pathlib import Path

import pytest

from puente import aislamiento, laboratorio, privacidad, produccion, registro

LLAVE = "sk-" + "a" * 40  # forma real de una llave de OpenAI


def _git(carpeta, *args):
    return subprocess.run(["git", "-C", str(carpeta), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


@pytest.fixture
def proyecto(tmp_path, monkeypatch):
    """Un proyecto git registrado como «p», con datos y worktrees en tmp_path (como test_donde)."""
    repo = tmp_path / "proyecto"
    repo.mkdir()
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Dueño")
    _git(repo, "config", "user.email", "dueno" + "@" + "ejemplo.org")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "inicial")
    conf = {"p": {"ruta": str(repo), "ruta_abs": str(repo), "privacidad": "permite_nube"}}
    for modulo in (privacidad, produccion, laboratorio):
        monkeypatch.setattr(modulo, "proyectos", lambda: conf)
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(aislamiento, "WORKTREES", tmp_path / "worktrees")
    monkeypatch.setattr(aislamiento, "CACHE_UV", tmp_path / "cache-uv")
    monkeypatch.setattr(produccion, "RELEASES", tmp_path / "releases")
    return repo


def _tarea(repo, texto=None, archivo=None):
    """Una tarea «por revisar» con su worktree. `texto` (en `archivo`, por defecto un archivo nuevo)
    es lo que el ejecutor dejó sin commit."""
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="Agregar b", ejecutor="deepseek",
                               modelo="deepseek/x", directorio=str(repo))
    w = aislamiento.crear(str(repo), "p", tid)
    registro.actualizar_tarea(con, tid, repo=str(repo), directorio=w["directorio"], rama=w["rama"], base=w["base"],
                              modo="desarrollo", estado="por_revisar")
    if texto is not None:
        (Path(w["directorio"]) / (archivo or f"t{tid}.py")).write_text(texto, encoding="utf-8")
    return tid, w


def test_una_llave_nueva_frena_la_integracion(proyecto, monkeypatch):
    tid, _ = _tarea(proyecto, texto=f'OPENAI_API_KEY = "{LLAVE}"\n')
    llamados = []
    monkeypatch.setattr(aislamiento, "integrar_en_dev", lambda *a, **k: llamados.append(a) or [])
    with pytest.raises(ValueError) as exc:
        laboratorio.integrar(tid)
    assert llamados == []  # no llegó a fusionar
    mensaje = str(exc.value)
    assert f"t{tid}.py:1" in mensaje          # archivo:línea
    assert "Llave de OpenAI" in mensaje       # el tipo de secreto
    assert LLAVE not in mensaje               # no muestra la llave completa


def test_la_llave_aceptada_se_integra_con_evento(proyecto):
    tid, _ = _tarea(proyecto, texto=f'OPENAI_API_KEY = "{LLAVE}"\n')
    laboratorio.integrar(tid, aceptar_posibles_secretos=True)
    eventos = [e["texto"] for e in registro.eventos(registro.conectar(), tid)]
    assert any("⚠ integrada con posibles secretos aceptados" in e and f"t{tid}.py:1" in e for e in eventos)


def test_una_tarea_sin_secretos_se_integra_igual(proyecto):
    tid, _ = _tarea(proyecto, texto="hecho = 1\n")
    laboratorio.integrar(tid)
    eventos = [e["texto"] for e in registro.eventos(registro.conectar(), tid)]
    assert any("⤵ integrada en dev" in e for e in eventos)
    assert not any("posibles secretos" in e for e in eventos)


def test_una_llave_ya_en_la_base_no_frena(proyecto):
    """La llave ya estaba en la base y la tarea no la tocó: solo cuentan las líneas nuevas."""
    (proyecto / "a.py").write_text(f'OPENAI_API_KEY = "{LLAVE}"\n', encoding="utf-8")
    _git(proyecto, "commit", "-q", "-am", "la llave ya estaba en la base")
    tid, _ = _tarea(proyecto, texto="hecho = 1\n")  # agrega un archivo nuevo sin secretos
    laboratorio.integrar(tid)  # no frena
    assert any("⤵ integrada en dev" in e["texto"] for e in registro.eventos(registro.conectar(), tid))
