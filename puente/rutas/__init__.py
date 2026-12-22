"""Rutas del panel que viven en su propio archivo (Neutron v2).

Cada módulo de esta carpeta define `router` (un APIRouter de FastAPI) y el panel los incluye
solo al final de panel.py. Así varias tareas pueden sumar pantallas y endpoints sin tocar las
mismas líneas de panel.py (2026-10-27: cuatro tareas en paralelo sobre el panel). Para la
protección de las acciones, importar dentro del módulo: `from ..panel import _origen_local`.
"""

import importlib
import pkgutil

# El .exe (PyInstaller) no ve los módulos con pkgutil: se nombran aquí también (una prueba
# avisa si falta uno; scripts/neutron.spec los mete como hiddenimports).
CONOCIDOS: tuple[str, ...] = ("agentes", "android", "asesores_web", "colibri", "encargos", "encuentro", "estudio", "experto", "llamados", "mapa", "mirar", "mudanza", "oficina", "recursos", "repositorio", "salud", "simple", "simple_pagina", "sonidos", "tablero", "vigilantes", "voz")


def incluir(app) -> list[str]:
    """Incluye en la app el `router` de cada módulo de esta carpeta. Devuelve los nombres."""
    nombres = sorted({m.name for m in pkgutil.iter_modules(__path__)} | set(CONOCIDOS))
    incluidos = []
    for nombre in nombres:
        modulo = importlib.import_module(f"{__name__}.{nombre}")
        if hasattr(modulo, "router"):
            app.include_router(modulo.router)
            incluidos.append(nombre)
    return incluidos
