"""La bitácora de llamados (puente/llamados.py, tablero #113): quién convocó a qué IA, para qué y cómo terminó.

GET /api/llamados?limite=40&desde=0 — del más nuevo al más viejo. Solo lectura, pero dice en qué trabaja cada
proyecto: como las demás rutas con datos, exige X-Orq y origen local (ninguna web abierta la puede leer).
"""

import anyio
from fastapi import APIRouter, Request

from .. import llamados

router = APIRouter(prefix="/api/llamados")


@router.get("")
async def lista(request: Request, limite: int = 40, desde: int = 0):
    from ..panel import _origen_local

    _origen_local(request)
    filas = await anyio.to_thread.run_sync(lambda: llamados.recientes(limite, desde))
    return {"llamados": filas, "ultimo": max((f["id"] for f in filas), default=desde)}
