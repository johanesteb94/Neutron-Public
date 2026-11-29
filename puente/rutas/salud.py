"""Ruta del tablero de salud: cómo le va a Neutron con su propio registro (puente/salud.py)."""

import anyio
from fastapi import APIRouter, Request

from .. import salud

router = APIRouter(prefix="/api/salud")


@router.get("")
async def medir(request: Request, dias: int = 30):
    """Aciertos, tiempos y tokens por modelo, por qué falla lo que falla y lo que eso sugiere."""
    from ..panel import _origen_local

    _origen_local(request)
    m = await anyio.to_thread.run_sync(salud.medir, max(1, min(dias, 365)))
    return m | {"consejos": salud.consejos(m)}
