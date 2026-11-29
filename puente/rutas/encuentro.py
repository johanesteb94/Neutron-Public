"""Rutas del encuentro entre equipos: ver si está el disco y poner al día este equipo.

La lógica vive en puente/encuentro.py (buscar y sincronizar). Aquí solo se expone al panel:
el estado (¿está conectado el disco portátil?) y la sincronización, que corre fuera del bucle
porque git y las copias tardan. Solo define `router`; el panel lo incluye al final
(rutas/__init__.py).
"""

import anyio
from fastapi import APIRouter, Request

from .. import encuentro

router = APIRouter(prefix="/api/encuentro")


@router.get("/estado")
def estado(request: Request):
    """¿Está conectado el disco del encuentro? Y, si sí, en qué carpeta."""
    from ..panel import _origen_local

    _origen_local(request)
    carpeta = encuentro.buscar()
    return {"conectado": carpeta is not None, "carpeta": str(carpeta) if carpeta is not None else None}


@router.post("/sincronizar")
async def sincronizar(request: Request):
    """Trae lo del otro equipo y lleva lo de este. Devuelve las líneas para mostrar tal cual."""
    from ..panel import _origen_local

    _origen_local(request)
    r = await anyio.to_thread.run_sync(encuentro.sincronizar)  # git y copias: fuera del bucle
    return {"lineas": r["lineas"], "neutron_cambio": r["neutron_cambio"]}
