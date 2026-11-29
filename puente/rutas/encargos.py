"""Rutas de los encargos que se arman solos (puente/encargos.py): armar un plan, verlo, lanzarlo o descartarlo."""

import anyio
from fastapi import APIRouter, HTTPException, Request

from .. import encargos

router = APIRouter(prefix="/api/encargos")


@router.get("")
def lista(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    return encargos.listar()


@router.post("/armar")
async def armar(request: Request):
    """Pedido en palabras normales → plan «por aprobar» (modelo local: decenas de segundos, fuera del bucle)."""
    from ..panel import _origen_local

    _origen_local(request)
    datos = await request.json()
    try:
        return await anyio.to_thread.run_sync(encargos.armar, datos.get("proyecto", ""), datos.get("pedido", ""))
    except (ValueError, PermissionError) as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(503, str(e))


@router.post("/lanzar")
async def lanzar(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    datos = await request.json()
    try:
        tareas = await anyio.to_thread.run_sync(encargos.lanzar, int(datos.get("id", 0)), datos.get("piezas") or None)
    except (ValueError, PermissionError) as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    return {"tareas": tareas}


@router.post("/descartar")
async def descartar(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    try:
        encargos.descartar(int((await request.json()).get("id", 0)))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}
