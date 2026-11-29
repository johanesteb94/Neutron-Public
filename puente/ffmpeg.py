"""Dónde está FFmpeg en este equipo (2026-11-26).

Primero el PATH; si no está, la carpeta de paquetes de Neutron (`<unidad>:\\Neutron-paquetes\\ffmpeg\\...\\bin`), donde
lo deja la descarga de video y música. Así un equipo nuevo no necesita tocar el PATH para que Neutron haga videos
o audio. Solo mira archivos: no descarga ni ejecuta nada.
"""

import os
import shutil
import sys
from functools import lru_cache
from pathlib import Path

NOMBRE = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"


def _unidades() -> list[Path]:
    if sys.platform != "win32":
        return [Path.home()]
    return [Path(f"{l}:\\") for l in "CDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{l}:\\").exists()]


@lru_cache(maxsize=1)
def _en_paquetes() -> str | None:
    for unidad in _unidades():
        base = unidad / "Neutron-paquetes" / "ffmpeg"
        if not base.is_dir():
            continue
        for candidato in [base / "bin" / NOMBRE, *sorted(base.glob(f"*/bin/{NOMBRE}"))]:
            if candidato.is_file():
                return str(candidato)
    return None


def ruta() -> str | None:
    """La ruta de FFmpeg, o None si no está."""
    return shutil.which("ffmpeg") or _en_paquetes()


def exe() -> str:
    """Lo que va en argv[0]: la ruta encontrada o «ffmpeg» (y el error de siempre si falta)."""
    return ruta() or "ffmpeg"


def entorno(env: dict | None = None) -> dict:
    """El entorno con la carpeta de FFmpeg al frente del PATH, para programas que lo llaman por su nombre."""
    env = dict(os.environ if env is None else env)
    encontrado = ruta()
    if encontrado:
        env["PATH"] = str(Path(encontrado).parent) + os.pathsep + env.get("PATH", "")
    return env
