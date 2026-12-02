"""Rutas del tablero de trabajo compartido (GET /api/tablero y POST de acciones).

Las POST vienen del panel: llevan _origen_local (importado dentro de cada función, para no
crear un ciclo con panel.py) y el autor «dueno».
"""

from fastapi import APIRouter, HTTPException, Request

from .. import tablero

router = APIRouter()


@router.get("/api/tablero")
def tablero_lista():
    """El tablero completo, con sus notas, para pintar la pestaña Tablero."""
    return tablero.listar()


@router.get("/api/tablero/buscar")
def tablero_buscar(q: str = ""):
    """Por palabras, en pendientes con sus notas y en tareas."""
    return tablero.buscar(q)


@router.post("/api/tablero")
async def tablero_agregar(request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    try:
        item_id = tablero.agregar(d.get("titulo", ""), d.get("detalle", ""), d.get("etiqueta", ""),
                                  d.get("prioridad", 2), d.get("depende_de", ""), autor="dueno",
                                  proyecto=d.get("proyecto") or None, cajon="ideas" if d.get("idea") else "")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"id": item_id}


@router.post("/api/tablero/{id}/tomar")
async def tablero_tomar(id: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    try:
        return tablero.tomar(id, "dueno")
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/tablero/{id}/nota")
async def tablero_nota(id: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    try:
        tablero.nota(id, "dueno", d.get("texto", ""))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/api/tablero/{id}/cerrar")
async def tablero_cerrar(id: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    try:
        tablero.cerrar(id, "dueno", d.get("resumen", ""), d.get("estado", "hecha"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/api/tablero/{id}/liberar")
async def tablero_liberar(id: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    try:
        tablero.liberar(id, "dueno")
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/api/tablero/{id}/mover")
async def tablero_mover(id: int, request: Request):
    """A «Esta semana» (máx. 5), a «Ideas» o de vuelta a la lista."""
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    try:
        return tablero.mover(id, d.get("cajon", ""), "dueno")
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/tablero/revision")
def tablero_revision():
    """Los números del tablero y lo que lleva 3 semanas o más quieto, para la revisión semanal."""
    return {"resumen": tablero.resumen(),
            "quietos": [{k: i[k] for k in ("id", "titulo", "proyecto", "ultimo")} for i in tablero.quietos()]}


@router.post("/api/tablero/revision")
async def tablero_revisar(request: Request):
    """La revisión semanal: {ids: [..], accion: ideas | descartar | seguir}."""
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    try:
        return {"hecho": tablero.revisar(d.get("ids") or [], d.get("accion", ""), "dueno")}
    except ValueError as e:
        raise HTTPException(400, str(e))
