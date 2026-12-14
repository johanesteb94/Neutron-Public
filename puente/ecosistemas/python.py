"""Python: el de siempre (aislamiento.preparar_entorno, con uv), detrás del contrato común. No cambia nada de cómo
se prepara: solo se detecta y se nombra igual que los demás."""

from __future__ import annotations

import shutil
from pathlib import Path

from . import Deteccion

NOMBRE = "python"
# requirements-dev.txt cuenta (2026-11-30): las plantillas del modo simple (juego web) traen solo ese, para pytest, junto
# a index.html; sin él se detectaba «estático», dev quedaba sin .venv y la verificación al integrar fallaba con «el
# sistema no puede encontrar la ruta» (tarea 272: marcada «Sirve», nunca llegó al proyecto).
MANIFIESTOS = ("pyproject.toml", "requirements.txt", "requirements-dev.txt", "setup.py", "setup.cfg")
DEPENDENCIAS = ("requirements.txt", "requirements-dev.txt", "pyproject.toml")


def detectar(carpeta: Path) -> Deteccion | None:
    hallados = [m for m in MANIFIESTOS if (carpeta / m).is_file()]
    if not hallados:
        return None
    lock = next((l for l in ("uv.lock", "poetry.lock", "Pipfile.lock") if (carpeta / l).is_file()), "")
    gestor = {"uv.lock": "uv", "poetry.lock": "poetry", "Pipfile.lock": "pipenv"}.get(lock, "uv")
    return Deteccion(NOMBRE, manifiestos=hallados, lockfile=lock, gestor=gestor)


def faltantes(carpeta: Path) -> list[str]:
    salida = []
    if not shutil.which("uv"):
        salida.append("Falta uv (prepara los entornos de Python): viene con el instalador de Neutron; si falta, reinstálalo o «winget install astral-sh.uv»")
    return salida


def preparar(repo: Path, destino: Path) -> dict:
    from .. import aislamiento
    return aislamiento.preparar_entorno(repo, destino)


def comando_pruebas(carpeta: Path) -> list[str] | None:
    """Python no declara un comando de pruebas propio (pytest es una costumbre, no una declaración): lo dice el
    perfil del proyecto. La etapa 2 lo propondrá para que la persona lo confirme."""
    return None


def dependencias_nuevas(directorio: Path, base: str) -> list[str]:
    from .. import aislamiento
    return aislamiento.dependencias_nuevas(str(directorio), base)
