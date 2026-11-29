"""HTML estático (una página, una presentación, un video por código): sin manifiesto, sin dependencias, sin nada
que instalar. Se detecta solo si la raíz tiene un index.html y ningún otro ecosistema."""

from __future__ import annotations

from pathlib import Path

from . import Deteccion

NOMBRE = "estatico"


def detectar(carpeta: Path) -> Deteccion | None:
    if (carpeta / "index.html").is_file():
        return Deteccion(NOMBRE, manifiestos=["index.html"])
    return None


def faltantes(carpeta: Path) -> list[str]:
    return []


def preparar(repo: Path, destino: Path) -> dict:
    return {"modo": "ninguno", "segundos": 0, "detalle": "página estática: nada que instalar"}


def comando_pruebas(carpeta: Path) -> list[str] | None:
    return None  # la revisión de páginas (revisar_pagina, control_visual) la pide quien sabe qué mirar


def dependencias_nuevas(directorio: Path, base: str) -> list[str]:
    return []
