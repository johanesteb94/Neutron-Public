"""El Estudio: los videos, música e imágenes que hizo Neutron, en una página para el dueño.

La carpeta es RAIZ/datos/estudio. Cada medio puede tener al lado un `<archivo>.json` con
{"titulo", "descripcion", "creado", "herramienta"}. El navegador reproduce con <video>/<audio>;
para abrirlo en VLC o en el reproductor de Windows se llama a puente/audio_local.py (otro módulo).

Solo define `router`; el panel lo incluye al final (rutas/__init__.py).
"""

import json
import os
import re
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from .. import tablero
from ..config import RAIZ

router = APIRouter()

PAGINA = Path(__file__).parent.parent / "panel" / "estudio.html"

EXT = {
    ".mp4": "video", ".webm": "video", ".mov": "video",
    ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".ogg": "audio", ".flac": "audio",
    ".png": "imagen", ".jpg": "imagen", ".gif": "imagen", ".webp": "imagen", ".svg": "imagen",
}
# Un SVG puede llevar código: imagen_libre ya rechaza los que lo traen, y además se sirve sin poder ejecutar nada.
_CSP_SVG = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"

_PERMITIDO = re.compile(r"^[A-Za-z0-9 _.\-/áéíóúñÁÉÍÓÚÑ]+$")


def carpeta() -> Path:
    """La carpeta del Estudio; se crea si todavía no existe."""
    ruta = RAIZ / "datos" / "estudio"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def _medio(nombre: str) -> Path:
    """Un medio de la carpeta del Estudio. Nada fuera de ella."""
    limpio = (nombre or "").strip()
    if (not limpio or ".." in limpio or not _PERMITIDO.match(limpio)
            or Path(limpio).is_absolute() or ":" in limpio):
        raise HTTPException(404, "No encuentro ese archivo en el Estudio")
    raiz = carpeta().resolve()
    ruta = (raiz / limpio).resolve()
    try:
        ruta.relative_to(raiz)
    except ValueError:
        raise HTTPException(404, "No encuentro ese archivo en el Estudio") from None
    if ruta.suffix.lower() not in EXT or not ruta.is_file():
        raise HTTPException(404, "No encuentro ese archivo en el Estudio")
    return ruta


def _ficha(ruta: Path) -> dict:
    """Lo que dice el .json de al lado, si hay. Lo demás son datos: si está roto, se ignora."""
    datos = {}
    lado = ruta.parent / (ruta.name + ".json")
    try:
        crudo = json.loads(lado.read_text(encoding="utf-8"))
        if isinstance(crudo, dict):
            datos = crudo
    except (OSError, ValueError):
        datos = {}
    return {
        "titulo": str(datos.get("titulo") or ""),
        "descripcion": str(datos.get("descripcion") or ""),
    }


def _abrir(ruta: Path):
    """Abre un archivo en el reproductor del sistema. Vive en audio_local (otro módulo)."""
    from .. import audio_local

    return audio_local.abrir(ruta)


def _explorar(argv: list[str]) -> dict:
    """Abre el Explorador de Windows con un argv fijo. Es la única que lanza procesos."""
    try:
        subprocess.Popen(argv)
    except OSError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True}


def _reproductor():
    """Qué reproductor hay: "vlc" o "windows". None si audio_local todavía no está."""
    try:
        from .. import audio_local

        return audio_local.reproductor()
    except Exception:
        return None


def _audio():
    """El módulo de música local, importado dentro para que las pruebas lo reemplacen."""
    from .. import audio_local

    return audio_local


# El estado de la instalación de la música vive en la memoria del proceso: lo consulta el panel
# cada pocos segundos mientras corre, y se protege con un candado porque lo toca un hilo aparte.
_BLOQUEO = threading.Lock()
_INSTALACION = {"corriendo": False, "paso": "", "inicio": None, "resultado": None}


def _sugerencia() -> str:
    """La primera unidad que no sea la del sistema (D: a Z:) con más de 25 GB libres."""
    sistema = os.environ.get("SystemRoot") or "C:\\Windows"
    disco_sistema = Path(sistema).drive
    for letra in "DEFGHIJKLMNOPQRSTUVWXYZ":
        unidad = f"{letra}:\\"
        if not Path(unidad).exists():
            continue
        if disco_sistema and os.path.normcase(f"{letra}:") == os.path.normcase(disco_sistema):
            continue
        try:
            libre = shutil.disk_usage(unidad).free / 1024**3
        except OSError:
            continue
        if libre > 25:
            return f"{letra}:\\Neutron-paquetes\\musica"
    return f"{disco_sistema}\\Neutron-paquetes\\musica"


@router.get("/estudio")
def pagina():
    """La página del Estudio."""
    return FileResponse(PAGINA, headers={"Cache-Control": "no-store"})


@router.get("/api/estudio")
def listar(request: Request):
    """Los medios del Estudio, del más reciente al más viejo (hasta 300)."""
    from ..panel import _origen_local

    _origen_local(request)
    raiz = carpeta()
    medios = []
    for ruta in raiz.rglob("*"):
        if not ruta.is_file() or ruta.suffix.lower() not in EXT:
            continue
        try:
            info = ruta.stat()
        except OSError:
            continue
        ficha = _ficha(ruta)
        medios.append({
            "nombre": ruta.relative_to(raiz).as_posix(),
            "tipo": EXT[ruta.suffix.lower()],
            "bytes": info.st_size,
            "fecha": datetime.fromtimestamp(info.st_mtime).astimezone().isoformat(timespec="seconds"),
            "titulo": ficha["titulo"],
            "descripcion": ficha["descripcion"],
            "mtime": info.st_mtime,
        })
    medios.sort(key=lambda m: m["mtime"], reverse=True)
    for medio in medios:
        medio.pop("mtime", None)
    hay_vlc = _reproductor() == "vlc"
    return {
        "carpeta": str(raiz),
        "reproductor": "vlc" if hay_vlc else "windows",
        "medios": medios[:300],
    }


@router.get("/estudio/medio/{nombre:path}")
def ver_medio(nombre: str):
    """Sirve el archivo para que el navegador lo reproduzca (Starlette maneja Range)."""
    ruta = _medio(nombre)
    cabeceras = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}
    if ruta.suffix.lower() == ".svg":
        cabeceras["Content-Security-Policy"] = _CSP_SVG
    return FileResponse(ruta, headers=cabeceras)


@router.post("/api/estudio/abrir")
async def abrir(request: Request):
    """Abre el medio en el reproductor del sistema."""
    from ..panel import _origen_local

    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    nombre = str((datos or {}).get("nombre") or "")
    ruta = _medio(nombre)
    return _abrir(ruta)


@router.post("/api/estudio/carpeta")
async def en_la_carpeta(request: Request):
    """Abre el Explorador en la carpeta del Estudio, con el medio seleccionado si lo piden."""
    from ..panel import _origen_local

    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    nombre = str((datos or {}).get("nombre") or "")
    if nombre:
        ruta = _medio(nombre)
        argv = ["explorer.exe", "/select,", str(ruta)]
    else:
        argv = ["explorer.exe", str(carpeta().resolve())]
    return _explorar(argv)


@router.post("/api/estudio/cambio")
async def pedir_cambio(request: Request):
    """Deja el pedido del dueño en el tablero para que Claude lo haga."""
    from ..panel import _origen_local

    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    datos = datos or {}
    nombre = str(datos.get("nombre") or "")
    pedido = str(datos.get("pedido") or "").strip()
    if not 3 <= len(pedido) <= 2000:
        raise HTTPException(400, "Cuéntame qué quieres cambiar")
    ruta = _medio(nombre)
    ficha = _ficha(ruta)
    detalle = pedido + "\n\nArchivo: " + str(ruta)
    if ficha["descripcion"]:
        detalle += "\n\n" + ficha["descripcion"]
    item = tablero.agregar(
        f"Estudio: cambiar {nombre}",
        detalle=detalle,
        etiqueta="estudio",
        prioridad=2,
        autor="dueno",
    )
    return {"ok": True, "tablero": item}


@router.get("/api/estudio/musica")
def musica(request: Request):
    """El estado de la música local, la instalación en curso y una carpeta sugerida."""
    from ..panel import _origen_local

    _origen_local(request)
    with _BLOQUEO:
        instalacion = dict(_INSTALACION)
        if instalacion.get("inicio") is not None:
            instalacion["inicio"] = instalacion["inicio"].isoformat()
    return {
        "estado": _audio().estado(),
        "instalacion": instalacion,
        "sugerencia": _sugerencia(),
    }


@router.post("/api/estudio/musica/revisar")
async def revisar(request: Request):
    """Revisa la carpeta elegida antes de instalar: espacio, unidad y avisos."""
    from ..panel import _origen_local

    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    destino = str((datos or {}).get("destino") or "")
    try:
        return _audio().revisar_destino(destino)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/api/estudio/musica/instalar")
async def instalar_musica(request: Request):
    """Arranca la instalación en un hilo aparte y responde de inmediato."""
    from ..panel import _origen_local

    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    datos = datos or {}
    destino = str(datos.get("destino") or "")
    if datos.get("confirmo") is not True:
        raise HTTPException(400, "Confirma la instalación")

    audio = _audio()
    with _BLOQUEO:
        if _INSTALACION["corriendo"]:
            raise HTTPException(409, "Ya se está instalando")
        _INSTALACION.update(corriendo=True, paso="", inicio=datetime.now().astimezone(),
                            resultado=None)

    def avance(nombre):
        with _BLOQUEO:
            _INSTALACION["paso"] = nombre

    def correr():
        resultado = None
        try:
            resultado = audio.instalar(destino, avance=avance)
        except Exception as error:  # un fallo inesperado no debe dejar el estado colgado
            resultado = {"ok": False, "error": str(error)}
        finally:
            with _BLOQUEO:
                _INSTALACION.update(corriendo=False, resultado=resultado)

    threading.Thread(target=correr, daemon=True).start()
    return {"ok": True, "empezo": True}
