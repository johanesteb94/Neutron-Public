"""Vista previa segura de mockups HTML hechos por una IA (Laboratorio).

El HTML de una IA no es de confianza. Se muestra así (lo que recomendaron
DeepSeek, ChatGPT y otra IA web el 2026-10-23):
- En un iframe con sandbox="allow-scripts" y SIN allow-same-origin: el mockup
  queda en un origen opaco y no puede tocar el panel, sus datos ni sus botones.
- Servido por un servidor propio en otro puerto de 127.0.0.1 (otro origen
  más, por si acaso). Arranca solo la primera vez que se pide una vista. No se
  usa el nombre «localhost»: el navegador integrado de Claude lo bloquea y en
  Windows puede resolverse a IPv6 y fallar (medido el 2026-10-23).
- Con una CSP estricta: sin red (connect-src 'none'), sin formularios, solo
  archivos de la misma carpeta; los CDN (https:) solo si se piden.
- Detrás de un token que cambia en cada arranque: una web cualquiera no puede
  adivinar la dirección para leer los archivos del proyecto.
- Solo archivos web de la carpeta de la tarea; nada oculto (.env, .git).
"""

import json
import secrets
import socket
import threading
import time
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse

from . import registro

TOKEN = secrets.token_urlsafe(18)
app = FastAPI(title="NEUTRON · vista previa", docs_url=None, redoc_url=None, openapi_url=None)
PUERTO: int | None = None
_candado = threading.Lock()
EXTENSIONES = {".html", ".htm", ".css", ".js", ".mjs", ".json", ".svg", ".png", ".jpg", ".jpeg", ".gif",
               ".webp", ".avif", ".ico", ".woff", ".woff2", ".ttf", ".otf", ".mp3", ".mp4", ".webm", ".txt"}
OMITIR = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "dist", "build"}
MAX_LISTA = 60
# Windows a veces registra .js como text/plain y el navegador se niega a correr un módulo así.
TIPOS = {".html": "text/html; charset=utf-8", ".htm": "text/html; charset=utf-8", ".js": "text/javascript",
         ".mjs": "text/javascript", ".css": "text/css", ".json": "application/json", ".svg": "image/svg+xml"}


def html_de(tarea: dict) -> list[str]:
    """Los HTML de la carpeta de la tarea: primero los que tocó el ejecutor."""
    base = Path(tarea.get("directorio") or "")
    if not base.is_dir():
        return []
    tocados = json.loads(tarea["archivos"]) if isinstance(tarea.get("archivos"), str) else (tarea.get("archivos") or [])
    primero = [a.replace("\\", "/") for a in tocados if Path(a).suffix.lower() in (".html", ".htm") and (base / a).is_file()]
    resto = []
    for f in sorted(base.rglob("*.htm*")):
        rel = f.relative_to(base)
        if f.suffix.lower() in (".html", ".htm") and not any(p in OMITIR or p.startswith(".") for p in rel.parts):
            resto.append(rel.as_posix())
            if len(resto) >= MAX_LISTA:
                break
    return primero + [r for r in resto if r not in primero]


def resolver(tarea: dict, ruta: str) -> Path | None:
    """El archivo pedido, solo si está dentro de la carpeta de la tarea, no es oculto y es web."""
    base = Path(tarea.get("directorio") or "")
    if not base.is_dir() or not ruta:
        return None
    partes = Path(ruta).parts
    if any(p in ("..", "") or p.startswith(".") or p in OMITIR for p in partes):
        return None
    destino = (base / ruta).resolve()
    if not destino.is_relative_to(base.resolve()) or not destino.is_file() or destino.suffix.lower() not in EXTENSIONES:
        return None
    return destino


def cabeceras(origen: str, cdn: bool) -> dict:
    """origen: el de la vista previa (http://localhost:8757). Los sandbox con origen opaco
    no casan con 'self', por eso se nombra explícito."""
    externo = " https:" if cdn else ""
    csp = (f"default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' {origen}{externo}; "
           f"style-src 'unsafe-inline' {origen}{externo}; img-src data: blob: {origen}{externo}; "
           f"font-src data: {origen}{externo}; media-src data: blob: {origen}; connect-src 'none'; "
           "form-action 'none'; base-uri 'none'; frame-ancestors http://127.0.0.1:* http://localhost:*")
    return {"Content-Security-Policy": csp, "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
            # Los módulos JS se piden con CORS y el iframe tiene origen opaco («null»); el token protege.
            "Access-Control-Allow-Origin": "*"}


@app.get("/vista/{token}/{tarea_id}/{ruta:path}")
def archivo(token: str, tarea_id: int, ruta: str, request: Request, cdn: int = 0):
    if not secrets.compare_digest(token, TOKEN):
        raise HTTPException(404)
    t = registro.tarea(registro.conectar(), tarea_id)
    destino = resolver(t, ruta) if t else None
    if not destino:
        raise HTTPException(404)
    return FileResponse(destino, media_type=TIPOS.get(destino.suffix.lower()),
                        headers=cabeceras(f"{request.url.scheme}://{request.url.netloc}", bool(cdn)))


def asegurar_servidor() -> int:
    """Levanta (una vez) el servidor de la vista previa en un puerto libre de 127.0.0.1."""
    global PUERTO
    with _candado:
        if PUERTO:
            return PUERTO
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            p = s.getsockname()[1]
        servidor = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=p, log_level="warning"))
        threading.Thread(target=servidor.run, daemon=True, name="vista-previa").start()
        for _ in range(100):
            if servidor.started:
                break
            time.sleep(0.05)
        PUERTO = p
        return p
