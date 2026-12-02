"""Rutas del navegador de asesores dentro de la app de escritorio.

El navegador (y la sesión de cada sitio) viven en la app de Neutron (Neutron-app.bat).
Si el panel corre en el navegador normal, estas rutas responden 409: ahí no hay ventana
nativa donde escribir. Solo define `router`; el panel lo incluye al final (rutas/__init__.py).
"""

import functools

from fastapi import APIRouter, HTTPException, Request

import anyio

from .. import asesores_web, escritorio, llamados
from ..privacidad import ErrorPrivacidad

router = APIRouter()

MSG_SIN_APP = "Abre la app de Neutron (Neutron-app.bat): el navegador de asesores vive ahí."


def _navegador():
    """El navegador de asesores, o 409 si el panel no corre dentro de la app de escritorio."""
    nav = escritorio.navegador_asesores()
    if nav is None:
        raise HTTPException(409, MSG_SIN_APP)
    return nav


@router.get("/api/asesores_web/estado")
def estado():
    """Disponible o no (¿corre dentro de la app?), las plataformas y si está encendido."""
    nav = escritorio.navegador_asesores()
    propias = {a.get("clave") for a in asesores_web.asesores_usuario() if a.get("clave")}
    plataformas = nav.plataformas() if nav is not None else []
    for p in plataformas:
        p["propio"] = p.get("id") in propias
    return {
        "disponible": nav is not None,
        "activo": asesores_web.NavegadorAsesores.activo(),
        "plataformas": plataformas,
        "mensaje": "" if nav is not None else MSG_SIN_APP,
    }


@router.post("/api/asesores_web/encender")
async def encender(request: Request):
    """Enciende los asesores en este equipo (equipo.yaml). Es decisión de la persona: solo desde el panel local."""
    from ..panel import _origen_local
    _origen_local(request)
    try:
        await anyio.to_thread.run_sync(asesores_web.encender)
    except (RuntimeError, OSError) as e:
        raise HTTPException(400, str(e))
    return estado()


@router.post("/api/asesores_web/abrir")
async def abrir(request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    nav = _navegador()
    try:  # en un hilo: una pestaña nueva tarda unos segundos en arrancar y el panel no debe esperar
        await anyio.to_thread.run_sync(nav.abrir, d.get("plataforma", ""))  # vacía = todas las pestañas
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "plataforma": d.get("plataforma", "")}


@router.post("/api/asesores_web/agregar")
async def agregar(request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    nombre = (d.get("nombre") or "").strip()
    url = (d.get("url") or "").strip()
    try:
        entrada = await anyio.to_thread.run_sync(asesores_web.agregar_asesor, nombre, url)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return entrada


@router.post("/api/asesores_web/quitar")
async def quitar(request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    clave = (d.get("clave") or "").strip()
    ok = await anyio.to_thread.run_sync(asesores_web.quitar_asesor, clave)
    if not ok:
        raise HTTPException(400, "Solo puedes quitar las IAs que agregaste tú.")
    return {"ok": True}


@router.post("/api/asesores_web/preguntar")
async def preguntar(request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    plataforma = (d.get("plataforma") or "").strip()
    pregunta = (d.get("pregunta") or "").strip()
    proyecto = d.get("proyecto") or ""
    if not plataforma or not pregunta:
        raise HTTPException(400, "Faltan plataforma o pregunta.")
    nav = _navegador()
    try:
        # Quién pregunta, para la bitácora de llamados: el MCP manda X-Neutron-Quien (claude u opencode); sin ella,
        # fue el panel. Se pasa explícito al hilo porque los hilos no heredan el contexto.
        quien = request.headers.get("x-neutron-quien") or "panel"
        respuesta = await anyio.to_thread.run_sync(
            functools.partial(llamados.con_quien, quien, nav.preguntar, plataforma, pregunta, proyecto))
    except (ValueError, RuntimeError, ErrorPrivacidad) as e:
        raise HTTPException(400, str(e))
    return {"respuesta": respuesta, "plataforma": plataforma, "archivo": nav.ultimo_archivo}


@router.get("/api/asesores/estado")
def estado_pasos():
    """Estado por pasos de las 4 plataformas (solo lectura, sin X-Orq)."""
    nav = escritorio.navegador_asesores()
    if nav is None:
        return {"activo": False, "plataformas": {}}
    return {"activo": nav.activo(), "plataformas": nav.estado()}


@router.post("/api/asesores/probar")
async def probar(request: Request):
    """Prueba una plataforma sin enviar nada: abre la pestaña, comprueba que no pida
    login y que exista el cuadro. Devuelve {ok, paso, detalle}."""
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    plataforma = (d.get("plataforma") or "").strip()
    if not plataforma:
        raise HTTPException(400, "Falta plataforma.")
    nav = _navegador()
    try:
        r = await anyio.to_thread.run_sync(nav.probar, plataforma)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    return r
