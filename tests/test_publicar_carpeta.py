"""Pruebas de puente/publicar_carpeta.py: sin red y sin tocar nada fuera de tmp_path.

Se monta un repo git temporal con commits y una carpeta de producción en tmp_path, y se
reemplazan con monkeypatch la función que lee los perfiles (publicar_carpeta.proyectos),
config.RELEASES y produccion.RELEASES.
"""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from puente import config, produccion, publicar_carpeta


def _escribir(path: Path, texto: str) -> None:
    """Escribe bytes exactos (LF, sin la traducción CRLF del modo texto de Windows)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(texto.encode("utf-8"))


def _git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(r.stderr or r.stdout)
    return r.stdout


def _commit(repo, mensaje="c"):
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=Neutron", "-c", "user.email=neutron@localhost",
         "commit", "-q", "-m", mensaje)


def _foto(carpeta: Path) -> dict:
    """Contenido exacto de una carpeta: {ruta_relativa: bytes}."""
    return {p.relative_to(carpeta).as_posix(): p.read_bytes()
            for p in sorted(carpeta.rglob("*")) if p.is_file()}


def _borrar(p: Path) -> None:
    """rmtree que aguanta los archivos de solo lectura que crea git en .git/."""
    if not p.exists():
        return

    def onerror(func, path, _exc):
        os.chmod(path, stat.S_IWRITE)
        func(path)

    shutil.rmtree(p, onerror=onerror)


def _limpiar(entorno: dict) -> None:
    """Deja el repo, la producción y releases vacíos de nuevo (mismas rutas)."""
    for clave in ("repo", "prod", "releases"):
        _borrar(entorno[clave])
        entorno[clave].mkdir(parents=True)
    _git(entorno["repo"], "init", "-q")
    _git(entorno["repo"], "config", "core.autocrlf", "false")


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "core.autocrlf", "false")  # igual en cualquier equipo; el caso CRLF tiene su prueba
    prod = tmp_path / "prod"
    prod.mkdir()
    releases = tmp_path / "releases"
    releases.mkdir()

    perfil = {
        "ruta_abs": str(repo),
        "publicar_tipo": "carpeta",
        "produccion_ruta": str(prod),
        "incluir": "*.py",
        "excluir": "",
        "reiniciar": "iniciar.bat",
        "salud": "",
    }
    llamadas = []

    def proyectos():
        return {"demo": dict(perfil)}

    def _lanzar(comando, destino):
        llamadas.append((comando, str(destino)))

    monkeypatch.setattr(publicar_carpeta, "proyectos", proyectos)
    monkeypatch.setattr(config, "RELEASES", releases)
    monkeypatch.setattr(produccion, "RELEASES", releases)
    monkeypatch.setattr(publicar_carpeta, "_lanzar_reinicio", _lanzar)
    monkeypatch.setattr(publicar_carpeta, "ESPERA_REINICIO_S", 0)

    return {"repo": repo, "prod": prod, "releases": releases,
            "perfil": perfil, "llamadas": llamadas}


def test_vista_previa_agregados_modificados_sin_env(entorno):
    repo, prod = entorno["repo"], entorno["prod"]

    _escribir(repo / "app.py", "print('hola')\n")
    _escribir(repo / "main.py", "v1\n")
    _escribir(repo / "nuevo.py", "x = 1\n")
    _escribir(repo / ".env", "CLAVE=secreta\n")
    _commit(repo)

    _escribir(prod / "app.py", "print('hola')\n")
    _escribir(prod / "main.py", "v2\n")

    v = publicar_carpeta.vista_previa("demo")

    assert v["proyecto"] == "demo"
    assert v["agregados"] == ["nuevo.py"]
    assert v["modificados"] == ["main.py"]
    assert v["iguales"] == 1
    assert v["eliminados"] == []
    assert v["conflictos"] == []
    assert v["dependencias_nuevas"] == []
    # .env nunca aparece, aunque el perfil lo pidiera.
    assert ".env" not in v["agregados"] + v["modificados"] + v["eliminados"]


def test_sin_commit_no_se_publica(entorno):
    repo, prod = entorno["repo"], entorno["prod"]

    _escribir(repo / "app.py", "v1\n")
    _commit(repo)
    _escribir(prod / "app.py", "v1\n")

    # Cambios SIN commit: no deben verse.
    _escribir(repo / "app.py", "v2\n")
    _escribir(repo / "nuevo.py", "x\n")

    v = publicar_carpeta.vista_previa("demo")

    assert v["agregados"] == []
    assert v["modificados"] == []
    assert v["iguales"] == 1


def test_publicar_copia_respaldo_manifiesto(entorno):
    repo, prod = entorno["repo"], entorno["prod"]
    releases = entorno["releases"]

    _escribir(repo / "app.py", "nueva\n")
    _commit(repo)
    _escribir(prod / "app.py", "vieja\n")

    m = publicar_carpeta.publicar("demo")

    assert m["estado"] == "publicada"
    assert m["tipo"] == "carpeta"
    assert m["salud"] == "no verificado"
    assert (prod / "app.py").read_text(encoding="utf-8") == "nueva\n"

    carpeta = releases / "demo" / m["version"]
    assert (carpeta / "manifiesto.json").is_file()
    assert (carpeta / "respaldo" / "app.py").read_text(encoding="utf-8") == "vieja\n"
    assert m["archivos"]["app.py"]
    assert produccion.actual("demo") == m["version"]


def test_conflicto_bloquea_salvo_pisar(entorno):
    repo, prod = entorno["repo"], entorno["prod"]

    _escribir(repo / "app.py", "A\n")
    _commit(repo)
    publicar_carpeta.publicar("demo")  # v1: app.py = A
    assert (prod / "app.py").read_text(encoding="utf-8") == "A\n"

    _escribir(repo / "app.py", "B\n")
    _commit(repo)
    _escribir(prod / "app.py", "C\n")  # cambio a mano

    with pytest.raises(ValueError) as ei:
        publicar_carpeta.publicar("demo")
    assert "app.py" in str(ei.value)
    assert (prod / "app.py").read_text(encoding="utf-8") == "C\n"  # nada se copió

    m = publicar_carpeta.publicar("demo", permitir_pisar=True)
    assert m["estado"] == "publicada"
    assert (prod / "app.py").read_text(encoding="utf-8") == "B\n"


def test_eliminado_no_se_borra_salvo_borrar(entorno):
    repo, prod = entorno["repo"], entorno["prod"]

    # Sin permiso: queda.
    _escribir(repo / "app.py", "A\n")
    _escribir(repo / "viejo.py", "v\n")
    _commit(repo)
    publicar_carpeta.publicar("demo")
    (repo / "viejo.py").unlink()
    _commit(repo)

    v = publicar_carpeta.vista_previa("demo")
    assert v["eliminados"] == ["viejo.py"]
    with pytest.raises(ValueError, match="Nada que publicar"):  # sin permiso de borrar no hay nada que hacer
        publicar_carpeta.publicar("demo")
    assert (prod / "viejo.py").exists()

    # Con permiso: se borra.
    _limpiar(entorno)
    _escribir(repo / "app.py", "A\n")
    _escribir(repo / "viejo.py", "v\n")
    _commit(repo)
    publicar_carpeta.publicar("demo")
    (repo / "viejo.py").unlink()
    _commit(repo)

    m2 = publicar_carpeta.publicar("demo", permitir_borrar=True)
    assert not (prod / "viejo.py").exists()
    assert m2["borrados"] == ["viejo.py"]


def test_salud_falla_revierte(entorno):
    repo, prod = entorno["repo"], entorno["prod"]
    releases = entorno["releases"]
    entorno["perfil"]["salud"] = "exit 1"

    _escribir(repo / "app.py", "nueva\n")
    _commit(repo)
    _escribir(prod / "app.py", "vieja\n")
    _escribir(prod / "intacto.txt", "quedo\n")

    antes = _foto(prod)

    with pytest.raises(RuntimeError) as ei:
        publicar_carpeta.publicar("demo")
    assert "quedó" in str(ei.value) or "revirtió" in str(ei.value)

    assert _foto(prod) == antes  # producción exactamente como antes

    manifiestos = [json.loads(p.read_text(encoding="utf-8"))
                   for p in (releases / "demo").glob("*/manifiesto.json")]
    assert len(manifiestos) == 1
    assert manifiestos[0]["estado"] == "revertida"
    assert manifiestos[0]["motivo"]


def test_deshacer_ultima_restaura(entorno):
    repo, prod = entorno["repo"], entorno["prod"]

    _escribir(repo / "app.py", "A\n")
    _commit(repo)
    m1 = publicar_carpeta.publicar("demo")  # v1: app.py = A

    _escribir(repo / "app.py", "B\n")
    _escribir(repo / "nuevo.py", "x\n")
    _commit(repo)
    m2 = publicar_carpeta.publicar("demo")  # v2: app.py = B, nuevo.py

    assert (prod / "app.py").read_text(encoding="utf-8") == "B\n"
    assert (prod / "nuevo.py").exists()

    r = publicar_carpeta.deshacer_ultima("demo")

    assert r["version"] == m2["version"]
    assert r["estado"] == "deshecha"
    assert (prod / "app.py").read_text(encoding="utf-8") == "A\n"
    assert not (prod / "nuevo.py").exists()
    assert produccion.actual("demo") == m1["version"]


def test_tildes_y_fin_de_linea_como_los_deja_git(entorno):
    """Con core.autocrlf (lo normal en Windows) producción recibe CRLF, como la copia de trabajo: si no,
    todos los archivos saldrían «modificados» y los .bat quedarían con LF. Y las rutas con tildes funcionan."""
    repo, prod = entorno["repo"], entorno["prod"]
    _git(repo, "config", "core.autocrlf", "true")
    entorno["perfil"]["incluir"] = "*.py; *.bat"
    _escribir(repo / "configuración.py", "a = 1\n")
    _escribir(repo / "iniciar.bat", "@echo off\n")
    _commit(repo)

    m = publicar_carpeta.publicar("demo")
    assert (prod / "configuración.py").read_bytes() == b"a = 1\r\n"
    assert (prod / "iniciar.bat").read_bytes() == b"@echo off\r\n"
    assert set(m["archivos"]) == {"configuración.py", "iniciar.bat"}
    _escribir(prod / "otro.py", "x\n")  # lo que no publicó Neutron no cuenta
    v = publicar_carpeta.vista_previa("demo")
    assert v["iguales"] == 2 and not (v["agregados"] or v["modificados"])


def test_si_falla_al_copiar_produccion_queda_como_estaba(entorno, monkeypatch):
    """Un archivo bloqueado por la app que corre no deja producción a medias."""
    repo, prod = entorno["repo"], entorno["prod"]
    _escribir(repo / "a.py", "nueva a\n")
    _escribir(repo / "b.py", "nueva b\n")
    _escribir(repo / "c.py", "nueva c\n")
    _commit(repo)
    _escribir(prod / "a.py", "vieja a\n")
    antes = _foto(prod)

    original, leidos = publicar_carpeta._contenido, []

    def contenido(r, ruta):
        leidos.append(ruta)
        if ruta == "c.py" and leidos.count("c.py") > 1:  # al copiarlo (la primera lectura es para compararlo)
            raise PermissionError("c.py está en uso")
        return original(r, ruta)
    monkeypatch.setattr(publicar_carpeta, "_contenido", contenido)

    with pytest.raises(RuntimeError, match="quedó como estaba"):
        publicar_carpeta.publicar("demo")
    assert _foto(prod) == antes
    assert produccion.actual("demo") is None
    assert entorno["llamadas"] == []  # no reinició nada


def test_la_produccion_no_puede_ser_el_proyecto(entorno):
    entorno["perfil"]["produccion_ruta"] = str(entorno["repo"])
    with pytest.raises(ValueError, match="no puede ser la del proyecto"):
        publicar_carpeta.vista_previa("demo")
    entorno["perfil"]["produccion_ruta"] = str(entorno["repo"].parent)  # la contiene
    with pytest.raises(ValueError, match="no puede ser la del proyecto"):
        publicar_carpeta.vista_previa("demo")


def test_reiniciar_lleva_la_ruta_completa(tmp_path):
    """Con NoDefaultCurrentDirectoryInExePath (Claude Code lo pone) cmd no encuentra «iniciar.bat» en su carpeta."""
    (tmp_path / "iniciar.bat").write_text("@echo off\n")
    assert publicar_carpeta.en_carpeta("iniciar.bat --puerto 5000", tmp_path) == f'"{tmp_path / "iniciar.bat"}" --puerto 5000'
    assert publicar_carpeta.en_carpeta('"iniciar.bat"', tmp_path) == f'"{tmp_path / "iniciar.bat"}"'
    assert publicar_carpeta.en_carpeta("python -m app", tmp_path) == "python -m app"  # no es un archivo de ahí


def test_variantes_de_secretos_nunca_salen(entorno):
    repo = entorno["repo"]
    entorno["perfil"]["incluir"] = "*"
    for nombre in (".env.local", "config/.env.production", "certs/servidor.pem", "id_rsa", "app.py"):
        _escribir(repo / nombre, "x\n")
    _commit(repo)
    assert publicar_carpeta.vista_previa("demo")["agregados"] == ["app.py"]
