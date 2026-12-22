"""El repositorio público en el panel (puente/estadisticas_publicas.py): descargas, visitas, clones y estrellas.

GET /api/repositorio — lo guardado (sin red). POST /api/repositorio/tomar — una toma nueva ahora (solo lee GitHub).
"""

import anyio
from fastapi import APIRouter, HTTPException, Request

from .. import estadisticas_publicas as ep

router = APIRouter(prefix="/api/repositorio")


@router.get("")
async def ver(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    return await anyio.to_thread.run_sync(ep.resumen)


@router.post("/tomar")
async def tomar(request: Request):
    from ..panel import _origen_local

    _origen_local(request)

    def toma():
        ep.guardar(ep.tomar())
        return ep.resumen()
    try:
        return await anyio.to_thread.run_sync(toma)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e)) from e
