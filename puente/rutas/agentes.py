"""Ruta del directorio de agentes (puente/agentes.py): quién es quién y qué hizo cada uno por última vez."""

import anyio
from fastapi import APIRouter, Request

from .. import agentes

router = APIRouter(prefix="/api/agentes")


@router.get("")
async def lista(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    return await anyio.to_thread.run_sync(agentes.directorio)
