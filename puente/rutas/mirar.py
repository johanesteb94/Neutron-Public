"""Mirar cómo investiga la IA local (tablero #148): la página /mirar y lo que lee.

La sesión la escribe quien investiga (puente/mirar.py); aquí solo se lee. Desde la página también se puede pedir una
investigación nueva: corre en un hilo de este proceso, una a la vez (usa el modelo local).

Solo define `router`; el panel lo incluye al final (rutas/__init__.py).
"""

import threading
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

router = APIRouter()

PAGINA = Path(__file__).parent.parent / "panel" / "mirar.html"
_CORRIENDO = threading.Lock()


def _mirar():
    from .. import mirar
    return mirar


def _investigar():
    from .. import investigar
    return investigar


@router.get("/mirar")
def pagina():
    return FileResponse(PAGINA, headers={"Cache-Control": "no-store"})


@router.get("/api/mirar")
def recientes(request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    return {"sesiones": _mirar().recientes(10), "sitios": _investigar().sitios(),
            "ocupado": _CORRIENDO.locked()}


@router.get("/api/mirar/{ident}")
def eventos(ident: str, request: Request, desde: int = 0):
    from ..panel import _origen_local
    _origen_local(request)
    try:
        return _mirar().leer(ident, desde)
    except ValueError:
        raise HTTPException(400, "Sesión inválida") from None
    except FileNotFoundError:
        raise HTTPException(404, "No encuentro esa sesión") from None


@router.get("/mirar/captura/{ident}/{n}")
def captura(ident: str, n: int):
    try:
        return FileResponse(_mirar().captura(ident, n), media_type="image/jpeg",
                            headers={"Cache-Control": "no-store"})
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "No hay esa captura") from None


@router.post("/api/mirar/investigar")
async def investigar(request: Request):
    """Empieza una investigación que se puede mirar en vivo. Devuelve el id de la sesión."""
    from ..panel import _origen_local
    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    pregunta = " ".join(str((datos or {}).get("pregunta") or "").split())[:500]
    if len(pregunta) < 5:
        raise HTTPException(400, "Escribe la pregunta")
    if not _CORRIENDO.acquire(blocking=False):
        raise HTTPException(409, "Ya hay una investigación en curso: mírala o espera a que termine")
    try:
        sesion = _mirar().Sesion(pregunta)
    except Exception:
        _CORRIENDO.release()
        raise
    inv = _investigar()

    def correr():
        try:
            inv.investigar(pregunta, observar=sesion)
        except Exception:  # noqa: BLE001 — investigar() ya dejó el «fin» con el error en la sesión
            pass
        finally:
            _CORRIENDO.release()

    threading.Thread(target=correr, daemon=True).start()
    return {"ok": True, "id": sesion.id}
