"""Página del modo simple (Neutron v2): Crear, Construyendo y Probar.

Este módulo solo sirve el HTML. Toda la lógica vive en la página, que habla con la API
de /api/simple (la construye otra tarea) y con las rutas que ya existen en el panel.
"""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

router = APIRouter()

PAGINA = Path(__file__).parent.parent / "panel" / "simple.html"


@router.get("/simple")
def simple_pagina():
    return FileResponse(PAGINA, headers={"Cache-Control": "no-store"})
