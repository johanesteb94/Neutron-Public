"""Rutas de los vigilantes (puente/vigilantes.py): verlos y correr uno ahora."""

import anyio
from fastapi import APIRouter, HTTPException, Request

from .. import vigilantes

router = APIRouter(prefix="/api/vigilantes")


@router.get("")
def lista(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    return vigilantes.estado()


@router.post("/correr")
async def correr(request: Request):
    """Corre un vigilante ahora (lee una página o corre pruebas: fuera del bucle)."""
    from ..panel import _origen_local

    _origen_local(request)
    nombre = (await request.json()).get("nombre", "")
    try:
        return await anyio.to_thread.run_sync(vigilantes.correr, nombre)
    except ValueError as e:
        raise HTTPException(404, str(e))
