"""Rutas de Colibri: encenderlo y apagarlo desde el panel (tarjeta «Tu equipo»).

La lógica vive en puente/colibri.py; el estado viaja con GET /api/recursos. Solo define `router`; el
panel lo incluye al final (rutas/__init__.py). Arrancar y parar son acciones: exigen origen local.
"""

import anyio
from fastapi import APIRouter, Request

from .. import colibri

router = APIRouter(prefix="/api/colibri")


@router.post("/arrancar")
async def arrancar(request: Request):
    """Enciende Colibri con el primer modelo que haya (solo en 127.0.0.1)."""
    from ..panel import _origen_local

    _origen_local(request)
    return {"mensaje": await anyio.to_thread.run_sync(colibri.arrancar)}


@router.post("/traer")
async def traer(request: Request):
    """Copia Colibri del disco portátil a este equipo (en segundo plano; el avance va en /api/recursos)."""
    from ..panel import _origen_local

    _origen_local(request)
    return {"mensaje": await anyio.to_thread.run_sync(colibri.traer)}


@router.post("/parar")
async def parar(request: Request):
    """Apaga Colibri y devuelve su memoria."""
    from ..panel import _origen_local

    _origen_local(request)
    return {"mensaje": await anyio.to_thread.run_sync(colibri.parar)}
