"""Efectos de sonido (Earshot, local) y música libre (Openverse) en el Estudio (tablero #146 y #147).

Igual que la música y la voz: Earshot se instala aparte en la carpeta que elija la persona (con su confirmación) y
lo que sale queda en datos/estudio, con su ficha al lado, para verlo y escucharlo en «Tus medios». La música libre se
busca y se baja con su crédito; nada se descarga sin que la persona lo elija.

Solo define `router`; el panel lo incluye al final (rutas/__init__.py).
"""

import json
import os
import shutil
import threading
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from .. import llamados
from ..config import RAIZ

router = APIRouter()

_BLOQUEO = threading.Lock()
_INSTALACION = {"corriendo": False, "paso": "", "inicio": None, "resultado": None}


def _so():
    from .. import sonido_local
    return sonido_local


def _al():
    from .. import audio_libre
    return audio_libre


def _estudio() -> Path:
    ruta = RAIZ / "datos" / "estudio"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


async def _datos(request: Request) -> dict:
    from ..panel import _origen_local
    _origen_local(request)
    try:
        datos = await request.json()
    except ValueError:
        datos = {}
    return datos if isinstance(datos, dict) else {}


def _sugerencia() -> str:
    """La primera unidad que no sea la del sistema (D: a Z:) con más de 1 GB libre."""
    disco_sistema = Path(os.environ.get("SystemRoot") or "C:\\Windows").drive
    for letra in "DEFGHIJKLMNOPQRSTUVWXYZ":
        unidad = f"{letra}:\\"
        if not Path(unidad).exists() or os.path.normcase(f"{letra}:") == os.path.normcase(disco_sistema):
            continue
        try:
            if shutil.disk_usage(unidad).free / 1024**3 > 1:
                return f"{letra}:\\Neutron-paquetes\\sonido"
        except OSError:
            continue
    return f"{disco_sistema}\\Neutron-paquetes\\sonido"


@router.get("/api/estudio/sonidos")
def sonidos(request: Request):
    """Si los efectos están instalados, la instalación en curso y una carpeta sugerida."""
    from ..panel import _origen_local
    _origen_local(request)
    with _BLOQUEO:
        instalacion = dict(_INSTALACION)
        if instalacion.get("inicio") is not None:
            instalacion["inicio"] = instalacion["inicio"].isoformat()
    return {"estado": _so().estado(), "instalacion": instalacion, "sugerencia": _sugerencia()}


@router.post("/api/estudio/sonidos/instalar")
async def instalar(request: Request):
    """Arranca la instalación de Earshot en un hilo aparte (con la confirmación de la persona)."""
    datos = await _datos(request)
    destino = str(datos.get("destino") or "")
    if datos.get("confirmo") is not True:
        raise HTTPException(400, "Confirma la instalación")
    so = _so()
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
            resultado = so.instalar(destino, avisar=avance)
        except Exception as error:  # noqa: BLE001 — un fallo inesperado no deja el estado colgado
            resultado = {"ok": False, "error": str(error)}
        finally:
            with _BLOQUEO:
                _INSTALACION.update(corriendo=False, resultado=resultado)

    threading.Thread(target=correr, daemon=True).start()
    return {"ok": True, "empezo": True}


def _nombre_libre(carpeta: Path, base: str) -> str:
    n = 1
    while (carpeta / f"{base}-{n}.wav").exists() or (carpeta / f"{base}-{n}_1.wav").exists():
        n += 1
    return f"{base}-{n}.wav"


@router.post("/api/estudio/sonidos/efecto")
async def efecto(request: Request):
    """Hace un efecto con Earshot y lo deja en el Estudio. {"nombres", "texto"}."""
    import anyio
    datos = await _datos(request)
    descripcion = " ".join(str(datos.get("descripcion") or "").split())[:300]
    if not descripcion:
        raise HTTPException(400, "Describe el sonido")
    variantes = datos.get("variantes") if isinstance(datos.get("variantes"), int) else 1
    so = _so()
    if not so.estado()["instalado"]:
        raise HTTPException(400, "Los efectos de sonido no están instalados")
    import re
    import unicodedata
    base = unicodedata.normalize("NFKD", descripcion).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Za-z0-9]+", "-", base).strip("-").lower()[:40] or "sonido"
    carpeta = _estudio() / "sonidos"
    carpeta.mkdir(parents=True, exist_ok=True)
    salida = carpeta / _nombre_libre(carpeta, base)
    with llamados.llamado("Efectos de sonido", f"efecto: {descripcion[:80]}", modelo=so._modelo(),
                          quien="panel") as nota:
        try:
            r = await anyio.to_thread.run_sync(lambda: so.efecto(descripcion, salida, 0, max(1, min(variantes, 4))))
        except (ValueError, RuntimeError) as error:
            nota["estado"] = "fallo"
            raise HTTPException(400, str(error)) from None
        nota["estado"] = "ok" if r.get("ok") else "fallo"
        nota["resultado"] = (r.get("sonido") or r.get("error") or "")[:120]
    if not r.get("ok"):
        raise HTTPException(400, r.get("error") or "No salió el sonido")
    nombres = []
    for archivo in r["archivos"]:
        ruta = Path(archivo)
        (ruta.parent / (ruta.name + ".json")).write_text(json.dumps({
            "titulo": descripcion[:120], "descripcion": f"Efecto {r['sonido']} · hecho en este equipo",
            "creado": datetime.now().astimezone().isoformat(timespec="seconds"), "herramienta": "Earshot",
            "licencia": "propio (generado por Earshot)", "pedido_en": r["pedido_en"]},
            ensure_ascii=False, indent=2), encoding="utf-8")
        nombres.append(ruta.relative_to(_estudio()).as_posix())
    return {"ok": True, "nombres": nombres, "texto": so.texto(r), "aproximado": r.get("aproximado", False),
            "pedido_en": r["pedido_en"], "alternativas": r.get("alternativas", [])}


@router.post("/api/estudio/libre/buscar")
async def buscar(request: Request):
    """Busca música o sonidos con licencia abierta en Openverse."""
    import anyio
    datos = await _datos(request)
    consulta = " ".join(str(datos.get("consulta") or "").split())[:200]
    tipo = str(datos.get("tipo") or "")
    largo = str(datos.get("largo") or "")
    if not consulta:
        raise HTTPException(400, "Escribe qué buscar")
    al = _al()
    with llamados.llamado("Buscador de audio libre", f"buscar: {consulta[:80]}", quien="panel") as nota:
        try:
            r = await anyio.to_thread.run_sync(lambda: al.buscar(consulta, tipo, largo, maximo=8))
        except (ValueError, al.ErrorOpenverse) as error:
            nota["estado"] = "fallo"
            raise HTTPException(400, str(error)) from None
        nota["resultado"] = f"{len(r['resultados'])} resultados"
    return {"consulta_en": r["consulta_en"], "traducida": r["traducida"], "total": r["total"],
            "resultados": [{k: f[k] for k in ("id", "titulo", "autor", "licencia_texto", "duracion_s", "proveedor",
                                              "pagina", "archivo_url")} for f in r["resultados"]]}


@router.post("/api/estudio/libre/descargar")
async def descargar(request: Request):
    """Baja el audio elegido al Estudio, con su ficha y su crédito en CREDITOS.md."""
    import anyio
    datos = await _datos(request)
    al = _al()
    carpeta = _estudio() / "audio_libre"
    try:
        d = await anyio.to_thread.run_sync(lambda: al.descargar(str(datos.get("id") or ""), carpeta))
    except (ValueError, al.ErrorOpenverse) as error:
        raise HTTPException(400, str(error)) from None
    return {"ok": True, "nombre": Path(d["archivo"]).relative_to(_estudio()).as_posix(), "credito": d["credito"],
            "aviso": d["aviso"]}


def _il():
    from .. import imagen_libre
    return imagen_libre


@router.post("/api/estudio/imagenes/buscar")
async def buscar_imagenes(request: Request):
    """Busca fotos, ilustraciones y SVG con licencia abierta en Openverse."""
    import anyio
    datos = await _datos(request)
    consulta = " ".join(str(datos.get("consulta") or "").split())[:200]
    tipo = str(datos.get("tipo") or "")
    forma = str(datos.get("forma") or "")
    if not consulta:
        raise HTTPException(400, "Escribe qué buscar")
    il = _il()
    with llamados.llamado("Buscador de imágenes libres", f"buscar: {consulta[:80]}", quien="panel") as nota:
        try:
            r = await anyio.to_thread.run_sync(lambda: il.buscar(consulta, tipo, forma, maximo=12))
        except (ValueError, il.ErrorOpenverse) as error:
            nota["estado"] = "fallo"
            raise HTTPException(400, str(error)) from None
        nota["resultado"] = f"{len(r['resultados'])} resultados"
    return {"consulta_en": r["consulta_en"], "traducida": r["traducida"], "total": r["total"],
            "resultados": [{k: f[k] for k in ("id", "titulo", "autor", "licencia_texto", "formato", "ancho", "alto",
                                              "proveedor", "pagina", "miniatura")} for f in r["resultados"]]}


@router.post("/api/estudio/imagenes/descargar")
async def descargar_imagen(request: Request):
    """Baja la imagen elegida al Estudio, con su ficha y su crédito en CREDITOS.md."""
    import anyio
    datos = await _datos(request)
    il = _il()
    carpeta = _estudio() / "imagen_libre"
    try:
        d = await anyio.to_thread.run_sync(lambda: il.descargar(str(datos.get("id") or ""), carpeta))
    except (ValueError, il.ErrorOpenverse) as error:
        raise HTTPException(400, str(error)) from None
    return {"ok": True, "nombre": Path(d["archivo"]).relative_to(_estudio()).as_posix(), "credito": d["credito"],
            "aviso": d["aviso"]}
