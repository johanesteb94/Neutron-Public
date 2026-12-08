"""La pestaña Android del panel: el entorno (CLI, Java, SDK), los teléfonos y sus acciones.

Solo define `router`; el panel lo incluye al final (rutas/__init__.py). Las capturas se guardan en
RAIZ/datos/android/capturas y nunca salen de esa carpeta. Las acciones exigen X-Orq, como el resto
del panel (`_origen_local`).
"""

import re
from datetime import datetime
from pathlib import Path

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from .. import android, registro
from ..config import RAIZ

router = APIRouter()

PAGINA = Path(__file__).parent.parent / "panel" / "android.html"
_NOMBRE = re.compile(r"^\d{8}-\d{6}\.png$")
SIN_APK = "Compila primero: la verificación del proyecto deja el APK en build/outputs/apk"


def carpeta() -> Path:
    """La carpeta de capturas del teléfono; se crea si todavía no existe."""
    ruta = RAIZ / "datos" / "android" / "capturas"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def _captura(nombre: str) -> Path:
    """Una captura de la carpeta, con el nombre exacto que produce esta ruta. Nada fuera de ella."""
    if not _NOMBRE.fullmatch(nombre or ""):
        raise HTTPException(404, "No encuentro esa captura")
    raiz = carpeta().resolve()
    ruta = (raiz / nombre).resolve()
    try:
        ruta.relative_to(raiz)
    except ValueError:
        raise HTTPException(404, "No encuentro esa captura") from None
    if not ruta.is_file():
        raise HTTPException(404, "No encuentro esa captura")
    return ruta


@router.get("/android")
def pagina():
    """La página del entorno Android."""
    return FileResponse(PAGINA, headers={"Cache-Control": "no-store"})


@router.get("/api/android")
async def estado(request: Request):
    """El resumen del entorno Android y los teléfonos conectados."""
    from ..panel import _origen_local

    _origen_local(request)
    return await anyio.to_thread.run_sync(android.resumen)


@router.post("/api/android/captura")
async def tomar_captura(request: Request):
    """Toma una captura del teléfono y la guarda en la carpeta de capturas."""
    from ..panel import _origen_local

    _origen_local(request)
    destino = carpeta() / (datetime.now().strftime("%Y%m%d-%H%M%S") + ".png")
    resultado = await anyio.to_thread.run_sync(lambda: android.captura(destino))
    ok = bool(resultado.get("ok"))
    return {
        "ok": ok,
        "nombre": destino.name if ok else "",
        "detalle": resultado.get("detalle", ""),
    }


@router.get("/api/android/captura/{nombre}")
def ver_captura(nombre: str, request: Request):
    """Sirve una captura guardada como imagen PNG."""
    from ..panel import _origen_local

    _origen_local(request)
    return FileResponse(_captura(nombre), media_type="image/png",
                        headers={"Cache-Control": "no-store"})


@router.post("/api/android/instalar")
async def instalar(request: Request):
    """Instala en el teléfono el APK que dejó la compilación de una tarea."""
    from ..panel import _origen_local

    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    try:
        tarea_id = int((datos or {}).get("tarea"))
    except (TypeError, ValueError):
        raise HTTPException(400, "Escribe el número de la tarea") from None

    tarea = registro.tarea(registro.conectar(), tarea_id)
    if not tarea:
        raise HTTPException(404, "No encuentro esa tarea")

    directorio = str(tarea.get("directorio") or "")
    apk = android.apk_de_tarea(directorio) if directorio else ""
    if not apk:
        return {"ok": False, "detalle": SIN_APK, "apk": ""}

    resultado = await anyio.to_thread.run_sync(lambda: android.instalar(apk))
    return {
        "ok": bool(resultado.get("ok")),
        "detalle": resultado.get("detalle", ""),
        "apk": apk,
    }
