"""La oficinita (tablero #109): los agentes del directorio como oficinistas en pixel art.

Solo sirve el HTML; la página lee /api/agentes (solo lectura). /oficina es la página completa y
/oficina?incrustada=1 es solo el dibujo, para la tarjeta de Resumen.
"""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter()

PAGINA = Path(__file__).parent.parent / "panel" / "oficina.html"


@router.get("/oficina")
def oficina():
    return FileResponse(PAGINA, headers={"Cache-Control": "no-store"})
