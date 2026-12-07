"""La voz local (Piper) en el Estudio, igual que la música: instalación opcional en la carpeta
que elija el dueño y una prueba hablada con el texto que escriba.

Solo define `router`; el panel lo incluye al final (rutas/__init__.py).
"""

import os
import shutil
import threading
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from ..config import RAIZ
from ..voz_local import todas_las_voces

router = APIRouter()

# El estado de la instalación de la voz vive en la memoria del proceso, igual que el de la música:
# lo consulta el panel cada pocos segundos y lo toca un hilo aparte.
_BLOQUEO = threading.Lock()
_INSTALACION = {"corriendo": False, "paso": "", "inicio": None, "resultado": None}


def _voz():
    """El módulo de voz local, importado dentro para que las pruebas lo reemplacen."""
    from .. import voz_local

    return voz_local


def _sugerencia() -> str:
    """La primera unidad que no sea la del sistema (D: a Z:) con más de 1 GB libre."""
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
        if libre > 1:
            return f"{letra}:\\Neutron-paquetes\\voz"
    return f"{disco_sistema}\\Neutron-paquetes\\voz"


@router.get("/api/estudio/voz")
def voz(request: Request):
    """El estado de la voz local, la instalación en curso, una carpeta sugerida y las voces."""
    from ..panel import _origen_local

    _origen_local(request)
    with _BLOQUEO:
        instalacion = dict(_INSTALACION)
        if instalacion.get("inicio") is not None:
            instalacion["inicio"] = instalacion["inicio"].isoformat()
    return {
        "estado": _voz().estado(),
        "instalacion": instalacion,
        "sugerencia": _sugerencia(),
        "voces": [{"id": v, "nombre": info["nombre"], "licencia": info["licencia"]}
                  for v, info in todas_las_voces().items()],
    }


@router.post("/api/estudio/voz/revisar")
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
        return _voz().revisar_destino(destino)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None


@router.post("/api/estudio/voz/instalar")
async def instalar_voz(request: Request):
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

    voz_mod = _voz()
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
            resultado = voz_mod.instalar(destino, avance=avance)
        except Exception as error:  # un fallo inesperado no debe dejar el estado colgado
            resultado = {"ok": False, "error": str(error)}
        finally:
            with _BLOQUEO:
                _INSTALACION.update(corriendo=False, resultado=resultado)

    threading.Thread(target=correr, daemon=True).start()
    return {"ok": True, "empezo": True}


@router.post("/api/estudio/voz/instalar_natural")
async def instalar_natural(request: Request):
    """Lola (Qwen3-TTS, la más natural): aparte, porque pide ~6 GB y una tarjeta NVIDIA. Mismo hilo y mismo estado que
    la instalación de la voz; va en la carpeta de la voz que ya está."""
    from ..panel import _origen_local

    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    if (datos or {}).get("confirmo") is not True:
        raise HTTPException(400, "Confirma la instalación")
    voz_mod = _voz()
    with _BLOQUEO:
        if _INSTALACION["corriendo"]:
            raise HTTPException(409, "Ya se está instalando")
        _INSTALACION.update(corriendo=True, paso="", inicio=datetime.now().astimezone(), resultado=None)

    def avance(nombre):
        with _BLOQUEO:
            _INSTALACION["paso"] = nombre

    def correr():
        resultado = None
        try:
            resultado = voz_mod.instalar_qwen(avisar=avance)
        except Exception as error:  # un fallo inesperado no debe dejar el estado colgado
            resultado = {"ok": False, "error": str(error)}
        finally:
            with _BLOQUEO:
                _INSTALACION.update(corriendo=False, resultado=resultado)

    threading.Thread(target=correr, daemon=True).start()
    return {"ok": True, "empezo": True}


@router.post("/api/estudio/voz/probar")
async def probar(request: Request):
    """Genera una prueba hablada para reproducirla en el Estudio."""
    from ..panel import _origen_local

    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    datos = datos or {}
    voz = str(datos.get("voz") or "")
    texto = str(datos.get("texto") or "")
    if voz not in todas_las_voces():
        raise HTTPException(400, "Esa voz no está disponible")
    carpeta_estudio = RAIZ / "datos" / "estudio"
    carpeta_estudio.mkdir(parents=True, exist_ok=True)
    nombre = f"prueba-voz-{voz}.wav"
    resultado = _voz().hablar(texto, carpeta_estudio / nombre, voz=voz)
    if not resultado.get("ok"):
        raise HTTPException(400, resultado.get("error") or "No se pudo generar la voz")
    # Si Lola no pudo hablar (tarjeta ocupada), habló Dora: se dice en vez de esconderlo.
    return {"ok": True, "nombre": nombre, "aviso": resultado.get("aviso") or ""}
