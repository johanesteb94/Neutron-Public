"""Cine 3D en el Estudio: escribir la idea, ver una prueba y hacer el video, sin salir del panel.

Todo el trabajo lo hace puente/cine3d.py (fichas de datos, nunca código). Solo define `router`; el panel lo incluye al
final (rutas/__init__.py).
"""

import re
import unicodedata

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse

from .. import llamados
from ..config import CONFIG

router = APIRouter()


def _cine():
    from .. import cine3d
    return cine3d


async def _datos(request: Request) -> dict:
    from ..panel import _origen_local
    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    return datos if isinstance(datos, dict) else {}


def _nombre(titulo: str) -> str:
    """Un nombre de carpeta a partir de lo que escribió la persona, que no pise una película que ya existe."""
    base = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:40].strip("-") or "video"
    c, n, nombre = _cine(), 2, base
    while c.carpeta(nombre).exists():
        nombre, n = f"{base}-{n}", n + 1
    return nombre


def _todas() -> dict:
    c = _cine()
    peliculas = []
    for nombre in sorted(c.listar(), key=lambda n: -(c.carpeta(n) / "pelicula.json").stat().st_mtime):
        try:
            e = c.estado(nombre)
            peli = c.leer(nombre)
        except (ValueError, OSError):
            continue
        listo = c.al_dia(nombre)
        if listo:
            c.al_estudio(nombre)     # no repite la copia si ya está
        ultima = e["ultimas"][-1] if e["ultimas"] else ""
        peliculas.append({
            "nombre": nombre, "titulo": str(peli.get("titulo") or nombre), "corriendo": e["corriendo"], "listo": listo,
            "cuadros": e["cuadros"], "minutos": e["minutos"], "gb": e["gb"], "hechos": e["hechos"],
            "total": e["render_total"], "lamina": e["lamina_fecha"], "ocupa_gb": e["ocupa_gb"],
            "frases": [" ".join(q["lineas"]) for q in peli.get("textos", [])],
            "fallo": ultima if not e["corriendo"] and ("se detuvo" in ultima or "Error" in ultima) else ""})
    return {"faltan": c.faltantes(), "nube": c.motor_para(True) == "nvidia", "peliculas": peliculas}


@router.get("/api/estudio/cine")
async def cine(request: Request):
    """Las películas, cómo va cada una y qué falta en este equipo para hacerlas."""
    from ..panel import _origen_local
    _origen_local(request)
    return await anyio.to_thread.run_sync(_todas)


@router.get("/estudio/cine/{nombre}/lamina")
def lamina(nombre: str):
    try:
        ruta = _cine().carpeta(nombre) / "pruebas" / "lamina.png"
    except ValueError:
        raise HTTPException(404, "No hay esa película") from None
    if not ruta.is_file():
        raise HTTPException(404, "Todavía no hay una prueba")
    return FileResponse(ruta, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.post("/api/estudio/cine/planear")
async def planear(request: Request):
    """Una IA arma la película. {"idea", "motor": nvidia|ollama} o, para cambiarla, {"nombre", "cambio", "motor"}."""
    datos = await _datos(request)
    c = _cine()
    idea = " ".join(str(datos.get("idea") or datos.get("cambio") or "").split())[:2000]
    if len(idea) < 8:
        raise HTTPException(400, "Cuenta un poco más de lo que quieres")
    motor = "ollama" if datos.get("motor") == "ollama" else c.motor_para(True)
    modelo = CONFIG["nvidia"]["modelo_consulta"] if motor == "nvidia" else CONFIG["ollama"]["modelo_resumen"]
    cambiar = str(datos.get("nombre") or "")
    try:
        nombre = cambiar or _nombre(" ".join(idea.split()[:6]))
        with llamados.llamado("Cine 3D", f"película: {idea[:80]}", modelo=modelo, quien="panel") as nota:
            r = await anyio.to_thread.run_sync(
                lambda: c.planear(nombre, idea, motor, modelo, partida=c.leer(nombre) if cambiar else None))
            nota["estado"] = "ok" if r["ok"] else "fallo"
    except (ValueError, RuntimeError) as error:
        raise HTTPException(400, str(error)) from None
    if not r["ok"]:
        raise HTTPException(400, "La IA no logró armarla. Prueba otra vez o cuéntalo de otra forma. ("
                            + "; ".join(r["errores"][:2]) + ")")
    return {"ok": True, "nombre": nombre, "minutos": r["minutos"]}


@router.post("/api/estudio/cine/{accion}")
async def accion(accion: str, request: Request):
    """probar, hacer, detener o limpiar. {"nombre", "liberar_gpu"}."""
    datos = await _datos(request)
    c, nombre = _cine(), str(datos.get("nombre") or "")
    try:
        if accion in ("probar", "hacer"):
            from .. import video_local as v
            if await anyio.to_thread.run_sync(v.ollama_en_gpu):
                if datos.get("liberar_gpu") is not True:
                    raise HTTPException(409, "Una IA local está usando la tarjeta de video")
                await anyio.to_thread.run_sync(v.liberar_gpu)
            r = await anyio.to_thread.run_sync(lambda: c.lanzar(nombre, "todo" if accion == "hacer" else "probar"))
            return {"ok": True, "minutos": r["minutos"]}
        if accion == "detener":
            corre = c.en_curso()
            if not corre or corre["nombre"] != nombre:
                raise HTTPException(400, "Ese video no se está haciendo")
            return {"ok": True, "detenida": await anyio.to_thread.run_sync(c.detener)}
        if accion == "limpiar":
            return {"ok": True, "gb": await anyio.to_thread.run_sync(c.limpiar, nombre)}
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    raise HTTPException(404, "No conozco esa acción")
