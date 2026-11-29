"""Broker de llaves: OpenCode habla con las APIs de pago a través de Neutron, sin tener las llaves.

OpenCode apunta a http://127.0.0.1:<puerto>/<proveedor>/v1 con una llave falsa
(«neutron-broker», en opencode/opencode.json). El broker pone la llave real, que lee
del .env en cada petición, y reenvía en streaming. Así `opencode serve` arranca SIN
llaves en su entorno: un comando escrito por la IA no tiene qué robar (idea de
ChatGPT, 2026-10-24). De paso aplica el tope de gasto en cada petición a un modelo
de pago, no solo al lanzar la tarea.

Corre como proceso propio (lo levanta el supervisor de OpenCode):
  .venv\\Scripts\\python.exe -m puente.broker
"""

import asyncio
import hashlib
import json
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.background import BackgroundTask

from . import gasto
from .config import CONFIG, DATOS, RAIZ, comando_neutron, dentro_de_tarea
from . import apis_extra, local, procesos

PROVEEDORES = {  # nombre en la URL → (API real, variable del .env, prefijo del camino que se quita)
    "deepseek": ("https://api.deepseek.com", "DEEPSEEK_API_KEY", ""),
    "openai": ("https://api.openai.com", "OPENAI_API_KEY", ""),
    "nvidia": ("https://integrate.api.nvidia.com", "NVIDIA_API_KEY", ""),
    # Gemini habla el dialecto de OpenAI en /v1beta/openai. OpenCode pide /gemini/v1/chat/completions
    # y aquí se le quita el v1/ para no acabar en .../v1beta/openai/v1/chat/completions.
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", "v1/"),
    "mistral": ("https://api.mistral.ai", "MISTRAL_API_KEY", ""),
    # OpenCode Go (el plan del dueño): «go», como el prefijo de sus modelos (go/…), así el planificador
    # y OpenCode llegan por el mismo camino (/go/v1/...) que con los demás proveedores.
    "go": ("https://opencode.ai/inference/go/openai", "OPENCODE_GO_API_KEY", ""),
    # Colibri (2026-11-07, prueba): motor local para modelos MoE grandes. Es de esta máquina: sin llave.
    "colibri": ("http://127.0.0.1:8000", "", ""),  # el puerto que usa `coli serve` por omisión
}
SIN_LLAVE = {p for p, (_, variable, _) in PROVEEDORES.items() if not variable}  # locales: no piden llave
LLAVE_FALSA = "neutron-broker"


def proveedores() -> dict:
    """Los de siempre y las APIs que la persona agregó en el panel (puente/apis_extra.py; no pisan a los de
    siempre). Se lee en cada petición: una API agregada sirve sin relanzar el broker."""
    return {**apis_extra.proveedores(), **PROVEEDORES}
FUERA = {"host", "authorization", "content-length", "accept-encoding", "connection"}
FUERA_RESPUESTA = {"content-encoding", "content-length", "transfer-encoding", "connection"}

_ULTIMA: dict = {}   # (proveedor, modelo) → hora de la última petición, para respetar su límite por minuto
_TURNO: dict = {}


async def _esperar_turno(proveedor: str, modelo: str) -> float:
    """Si la API agregada tiene límite por minuto (apis_extra «rpm»), espera lo justo desde la última petición a ese
    modelo. Mejor una tarea un poco más lenta que un 429 que la pausa 15 minutos. Devuelve los segundos esperados."""
    rpm = apis_extra.ritmos().get(proveedor)
    if not rpm or not modelo:
        return 0.0
    clave = (proveedor, modelo)
    candado = _TURNO.setdefault(clave, asyncio.Lock())
    async with candado:
        espera = max(0.0, _ULTIMA.get(clave, 0.0) + 60 / rpm + 0.5 - time.monotonic())
        if espera:
            await asyncio.sleep(espera)
        _ULTIMA[clave] = time.monotonic()
    return espera


app = FastAPI(title="NEUTRON · broker de llaves", docs_url=None, redoc_url=None, openapi_url=None)
_OPENCODE_GO_SESION = ""


def puerto() -> int:
    return int((CONFIG.get("broker") or {}).get("puerto", 8762))


def llave(variable: str) -> str:
    """Del .env en cada petición: si el dueño pega una llave nueva en el panel, sirve al instante."""
    try:
        for linea in (RAIZ / ".env").read_text(encoding="utf-8").splitlines():
            clave, _, valor = linea.partition("=")
            if clave.strip() == variable and not linea.lstrip().startswith("#"):
                return valor.strip().strip('"')
    except OSError:
        pass
    return ""


def _error(codigo: int, mensaje: str) -> JSONResponse:
    # Con la forma de error de OpenAI, para que OpenCode lo muestre tal cual.
    return JSONResponse({"error": {"message": f"Neutron: {mensaje}", "type": "neutron_broker"}}, status_code=codigo)


def sesion_opencode_go(recibida: str = "") -> str:
    """Sesión estable para OpenCode Go: si no llega cabecera, se guarda una por instalación."""
    if (recibida or "").strip():
        return recibida.strip()
    global _OPENCODE_GO_SESION
    if _OPENCODE_GO_SESION:
        return _OPENCODE_GO_SESION
    archivo = DATOS / "opencode-go-sesion.txt"
    try:
        existente = archivo.read_text(encoding="utf-8").strip()
        if existente:
            _OPENCODE_GO_SESION = existente
            return _OPENCODE_GO_SESION
    except OSError:
        pass
    _OPENCODE_GO_SESION = str(uuid.uuid4())
    try:
        DATOS.mkdir(parents=True, exist_ok=True)
        archivo.write_text(_OPENCODE_GO_SESION + "\n", encoding="utf-8")
    except OSError:
        pass
    return _OPENCODE_GO_SESION


def huella() -> str:
    """Del código que corre el broker: si cambia (una versión nueva de Neutron), hay que relanzarlo.
    Empaquetado no hay .py que leer: la huella es la de la construcción (los dos .exe comparten
    _neutron\\, así que la calculan igual)."""
    h = hashlib.sha256()
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
        h.update(str((base / "base_library.zip").stat().st_mtime_ns if (base / "base_library.zip").exists()
                     else Path(sys.executable).stat().st_mtime_ns).encode())
        return h.hexdigest()[:16]
    for f in ("broker.py", "config.py", "gasto.py", "apis_extra.py"):
        h.update((Path(__file__).parent / f).read_bytes())
    return h.hexdigest()[:16]


HUELLA = huella()  # la del código con el que arrancó este proceso


@app.get("/salud")
def salud():
    return {"ok": True, "huella": HUELLA,
            "proveedores": {p: (not v) or bool(llave(v)) for p, (_, v, _) in proveedores().items()}}


@app.api_route("/{proveedor}/{ruta:path}", methods=["GET", "POST"])
async def reenviar(proveedor: str, ruta: str, request: Request):
    todos = proveedores()
    if proveedor not in todos:
        return _error(404, f"proveedor desconocido: {proveedor}")
    if request.headers.get("authorization", "") not in (f"Bearer {LLAVE_FALSA}", ""):
        return _error(401, "este broker solo atiende a OpenCode configurado por Neutron")
    base, variable, quitar = todos[proveedor]
    if quitar and ruta.startswith(quitar):
        ruta = ruta[len(quitar):]
    real = llave(variable) if variable else ""
    if not real and proveedor not in SIN_LLAVE:
        return _error(401, f"no hay llave de {proveedor}: ponla en el panel (Doctor → Tus llaves)")
    cuerpo = await request.body()
    if request.method == "POST" and cuerpo:
        try:
            modelo = json.loads(cuerpo).get("model", "")
        except ValueError:
            modelo = ""
        if modelo:
            try:
                gasto.exigir(f"{proveedor}/{modelo}")
            except gasto.TopeDeGasto as e:
                return _error(429, str(e))
            await _esperar_turno(proveedor, modelo)
    cabeceras = {k: v for k, v in request.headers.items() if k.lower() not in FUERA}
    if real:
        cabeceras["authorization"] = f"Bearer {real}"
    if proveedor == "go":
        cabeceras["user-agent"] = "Neutron"
        cabeceras["x-opencode-session"] = sesion_opencode_go(request.headers.get("x-opencode-session", ""))
    cliente = httpx.AsyncClient(timeout=httpx.Timeout(600, connect=20))
    peticion = cliente.build_request(request.method, f"{base}/{ruta}", params=request.query_params,
                                     headers=cabeceras, content=cuerpo)
    for intento in range(3):  # un corte de conexión no debe tumbar la tarea entera
        try:
            respuesta = await cliente.send(peticion, stream=True)
            break
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            print(f"{time.strftime('%H:%M:%S')} {proveedor}: intento {intento + 1} falló: {e}", flush=True)
            if intento == 2:
                await cliente.aclose()
                return _error(502, f"no se pudo conectar con {proveedor} tras 3 intentos: {str(e)[:200]}")
            await asyncio.sleep(2 * (intento + 1))
        except httpx.HTTPError as e:
            await cliente.aclose()
            return _error(502, f"falló la conexión con {proveedor}: {type(e).__name__} {str(e)[:200]}")

    async def cerrar():
        await respuesta.aclose()
        await cliente.aclose()
    return StreamingResponse(respuesta.aiter_bytes(), status_code=respuesta.status_code,
                             headers={k: v for k, v in respuesta.headers.items() if k.lower() not in FUERA_RESPUESTA},
                             background=BackgroundTask(cerrar))


def _salud() -> dict | None:
    try:
        r = local.get(f"http://127.0.0.1:{puerto()}/salud", timeout=2)
        return r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None


def _es_broker(proceso) -> bool:
    """¿Ese proceso es nuestro broker? Desde el código «-m puente.broker»; empaquetado «--broker»."""
    linea = " ".join(proceso.cmdline())
    return "puente.broker" in linea or ("neutron-mcp" in linea and "--broker" in linea)


def disponible() -> bool:
    return _salud() is not None


def _cerrar_el_nuestro() -> bool:
    """Cierra el broker que escucha en su puerto, solo si es nuestro. True si cerró algo."""
    import psutil
    from .opencode import ocupante  # sabe que en este Windows un puerto en escucha sale como NONE, no LISTEN
    p = ocupante(puerto())
    try:
        if not (p and _es_broker(p)):
            return False  # nadie, o el puerto es de otro programa: no se toca
        # El python.exe de un venv de uv es un lanzador que abre el Python real: se cierran los dos.
        padre = p.parent()
        for proc in [p] + ([padre] if padre and _es_broker(padre) else []):
            proc.kill()
        psutil.wait_procs([p], timeout=5)
        return True
    except psutil.Error:
        return False


def apagar() -> bool:
    """Al cerrar Neutron: el broker no guarda nada en memoria (el gasto va a SQLite en cada petición)."""
    return False if dentro_de_tarea() else _cerrar_el_nuestro()


def asegurar() -> bool:
    """Lo levanta (desprendido, como OpenCode) si no responde, y lo relanza si corre un código
    viejo: como sobrevive a cerrar Neutron, si no, una versión nueva nunca entraría."""
    s = _salud()
    if s and s.get("huella") == huella():
        return True
    if dentro_de_tarea():
        return bool(s)  # el de verdad lo maneja Neutron, no una tarea
    if s:  # vivo pero viejo: cerrarlo (solo si es nuestro broker)
        _cerrar_el_nuestro()
        print(f"{time.strftime('%H:%M:%S')} broker viejo cerrado: arranca la versión nueva", flush=True)
    comando = comando_neutron("broker")  # el Python del .venv, o neutron-mcp.exe --broker empaquetado
    with open(DATOS / "broker.log", "a", encoding="utf-8") as log:
        # Consola oculta, no «sin consola»: sus hijos heredan una consola invisible (2026-10-28).
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        args = dict(cwd=RAIZ, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        try:
            procesos.lanzar(comando, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **args)
        except OSError:
            procesos.lanzar(comando, creationflags=flags, **args)
    for _ in range(30):
        time.sleep(0.5)
        if disponible():
            return True
    return False


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=puerto(), log_level="warning")
