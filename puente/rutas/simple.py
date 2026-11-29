"""Rutas del modo simple (/api/simple)."""

import anyio
from fastapi import APIRouter, HTTPException, Request

from .. import estudio

router = APIRouter(prefix="/api/simple")


def _error(e: Exception):
    raise HTTPException(400, str(e))


@router.post("/crear")
async def crear(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    d = await request.json()
    try:
        return await anyio.to_thread.run_sync(estudio.crear, d.get("tipo", ""), d.get("nombre", ""))
    except Exception as e:  # noqa: BLE001
        _error(e)


@router.get("/proyectos")
def proyectos():
    try:
        return estudio.proyectos()
    except Exception as e:  # noqa: BLE001
        _error(e)


@router.post("/planificar")
async def planificar(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    d = await request.json()
    try:
        return await anyio.to_thread.run_sync(estudio.planificar, d.get("proyecto", ""), d.get("idea", ""))
    except Exception as e:  # noqa: BLE001
        _error(e)


@router.post("/construir")
async def construir(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    d = await request.json()
    try:
        return await anyio.to_thread.run_sync(estudio.construir, int(d.get("plan_id", 0)))
    except Exception as e:  # noqa: BLE001
        _error(e)


@router.get("/estado")
def estado(proyecto: str):
    try:
        return estudio.estado(proyecto)
    except Exception as e:  # noqa: BLE001
        _error(e)


@router.post("/probar")
async def probar(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    d = await request.json()
    try:
        return await anyio.to_thread.run_sync(estudio.probar, d.get("proyecto", ""))
    except Exception as e:  # noqa: BLE001
        _error(e)


@router.post("/detener")
async def detener(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    d = await request.json()
    try:
        return await anyio.to_thread.run_sync(estudio.detener, d.get("proyecto", ""))
    except Exception as e:  # noqa: BLE001
        _error(e)


@router.post("/aceptar")
async def aceptar(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    d = await request.json()
    try:
        return await anyio.to_thread.run_sync(estudio.aceptar, d.get("proyecto", ""))
    except Exception as e:  # noqa: BLE001
        _error(e)


@router.post("/volver")
async def volver(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    d = await request.json()
    try:
        return await anyio.to_thread.run_sync(estudio.volver, d.get("proyecto", ""))
    except Exception as e:  # noqa: BLE001
        _error(e)
