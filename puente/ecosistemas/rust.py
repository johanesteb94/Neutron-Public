"""Rust: cada proyecto de Cargo administra sus dependencias (Cargo.lock) y su toolchain. Neutron solo detecta,
prepara (cargo fetch --locked, sin build.rs) y supervisa, detrás del contrato común de ecosistemas.

Regla del proyecto: preparar no ejecuta código de terceros. `cargo fetch` descarga las dependencias que ya fija
Cargo.lock sin compilar nada ni correr build.rs, por eso es lo único que se corre aquí.
"""

from __future__ import annotations

import shutil
import subprocess
import time
import tomllib
from pathlib import Path

from . import Deteccion
from .. import procesos

NOMBRE = "rust"

_SECCIONES = ("dependencies", "dev-dependencies", "build-dependencies")


def detectar(carpeta: Path) -> Deteccion | None:
    if not (carpeta / "Cargo.toml").is_file():
        return None
    lock = "Cargo.lock" if (carpeta / "Cargo.lock").is_file() else ""
    return Deteccion(NOMBRE, manifiestos=["Cargo.toml"], lockfile=lock, gestor="cargo")


def faltantes(carpeta: Path) -> list[str]:
    if shutil.which("cargo") is None:
        return ["Falta Rust (cargo): instálalo con rustup desde rustup.rs («winget install Rustlang.Rustup»)"]
    return []


def preparar(repo: Path, destino: Path) -> dict:
    inicio = time.time()
    fin = lambda modo, detalle="": {"modo": modo, "segundos": round(time.time() - inicio, 1), "detalle": detalle}
    if not (destino / "Cargo.lock").is_file():
        return fin("ninguno", "sin Cargo.lock: no se descarga nada (el proyecto debe traer su Cargo.lock)")
    cargo = shutil.which("cargo")
    if cargo is None:
        return fin("sin_herramienta")
    from .. import aislamiento
    aislamiento._ignorar(destino, "target")
    try:
        r = procesos.correr([cargo, "fetch", "--locked"], cwd=destino, capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=900,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as e:
        return fin("fallo", f"TimeoutExpired: {e}"[:300])
    if r.returncode == 0:
        return fin("propio")
    return fin("fallo", (r.stderr + r.stdout).strip()[-300:])


def comando_pruebas(carpeta: Path) -> list[str] | None:
    """`cargo test` es el corredor que declara el propio ecosistema (a diferencia de Python, donde pytest es solo una
    costumbre): vale para cualquier proyecto de Cargo con [package] o [workspace]."""
    try:
        doc = tomllib.loads((carpeta / "Cargo.toml").read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError):
        return None
    if "package" in doc or "workspace" in doc:
        return ["cargo", "test", "--locked"]
    return None


def _deps(doc: dict) -> dict:
    """Las dependencias que se vigilan: [dependencies], [dev-dependencies], [build-dependencies],
    [workspace.dependencies] y las de cada plataforma ([target.<plataforma>.*])."""
    salida = {}
    for seccion in _SECCIONES:
        tabla = doc.get(seccion)
        if isinstance(tabla, dict):
            salida.update(tabla)
    target = doc.get("target")
    if isinstance(target, dict):
        for plataforma in target.values():
            if not isinstance(plataforma, dict):
                continue
            for seccion in _SECCIONES:
                tabla = plataforma.get(seccion)
                if isinstance(tabla, dict):
                    salida.update(tabla)
    ws = doc.get("workspace")
    if isinstance(ws, dict) and isinstance(ws.get("dependencies"), dict):
        salida.update(ws["dependencies"])
    return salida


def _forma(valor) -> str | None:
    """La clave con la que se compara y se reporta una dependencia; None si es local (path) o no cuenta."""
    if isinstance(valor, str):
        return valor
    if isinstance(valor, dict):
        if "path" in valor:
            return None
        if "git" in valor:
            return f"git={valor['git']}"
        if "version" in valor:
            return str(valor["version"])
    return None


def dependencias_nuevas(directorio: Path, base: str) -> list[str]:
    if not base:
        return []
    base_deps = {}
    r = procesos.correr(["git", "-C", str(directorio), "show", f"{base}:./Cargo.toml"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode == 0:
        try:
            base_deps = _deps(tomllib.loads(r.stdout))
        except tomllib.TOMLDecodeError:
            return []
    # Si el archivo no existía en base, base_deps queda vacío y todo lo actual es nuevo.
    try:
        doc = tomllib.loads((directorio / "Cargo.toml").read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, OSError):
        return []
    actuales = _deps(doc)
    salida = []
    for nombre in sorted(actuales):
        forma = _forma(actuales[nombre])
        if forma is None:
            continue
        if nombre not in base_deps or _forma(base_deps.get(nombre)) != forma:
            salida.append(f"cargo: {nombre} {forma}")
    return salida
