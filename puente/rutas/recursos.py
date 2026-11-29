"""Rutas de «Tu equipo»: cuánto consume Neutron y el equipo, y cuánto se ha gastado.

La lógica vive en puente/recursos.py. Medir recorre los procesos del equipo (~1 s): corre fuera del
bucle. Solo define `router`; el panel lo incluye al final (rutas/__init__.py).
"""

import anyio
from fastapi import APIRouter, Request

from .. import recursos

router = APIRouter(prefix="/api/recursos")


@router.get("")
async def medir(request: Request):
    """Memoria del equipo y de Neutron, modelos de Ollama, gasto y cuotas, con semáforo."""
    from ..panel import _origen_local

    _origen_local(request)
    return await anyio.to_thread.run_sync(recursos.medir)
