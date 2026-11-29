"""Adaptador de ecosistema Node.js (puente/ecosistemas/node.py): detección por lockfile, preparación sin scripts de
terceros, comando de pruebas solo declarado y dependencias nuevas. No se instala npm de verdad: se simulan
shutil.which y procesos.correr."""

import json
import shutil
import subprocess

from puente import config, ecosistemas
from puente.ecosistemas import node


def _git(carpeta, *args):
    subprocess.run(["git", "-C", str(carpeta), *args], check=True, capture_output=True)


def _repo_vacio(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
    return repo


def _head(repo):
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()


def test_detectar_cada_lockfile(tmp_path):
    for archivo, gestor in (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("package-lock.json", "npm"),
                            ("bun.lockb", "bun"), ("bun.lock", "bun")):
        carpeta = tmp_path / archivo
        carpeta.mkdir()
        (carpeta / "package.json").write_text("{}", encoding="utf-8")
        (carpeta / archivo).write_text("", encoding="utf-8")
        (d,) = ecosistemas.detectar(carpeta)
        assert (d.ecosistema, d.lockfile, d.gestor) == ("node", archivo, gestor)


def test_sin_lockfile_gestor_npm(tmp_path):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (d,) = ecosistemas.detectar(tmp_path)
    assert (d.ecosistema, d.lockfile, d.gestor) == ("node", "", "npm")


def test_detectar_devuelve_node(tmp_path):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (d,) = ecosistemas.detectar(tmp_path)
    assert d.ecosistema == "node"


def test_sin_lockfile_no_instala(tmp_path, monkeypatch):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    llamadas = []
    monkeypatch.setattr("puente.procesos.correr", lambda *a, **k: llamadas.append(a) or None)
    r = node.preparar(tmp_path, tmp_path)
    assert r["modo"] == "ninguno" and "sin lockfile" in r["detalle"]
    assert llamadas == []


def test_falta_gestor_sin_herramienta(tmp_path, monkeypatch):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "package-lock.json").write_text("", encoding="utf-8")
    monkeypatch.setattr(shutil, "which", lambda nombre: "node" if nombre == "node" else None)
    r = node.preparar(tmp_path, tmp_path)
    assert r["modo"] == "sin_herramienta"


def test_faltantes_nombra_node_y_gestor(tmp_path, monkeypatch):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "pnpm-lock.yaml").write_text("", encoding="utf-8")
    monkeypatch.setattr(shutil, "which", lambda nombre: None)
    faltan = node.faltantes(tmp_path)
    assert any("Node.js" in f for f in faltan)
    assert any("pnpm" in f for f in faltan)


def test_preparar_npm_argv_y_cache(tmp_path, monkeypatch):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    (tmp_path / "package-lock.json").write_text("", encoding="utf-8")
    monkeypatch.setattr(config, "RAIZ", tmp_path)
    monkeypatch.setattr(shutil, "which", lambda nombre: {"node": "node", "npm": "C:\\npm.cmd"}.get(nombre))
    monkeypatch.setattr("puente.aislamiento._ignorar", lambda destino, nombre: None)
    capturado = {}

    def fake_correr(argv, **kw):
        capturado["argv"] = argv
        capturado["kw"] = kw
        return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")

    monkeypatch.setattr("puente.procesos.correr", fake_correr)
    r = node.preparar(tmp_path, tmp_path)
    assert r["modo"] == "propio"
    assert "--ignore-scripts" in capturado["argv"]
    assert "--no-audit" in capturado["argv"] and "--no-fund" in capturado["argv"]
    assert capturado["kw"]["env"]["npm_config_cache"] == str(tmp_path / "cache-npm")


def test_comando_pruebas_declarado_y_segun_gestor(tmp_path):
    script = json.dumps({"scripts": {"test": "jest"}})
    for lock, gestor, esperado in (("pnpm-lock.yaml", "pnpm", ["pnpm", "test"]),
                                    ("yarn.lock", "yarn", ["yarn", "test"]),
                                    ("bun.lock", "bun", ["bun", "run", "test"])):
        carpeta = tmp_path / gestor
        carpeta.mkdir()
        (carpeta / "package.json").write_text(script, encoding="utf-8")
        (carpeta / lock).write_text("", encoding="utf-8")
        assert node.comando_pruebas(carpeta) == esperado
    (tmp_path / "package-lock.json").write_text("", encoding="utf-8")
    (tmp_path / "package.json").write_text(script, encoding="utf-8")
    assert node.comando_pruebas(tmp_path) == ["npm", "test"]


def test_comando_pruebas_sin_script_o_por_defecto(tmp_path):
    (tmp_path / "package.json").write_text("{}", encoding="utf-8")
    assert node.comando_pruebas(tmp_path) is None
    (tmp_path / "package.json").write_text(
        json.dumps({"scripts": {"test": 'echo "Error: no test specified" && exit 1'}}), encoding="utf-8")
    assert node.comando_pruebas(tmp_path) is None
    (tmp_path / "package.json").write_text("{no es json", encoding="utf-8")
    assert node.comando_pruebas(tmp_path) is None


def test_dependencias_nuevas_agrega_y_cambia_versiones(tmp_path):
    repo = _repo_vacio(tmp_path)
    (repo / "package.json").write_text(json.dumps({
        "dependencies": {"express": "4.18.0", "lodash": "4.17.21"},
        "devDependencies": {"jest": "29.0.0"},
    }), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    base = _head(repo)
    (repo / "package.json").write_text(json.dumps({
        "dependencies": {"express": "4.19.0", "lodash": "4.17.21", "axios": "1.6.0"},
        "devDependencies": {"jest": "29.0.0"},
        "peerDependencies": {"react": "18.0.0"},
    }), encoding="utf-8")
    assert node.dependencias_nuevas(repo, base) == ["npm: axios@1.6.0", "npm: express@4.19.0", "npm: react@18.0.0"]
    assert node.dependencias_nuevas(repo, "") == []


def test_dependencias_nuevas_sin_package_en_base_todo_cuenta(tmp_path):
    repo = _repo_vacio(tmp_path)
    base = _head(repo)
    (repo / "package.json").write_text(json.dumps({"dependencies": {"a": "1.0.0", "b": "2.0.0"}}), encoding="utf-8")
    assert node.dependencias_nuevas(repo, base) == ["npm: a@1.0.0", "npm: b@2.0.0"]


def test_dependencias_nuevas_json_invalido(tmp_path):
    repo = _repo_vacio(tmp_path)
    (repo / "package.json").write_text("no es json", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "roto")
    assert node.dependencias_nuevas(repo, _head(repo)) == []
