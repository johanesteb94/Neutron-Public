"""Adaptador de Rust (puente/ecosistemas/rust.py): detectar por Cargo.toml, preparar con cargo fetch --locked sin
build.rs, comando de pruebas declarado por el propio ecosistema y dependencias nuevas en Cargo.toml."""

import shutil
import subprocess

from puente import aislamiento, ecosistemas, procesos
from puente.ecosistemas import rust


class _Proc:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _git(carpeta, *args):
    subprocess.run(["git", "-C", str(carpeta), *args], check=True, capture_output=True)


def _repo(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
    return tmp_path


def test_detecta_con_y_sin_lockfile(tmp_path):
    assert rust.detectar(tmp_path) is None
    (tmp_path / "Cargo.toml").write_text("")
    d = rust.detectar(tmp_path)
    assert (d.ecosistema, d.gestor, d.manifiestos, d.lockfile) == ("rust", "cargo", ["Cargo.toml"], "")
    (tmp_path / "Cargo.lock").write_text("")
    assert rust.detectar(tmp_path).lockfile == "Cargo.lock"


def test_preparar_sin_lockfile_no_descarga(tmp_path, monkeypatch):
    llamadas = []
    monkeypatch.setattr(procesos, "correr", lambda *a, **k: llamadas.append(a))
    (tmp_path / "Cargo.toml").write_text("")
    r = rust.preparar(tmp_path, tmp_path)
    assert r["modo"] == "ninguno" and "sin Cargo.lock" in r["detalle"]
    assert llamadas == []


def test_preparar_sin_cargo(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda nombre: None)
    (tmp_path / "Cargo.lock").write_text("")
    r = rust.preparar(tmp_path, tmp_path)
    assert r["modo"] == "sin_herramienta"


def test_preparar_fetch_locked(tmp_path, monkeypatch):
    llamadas = []
    monkeypatch.setattr(shutil, "which", lambda nombre: "cargo")
    monkeypatch.setattr(aislamiento, "_ignorar", lambda destino, nombre: None)
    monkeypatch.setattr(procesos, "correr",
                        lambda args, **kw: llamadas.append((args, kw)) or _Proc(0))
    (tmp_path / "Cargo.lock").write_text("")
    r = rust.preparar(tmp_path, tmp_path)
    assert r["modo"] == "propio"
    assert len(llamadas) == 1
    args, kw = llamadas[0]
    assert args == ["cargo", "fetch", "--locked"]
    assert kw["cwd"] == tmp_path and kw["timeout"] == 900


def test_preparar_fallo(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda nombre: "cargo")
    monkeypatch.setattr(aislamiento, "_ignorar", lambda destino, nombre: None)
    monkeypatch.setattr(procesos, "correr",
                        lambda args, **kw: _Proc(1, stdout="", stderr="error de red"))
    (tmp_path / "Cargo.lock").write_text("")
    r = rust.preparar(tmp_path, tmp_path)
    assert r["modo"] == "fallo" and "error de red" in r["detalle"]


def test_faltantes(tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda nombre: None)
    assert rust.faltantes(tmp_path) == [
        "Falta Rust (cargo): instálalo con rustup desde rustup.rs («winget install Rustlang.Rustup»)"]
    monkeypatch.setattr(shutil, "which", lambda nombre: "cargo")
    assert rust.faltantes(tmp_path) == []


def test_comando_pruebas(tmp_path):
    (tmp_path / "Cargo.toml").write_text('[package]\nname = "x"\nversion = "0.1.0"\n')
    assert rust.comando_pruebas(tmp_path) == ["cargo", "test", "--locked"]
    (tmp_path / "Cargo.toml").write_text('[workspace]\nmembers = []\n')
    assert rust.comando_pruebas(tmp_path) == ["cargo", "test", "--locked"]
    (tmp_path / "Cargo.toml").write_text("esto no es toml [[[")
    assert rust.comando_pruebas(tmp_path) is None


def test_dependencias_nuevas(tmp_path):
    repo = _repo(tmp_path)
    (repo / "Cargo.toml").write_text(
        '[package]\nname = "x"\nversion = "0.1.0"\n\n'
        '[dependencies]\nserde = "1.0"\nlocal = { path = "../local" }\n')
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "deps")
    base = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    (repo / "Cargo.toml").write_text(
        '[package]\nname = "x"\nversion = "0.1.0"\n\n'
        '[dependencies]\nserde = "1.1"\n'
        'anyhow = { git = "https://example.com/anyhow" }\nlocal = { path = "../local" }\n')
    assert rust.dependencias_nuevas(repo, base) == [
        "cargo: anyhow git=https://example.com/anyhow",
        "cargo: serde 1.1",
    ]
    assert rust.dependencias_nuevas(repo, "") == []


def test_ecosistemas_detecta_rust(tmp_path):
    (tmp_path / "Cargo.toml").write_text("")
    assert [d.ecosistema for d in ecosistemas.detectar(tmp_path)] == ["rust"]
