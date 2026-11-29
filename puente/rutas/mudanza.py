"""Rutas de la mudanza de Neutron: exportar todo a un .zip y traerlo de vuelta."""

import tempfile
from pathlib import Path

import anyio
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from .. import mudanza

router = APIRouter(prefix="/api/mudanza")


@router.post("/exportar")
async def exportar(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    archivo = await anyio.to_thread.run_sync(mudanza.exportar)  # copia la base y comprime: fuera del bucle
    return {"archivo": archivo.name, "tamano": archivo.stat().st_size}


@router.get("/descargar")
def descargar(archivo: str):
    """Solo archivos .zip dentro de datos\\mudanzas: cualquier otra ruta se rechaza."""
    carpeta = mudanza.carpeta().resolve()
    destino = (carpeta / archivo).resolve()
    if destino.parent != carpeta or destino.suffix.lower() != ".zip" or not destino.is_file():
        raise HTTPException(404)
    return FileResponse(destino, media_type="application/zip", filename=destino.name)


@router.post("/importar")
async def importar(request: Request, archivo: UploadFile = File(...)):
    from ..panel import _origen_local

    _origen_local(request)
    datos = await archivo.read()
    if not datos:
        raise HTTPException(400, "El archivo está vacío")
    with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        tmp.write(datos)
        ruta = Path(tmp.name)
    try:
        return mudanza.importar(ruta)
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        ruta.unlink(missing_ok=True)


@router.post("/memoria_ia")
async def memoria_ia(request: Request):
    from ..panel import _origen_local

    _origen_local(request)
    d = await request.json()
    try:
        return mudanza.importar_memoria_ia(d.get("ia", ""), d.get("texto", ""), d.get("proyecto", "general"))
    except ValueError as e:
        raise HTTPException(400, str(e))
