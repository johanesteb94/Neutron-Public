"""Node.js: se detecta por package.json y su lockfile dice el gestor (npm, pnpm, yarn o bun). Cada proyecto
administra sus dependencias: preparar instala con el lockfile congelado y SIN scripts de terceros (postinstall
incluido), y el comando de pruebas es solo el que package.json declara («test»)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import Deteccion

NOMBRE = "node"

# El orden importa: el primer lockfile que exista decide el gestor.
_LOCKFILES = (("pnpm-lock.yaml", "pnpm"), ("yarn.lock", "yarn"), ("package-lock.json", "npm"),
              ("bun.lockb", "bun"), ("bun.lock", "bun"))
_SECCIONES = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")


def detectar(carpeta: Path) -> Deteccion | None:
    if not (carpeta / "package.json").is_file():
        return None
    for archivo, gestor in _LOCKFILES:
        if (carpeta / archivo).is_file():
            return Deteccion(NOMBRE, manifiestos=["package.json"], lockfile=archivo, gestor=gestor)
    return Deteccion(NOMBRE, manifiestos=["package.json"], lockfile="", gestor="npm")


def _falta_gestor(gestor: str) -> str:
    if gestor == "bun":
        return f"Falta {gestor}: desde bun.sh"
    return f"Falta {gestor}: «corepack enable» lo activa (viene con Node)"


def faltantes(carpeta: Path) -> list[str]:
    salida = []
    if not shutil.which("node"):
        salida.append("Falta Node.js: instálalo con «winget install OpenJS.NodeJS.LTS» o desde nodejs.org")
    d = detectar(carpeta)
    gestor = d.gestor if d else "npm"
    if gestor in ("pnpm", "yarn", "bun") and not shutil.which(gestor):
        salida.append(_falta_gestor(gestor))
    return salida


def _argv_instalar(ejecutable: str, gestor: str, carpeta: Path) -> list[str]:
    if gestor == "npm":
        return [ejecutable, "ci", "--ignore-scripts", "--no-audit", "--no-fund"]
    if gestor == "pnpm":
        return [ejecutable, "install", "--frozen-lockfile", "--ignore-scripts"]
    if gestor == "yarn":
        if (carpeta / ".yarnrc.yml").is_file():
            return [ejecutable, "install", "--immutable", "--mode=skip-build"]
        return [ejecutable, "install", "--frozen-lockfile", "--ignore-scripts"]
    return [ejecutable, "install", "--frozen-lockfile", "--ignore-scripts"]  # bun


def preparar(repo: Path, destino: Path) -> dict:
    from .. import aislamiento, procesos
    from ..config import RAIZ
    inicio = time.time()
    fin = lambda modo, detalle="": {"modo": modo, "segundos": round(time.time() - inicio, 1), "detalle": detalle}
    d = detectar(destino)
    if d is None:
        return fin("ninguno")
    if not d.lockfile:
        return fin("ninguno", "sin lockfile: no se instala nada (el proyecto debe traer package-lock.json, "
                             "pnpm-lock.yaml o yarn.lock)")
    ejecutable = shutil.which(d.gestor)
    if not ejecutable:
        return fin("sin_herramienta", "\n".join(faltantes(destino)))
    cache = RAIZ / "cache-npm"
    cache.mkdir(exist_ok=True)
    env = {**os.environ, "npm_config_cache": str(cache)}
    aislamiento._ignorar(destino, "node_modules")
    argv = _argv_instalar(ejecutable, d.gestor, destino)
    try:
        r = procesos.correr(argv, cwd=destino, env=env, capture_output=True, text=True, encoding="utf-8",
                            errors="replace", timeout=900, creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired:
        return fin("fallo", "tiempo de espera agotado (900 s)")
    return fin("propio" if r.returncode == 0 else "fallo", (r.stderr + r.stdout)[-300:])


def comando_pruebas(carpeta: Path) -> list[str] | None:
    datos = _leer_package_json(carpeta / "package.json")
    if datos is None:
        return None
    scripts = datos.get("scripts")
    test = (scripts or {}).get("test") if isinstance(scripts, dict) else None
    if not test or "no test specified" in test:
        return None
    d = detectar(carpeta)
    gestor = d.gestor if d else "npm"
    return {"npm": ["npm", "test"], "pnpm": ["pnpm", "test"], "yarn": ["yarn", "test"],
            "bun": ["bun", "run", "test"]}[gestor]


def _leer_package_json(ruta: Path) -> dict | None:
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return datos if isinstance(datos, dict) else None


def _parsear(texto: str) -> dict | None:
    try:
        datos = json.loads(texto)
    except json.JSONDecodeError:
        return None
    return datos if isinstance(datos, dict) else None


def _deps(datos: dict) -> dict:
    salida = {}
    for seccion in _SECCIONES:
        bloque = datos.get(seccion)
        if isinstance(bloque, dict):
            salida.update(bloque)
    return salida


def dependencias_nuevas(directorio: Path, base: str) -> list[str]:
    if not base:
        return []
    actual = _leer_package_json(directorio / "package.json")
    if actual is None:
        return []
    from .. import procesos
    r = procesos.correr(["git", "-C", str(directorio), "show", f"{base}:./package.json"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    anterior = _parsear(r.stdout) if r.returncode == 0 else None
    deps_antes, deps_ahora = _deps(anterior or {}), _deps(actual)
    return sorted(f"npm: {nombre}@{version}" for nombre, version in deps_ahora.items()
                  if deps_antes.get(nombre) != version)
