"""El mapa de un proyecto hecho con Graphify (puente/grafo.py).

grafo.escribir_mapa(repo) deja <repo>/.neutron/mapa/ARBOL.md y ARBOL.html. Aquí se sirve el HTML y se
arma a voluntad desde el panel. Armar tarda unos 15 s la primera vez, así que el GET solo lee y el POST
lo arma en un hilo. Es local y sin modelo: vale también para proyectos solo_local.

Solo define `router`; el panel lo incluye al final (rutas/__init__.py).
"""

import time
from datetime import datetime
from pathlib import Path

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from .. import catalogo, grafo

router = APIRouter()

ARBOL = Path(".neutron") / "mapa" / "ARBOL.html"


def _ruta(proyecto: str) -> Path:
    """La carpeta del proyecto en este equipo, según el catálogo."""
    datos = catalogo.listar()
    if proyecto not in datos:
        raise HTTPException(404, "No conozco ese proyecto")
    if not datos[proyecto].get("existe"):
        raise HTTPException(404, "La carpeta del proyecto no existe en este equipo")
    return Path(datos[proyecto]["ruta"])


def _arbol(proyecto: str) -> Path:
    return _ruta(proyecto) / ARBOL


@router.get("/mapa/{proyecto}")
def ver_mapa(proyecto: str):
    """El mapa ya armado. Solo lee: un GET no gasta 15 s de CPU porque sí."""
    arbol = _arbol(proyecto)
    if not arbol.is_file():
        raise HTTPException(404, "Todavía no hay mapa: ármalo desde Proyectos")
    return FileResponse(arbol, headers={"Cache-Control": "no-store"})


@router.post("/api/proyectos/{proyecto}/mapa")
async def armar_mapa(proyecto: str, request: Request):
    """Arma el mapa (Graphify, ~15 s la primera vez) y lo deja en la carpeta del proyecto."""
    from ..panel import _origen_local

    _origen_local(request)
    ruta = _ruta(proyecto)
    inicio = time.monotonic()
    hecho = await anyio.to_thread.run_sync(grafo.escribir_mapa, ruta)
    if not hecho:
        return JSONResponse(status_code=500, content={"ok": False, "error": "No se pudo armar el mapa"})
    return {"ok": True, "url": f"/mapa/{proyecto}", "segundos": round(time.monotonic() - inicio, 3)}


@router.get("/api/proyectos/{proyecto}/mapa")
def estado_mapa(proyecto: str, request: Request):
    """Si hay mapa y de cuándo es. Lo llama el panel para decidir si mostrar el botón."""
    from ..panel import _origen_local

    _origen_local(request)
    arbol = _arbol(proyecto)
    if not arbol.is_file():
        return {"hay": False, "url": f"/mapa/{proyecto}", "fecha": None}
    fecha = datetime.fromtimestamp(arbol.stat().st_mtime).astimezone().isoformat(timespec="seconds")
    return {"hay": True, "url": f"/mapa/{proyecto}", "fecha": fecha}
