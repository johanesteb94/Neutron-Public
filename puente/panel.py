"""Panel web local (NEUTRON): lo que el dueño ve. Claude lee lo mismo en /api/estado.

  .venv\\Scripts\\python.exe -m puente.panel        (Orquestador.bat lo hace solo)
"""

import json
import os
import re
import subprocess
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

import anyio
import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response

from . import (__version__, aislamiento, catalogo, cola, doctor, gasto, laboratorio, llaves, memoria, opencode,
               produccion, registro, vista)
from .config import CONFIG, RAIZ
from .privacidad import ErrorPrivacidad
from . import clientes as _clientes
from . import llamados as _llamados
from . import latido

_llamados.fijar_origen("panel")  # lo que se pida desde el panel lo pidió quien lo usa (tablero #113)

PAGINA = Path(__file__).parent / "panel" / "index.html"
_servicios_cache: dict = {"hora": 0, "datos": []}
_nvidia_cache: dict = {"hora": 0, "ok": False}  # es internet: cada 10 min basta (antes, cada 15 s)

_trabajador: cola.Trabajador | None = None


def _arrancar() -> None:
    """Al arrancar el panel: recupera las tareas que quedaron corriendo cuando se cerró
    Neutron (quedan pausadas, con su aviso en la bitácora) y arranca el único trabajador
    del proceso. Los tests lo apagan con NEUTRON_SIN_TRABAJADOR=1."""
    global _trabajador
    con = registro.conectar()
    recuperados = cola.recuperar()
    if recuperados:
        tarea_de = {f["id"]: f["tarea_id"] for f in cola.listar(con=con)}
        for cid in recuperados:
            tid = tarea_de.get(cid)
            if tid:
                registro.evento(con, tid, "⏸ " + cola.MSG_CIERRE)
    if _trabajador is not None or os.environ.get("NEUTRON_SIN_TRABAJADOR") == "1":
        return
    _trabajador = cola.Trabajador(
        ejecutar=lambda fila: laboratorio.delegar_correr(fila["tarea_id"]),
        worker=f"panel-{os.getpid()}",
        maximo=CONFIG["opencode"].get("paralelo_obra", 3),
    )
    _trabajador.arrancar()
    from . import vigilantes
    vigilantes.arrancar()  # los que tienen cada_min; los demás, a pedido


def _detener() -> None:
    global _trabajador
    if _trabajador is not None:
        _trabajador.detener()
        _trabajador = None


@asynccontextmanager
async def _vida(app):
    _arrancar()
    yield
    _detener()


app = FastAPI(title="NEUTRON", version=__version__, lifespan=_vida)


def _origen_local(request: Request) -> None:
    """Las acciones exigen la cabecera X-Orq y un origen local. Una página web
    cualquiera no puede mandar esa cabecera sin permiso CORS, que no damos: así
    ninguna web abierta en el navegador puede aprobar ni abortar nada (el fallo
    que tuvo OpenClaw en 2026)."""
    origen = request.headers.get("origin") or request.headers.get("referer") or ""
    if request.headers.get("x-orq") != "1" or (origen and not re.match(r"https?://(127\.0\.0\.1|localhost)(:\d+)?(/|$)", origen)):
        raise HTTPException(403, "Solo desde el panel local")


def _encolar(tid: int) -> int:
    """Encola una tarea con el proyecto que tiene en registro, en vez de lanzar un hilo suelto."""
    con = registro.conectar()
    t = registro.tarea(con, tid) or {}
    return cola.encolar(tid, t.get("proyecto") or "", con=con)


def _servicios() -> list[dict]:
    if time.time() - _servicios_cache["hora"] < 15:
        return _servicios_cache["datos"]
    def probar(url, **kw):
        try:
            return httpx.get(url, timeout=2.5, **kw).status_code < 500
        except httpx.HTTPError:
            return False
    ollama_ok = probar(f"{CONFIG['ollama']['url']}/api/version")
    datos = [
        {"nombre": "Ollama", "detalle": f"{CONFIG['ollama']['url']} · {CONFIG['ollama']['modelo_resumen']}", "ok": ollama_ok},
        _servicio_opencode(),
        {"nombre": "NVIDIA API", "detalle": "integrate.api.nvidia.com", "ok": _nvidia_ok(probar)},
        {"nombre": "DeepSeek API", "detalle": "ejecutor de código por defecto", "ok": bool(os.environ.get("DEEPSEEK_API_KEY"))},
        {"nombre": "OpenAI API", "detalle": "escalado de pago (GPT Codex)", "ok": bool(os.environ.get("OPENAI_API_KEY"))},
        {"nombre": "orq-puente MCP", "detalle": "lo arranca Claude Code en cada sesión", "ok": True},
    ]
    _servicios_cache.update(hora=time.time(), datos=datos)
    return datos


def _nvidia_ok(probar) -> bool:
    if not os.environ.get("NVIDIA_API_KEY"):
        return False
    if time.time() - _nvidia_cache["hora"] >= 600:
        _nvidia_cache.update(hora=time.time(), ok=probar(f"{CONFIG['nvidia']['url']}/models",
                                                         headers={"Authorization": f"Bearer {os.environ['NVIDIA_API_KEY']}"}))
    return _nvidia_cache["ok"]


def _servicio_opencode() -> dict:
    ok = opencode.disponible()
    detalle = f"{opencode.url()} · {CONFIG['opencode']['modelo']}" if ok else opencode.diagnostico()["motivo"]
    return {"nombre": "OpenCode serve", "detalle": detalle, "ok": ok, "accion": "reiniciar"}


def _fase() -> dict:
    texto = (RAIZ / "PROGRESO.md").read_text(encoding="utf-8") if (RAIZ / "PROGRESO.md").exists() else ""
    m = re.search(r"## Fase actual:\s*(\d+)\s*[—-]\s*([^\n(]+)", texto)
    return {"numero": int(m.group(1)) if m else 0, "nombre": m.group(2).strip() if m else "¿?"}


@app.get("/")
def pagina():
    return FileResponse(PAGINA, headers={"Cache-Control": "no-store"})


# 2026-11-18, medido: /api/estado pesaba 845 KB (60 tareas con su encargo y su diff completos) y el panel lo pedía
# cada 2 s. La lista solo muestra el principio del encargo y de la respuesta; lo completo va en /api/tareas/{id}.
CORTE_HISTORIAL = {"especificacion": 600, "resumen": 900}
FUERA_DEL_HISTORIAL = ("diff",)


def _liviana(t: dict) -> dict:
    """Sin diff; y, salvo las que muestra «Ahora» (en curso o por revisar), con el encargo y la respuesta recortados."""
    t = {k: v for k, v in t.items() if k not in FUERA_DEL_HISTORIAL}
    t["pidio"] = _clientes.etiqueta(_llamados.quien_de_tarea(t))   # quién la pidió: Claude, ChatGPT, tú… (#161)
    if t.get("estado") in ("en_curso", "por_revisar"):
        return t
    for campo, largo in CORTE_HISTORIAL.items():
        if isinstance(t.get(campo), str) and len(t[campo]) > largo:
            t[campo] = t[campo][:largo] + "…"
    return t


@app.get("/api/estado")
def estado(request: Request):
    """Con ETag: si nada cambió desde la última vez, 304 sin cuerpo y el panel no vuelve a dibujar."""
    cuerpo = json.dumps(_estado(), ensure_ascii=False, default=str).encode("utf-8")
    import hashlib
    etiqueta = '"' + hashlib.blake2b(cuerpo, digest_size=12).hexdigest() + '"'
    if request.headers.get("if-none-match") == etiqueta:
        return Response(status_code=304, headers={"ETag": etiqueta})
    return Response(cuerpo, media_type="application/json", headers={"ETag": etiqueta, "Cache-Control": "no-cache"})


_clientes_cache = {"hora": 0.0, "datos": []}


def _clientes_conectados() -> list[dict]:
    """Las IAs que usan Neutron por MCP (Claude, Codex, ChatGPT, OpenCode…): las conectadas ahora, aunque no hayan
    llamado nada todavía, y las de los últimos 30 días (#161). Cada 10 s como mucho."""
    if time.time() - _clientes_cache["hora"] < 10:
        return _clientes_cache["datos"]
    try:
        datos = _llamados.quienes_usan(30)
    except Exception:  # noqa: BLE001 — sin bitácora, el panel sigue
        datos = []
    _clientes_cache.update(hora=time.time(), datos=datos)
    return datos


def _llamados_en_curso() -> list[dict]:
    """Lo que está usando una IA y no es una tarea de código (esas ya salen en «actividad»): la guía, las lecciones, el
    revisor, un vigilante, Ollama… (2026-11-18: la guía corrió 20 min con la GPU a 83 °C y el panel decía «en reposo»)."""
    try:
        lista = [{k: l.get(k) for k in ("id", "quien", "a_quien", "modelo", "para", "segundos", "inicio")}
                 for l in _llamados.recientes(40) if l.get("estado") == "en_curso" and l.get("a_quien") != "OpenCode"]
    except Exception:  # noqa: BLE001 — sin bitácora, el panel sigue
        return []
    # Señal de vida (puente/latido.py, 2026-12-04): cuánto hace que la IA cambió algo, no solo cuánto lleva.
    vivos = {v["para"]: v for v in latido.activos()}
    for l in lista:
        v = vivos.get(l.get("modelo") or "")
        if v:
            l["desde_ultimo"], l["ultimo_texto"] = v["desde_ultimo"], v["ultimo_texto"]
    return lista


def _estado() -> dict:
    con = registro.conectar()
    todas = [_liviana(t) for t in registro.tareas(con, 60)]
    en_curso = [t for t in todas if t["estado"] == "en_curso"]
    for t in en_curso + [t for t in todas if t["estado"] == "por_revisar"][:3]:
        t["eventos"] = registro.eventos(con, t["id"])[-40:]
    hoy = time.strftime("%Y-%m-%d")
    return {
        "version": __version__, "equipo": os.environ.get("COMPUTERNAME", ""),
        "fase": _fase(), "servicios": _servicios(),
        "en_curso": en_curso, "historial": todas, "actividad": laboratorio.actividad(),
        "llamados_en_curso": _llamados_en_curso(), "clientes": _clientes_conectados(),
        "hoy": {"tareas": sum(t["creada"].startswith(hoy) for t in todas),
                "correctas": sum(t["creada"].startswith(hoy) and t["estado"] == "correcta" for t in todas)},
        "aprobaciones": registro.aprobaciones(con, solo_pendientes=True),
        "costos": registro.costos(con), "consultas": registro.consultas(con),
        "proyectos": catalogo.listar(), "en_pruebas": _en_pruebas(),
        "modelos": {"codigo": CONFIG["opencode"]["modelo"], "resumen_local": CONFIG["ollama"]["modelo_resumen"],
                    "resumen_nube": CONFIG["nvidia"]["modelo_resumen"], "escalar_a": CONFIG["opencode"].get("escalar_a"),
                    "lista": CONFIG["opencode"].get("modelos", [CONFIG["opencode"]["modelo"]]),
                    "escalera": laboratorio.escalera(), "usan_datos": CONFIG["opencode"].get("usan_datos") or [],
                    "lentos": CONFIG["opencode"].get("lentos") or [],
                    "pide_opencode2": [] if opencode.hay_v2() else
                    [m for m in CONFIG["opencode"].get("modelos", []) if m.startswith("opencode/")],
                    "pago": [m for m in CONFIG["opencode"].get("modelos", []) if gasto.es_pago(m)]},
    }


@app.get("/api/tareas/{tarea_id}")
def tarea(tarea_id: int):
    con = registro.conectar()
    t = registro.tarea(con, tarea_id)
    if not t:
        raise HTTPException(404)
    t["eventos"] = registro.eventos(con, tarea_id)
    t["corridas"] = registro.corridas(con, tarea_id)
    t["archivos"] = json.loads(t["archivos"]) if t.get("archivos") else []
    t["comando_sugerido"] = (t["corridas"][0]["comando"] if t["corridas"] else laboratorio.verificacion_de(t["directorio"] or ""))
    t["dependencias"] = laboratorio.dependencias(tarea_id)
    t["ubicacion"] = laboratorio.ubicacion(tarea_id, con)
    return t


@app.post("/api/abrir")
async def abrir_carpeta(request: Request):
    """«📂 Abrir carpeta»: solo carpetas que Neutron conoce (la de una tarea, la zona de pruebas, el
    proyecto o producción), nunca una ruta que mande la página."""
    _origen_local(request)
    d = await request.json()
    ruta = None
    if d.get("tarea_id"):
        u = laboratorio.ubicacion(int(d["tarea_id"]))
        ruta = u and u.get("carpeta")
    elif d.get("proyecto"):
        e = produccion.estado(d["proyecto"])
        ruta = {"dev": e["ruta_dev"], "proyecto": e["carpeta"],
                "produccion": (e["funcionando"] or {}).get("destino") or e["perfil"].get("produccion_ruta")}.get(d.get("cual"))
    if not ruta or not Path(ruta).exists():
        raise HTTPException(400, "Esa carpeta no existe (todavía) en este equipo.")
    os.startfile(ruta)
    return {"ok": True, "carpeta": str(ruta)}


_en_pruebas_cache: dict = {"hora": 0, "datos": {}}


def _en_pruebas() -> dict:
    """Por proyecto, las tareas listas en la zona de pruebas que aún no están en el proyecto (para la
    banda de Proyectos). Son llamadas a git: se guardan 15 s, el panel pregunta cada 2."""
    if time.time() - _en_pruebas_cache["hora"] < 15:
        return _en_pruebas_cache["datos"]
    datos = {}
    for nombre, p in catalogo.listar().items():
        try:
            if p["existe"] and (Path(p["ruta"]) / ".git").exists():
                titulos = list(aislamiento.tareas_en_dev(p["ruta"]).values())  # títulos de los commits: valen en cualquier equipo
                if titulos:
                    datos[nombre] = titulos
        except (RuntimeError, OSError):
            continue
    _en_pruebas_cache.update(hora=time.time(), datos=datos)
    return datos


@app.post("/api/tareas/{tarea_id}/correr")
async def tarea_correr(tarea_id: int, request: Request):
    """El entorno de ejecución: corre el comando en la carpeta de la tarea; la salida sale en vivo."""
    _origen_local(request)
    d = await request.json()
    comando = d.get("comando", "")
    t = registro.tarea(registro.conectar(), tarea_id)
    if not t or not t["directorio"]:
        raise HTTPException(400, "Esa tarea no tiene una carpeta donde correr.")
    if not (comando.strip() or laboratorio.verificacion_de(t["directorio"])):
        raise HTTPException(400, "El proyecto no tiene comando de verificación: escribe el comando a correr.")
    laboratorio.correr_en_fondo(tarea_id, comando, red=bool(d.get("red")))
    return {"ok": True}


@app.get("/api/gasto")
def gasto_estado():
    return gasto.resumen()


@app.post("/api/gasto")
async def gasto_topes(request: Request):
    _origen_local(request)
    d = await request.json()
    try:
        return {"topes": gasto.guardar_topes(d.get("diario_usd", 0), d.get("mensual_usd", 0))}
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/tareas/{tarea_id}/reintentar")
async def tarea_reintentar(tarea_id: int, request: Request):
    _origen_local(request)
    d = await request.json()
    try:
        nuevo = await anyio.to_thread.run_sync(laboratorio.preparar_reintento, tarea_id, d.get("modelo", ""), d.get("nota", ""))
    except (ValueError, RuntimeError, ErrorPrivacidad) as e:
        raise HTTPException(400, str(e))
    _encolar(nuevo)
    return {"tarea_id": nuevo}


@app.get("/api/tareas/{tarea_id}/vistas")
def tarea_vistas(tarea_id: int):
    """Los HTML que se pueden previsualizar y el token de la vista previa."""
    t = registro.tarea(registro.conectar(), tarea_id)
    if not t:
        raise HTTPException(404)
    archivos = vista.html_de(t)
    # El servidor de la vista previa (otro puerto, otro origen) arranca solo la primera vez.
    return {"archivos": archivos, "token": vista.TOKEN, "puerto": vista.asegurar_servidor() if archivos else None}


@app.get("/api/conexiones")
def conexiones_estado():
    """Primeros pasos: qué IA (Claude Code, OpenCode, Codex) está instalada y cuál ya ve a Neutron. Solo lee."""
    from . import instalar
    return instalar.conexiones()


@app.get("/api/llaves")
def llaves_estado():
    """Qué llaves hay (nunca su valor: solo los últimos 4 caracteres)."""
    return llaves.estado()


@app.post("/api/llaves")
async def llaves_guardar(request: Request):
    _origen_local(request)
    d = await request.json()
    try:
        cambiadas = llaves.guardar(d.get("valores") or {}, d.get("quitar") or [])
    except ValueError as e:
        raise HTTPException(400, str(e))
    # OpenCode ya no tiene las llaves: el broker las lee del .env en cada petición. Nada que reiniciar.
    _servicios_cache["hora"] = 0
    return {"cambiadas": cambiadas}


@app.get("/api/apis")
def apis_listar():
    """Las APIs que la persona agregó y las conocidas para agregar con un clic (sin llaves: esas van en «Tus llaves»)."""
    from . import apis_extra
    return {"agregadas": apis_extra.listar(),
            "conocidas": [{"clave": k, "nombre": v["nombre"], "limite": v.get("limite", ""),
                           "mejora": v.get("mejora", ""), "conseguir": v.get("conseguir", ""),
                           "gratis": bool(v.get("gratis"))}
                          for k, v in apis_extra.CONOCIDAS.items()]}


@app.post("/api/apis")
async def apis_cambiar(request: Request):
    """{"conocida": clave, "llave"?} | {"agregar": {...}, "llave"?} | {"llave_de": id, "llave": …} | {"quitar": id}.
    La llave, si viene, se guarda en el mismo paso (llaves.guardar la valida; nunca se devuelve). OpenCode se relanza
    solo con la config nueva."""
    _origen_local(request)
    from . import apis_extra
    d = await request.json()
    llave = str(d.get("llave") or "").strip()
    try:
        if d.get("conocida"):
            api = apis_extra.agregar_conocida(str(d["conocida"]))
        elif isinstance(d.get("agregar"), dict):
            a = d["agregar"]
            id_ = str(a.get("id", "")).strip() or apis_extra.id_desde_nombre(str(a.get("nombre", "")))
            gratis = bool(a.get("gratis"))
            api = apis_extra.agregar(id_, str(a.get("nombre", "")), str(a.get("base", "")),
                                     str(a.get("modelos", "")), gratis, str(a.get("conseguir", "")),
                                     str(a.get("limite", "")), int(a.get("diario_tokens") or 0),
                                     bool(a.get("escalera", gratis)), int(a.get("rpm") or 0))
        elif d.get("llave_de"):
            api = next((x for x in apis_extra.listar() if x["id"] == str(d["llave_de"])), None)
            if not api:
                raise ValueError("Esa API no está agregada.")
            if not llave:
                raise ValueError("Pega la llave.")
        elif d.get("quitar"):
            if not apis_extra.quitar(str(d["quitar"])):
                raise ValueError("No está agregada.")
            api = None
        else:
            raise ValueError("Falta qué hacer.")
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    llave_guardada = False
    if api and llave:
        try:
            llave_guardada = bool(llaves.guardar({apis_extra.variable(api["id"]): llave}))
        except ValueError as e:  # la API ya quedó; la llave se puede pegar después en su propia fila
            raise HTTPException(400, f"«{api['nombre']}» quedó agregada, pero la llave no sirve: {e}")
    _servicios_cache["hora"] = 0
    return {"ok": True, "api": api, "llave_guardada": llave_guardada}


@app.get("/api/doctor")
def doctor_revisar(llaves: int = 0):
    resultados = doctor.revisar(probar_llaves=bool(llaves))
    return {"resultados": resultados, "informe": doctor.informe(resultados)}


@app.post("/api/doctor/{accion}")
def doctor_arreglar(accion: str, request: Request):
    _origen_local(request)
    try:
        return {"resultado": doctor.arreglar(accion)}
    except (ValueError, RuntimeError, subprocess.TimeoutExpired) as e:
        raise HTTPException(400, str(e))


@app.get("/api/opencode")
def opencode_diagnostico():
    return opencode.diagnostico()


@app.post("/api/opencode/reiniciar")
def opencode_reiniciar(request: Request):
    _origen_local(request)
    threading.Thread(target=opencode.reiniciar, daemon=True).start()
    _servicios_cache["hora"] = 0
    return {"ok": True}


@app.post("/api/tareas/{tarea_id}/integrar")
async def tarea_integrar(tarea_id: int, request: Request):
    """Fusiona la tarea en la rama de integración dev (el proyecto real no cambia)."""
    _origen_local(request)
    d = await request.json() if await request.body() else {}
    try:
        r = await anyio.to_thread.run_sync(lambda: laboratorio.integrar(tarea_id, bool(d.get("aprobar_dependencias"))))
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    v = r["verificacion"]
    return {"archivos": r["archivos"], "verificacion": v and {k: v[k] for k in ("estado", "comando")}}


@app.post("/api/pedir")
async def pedir(request: Request):
    """Un pedido del dueño a Neutron: información (solo lee) o desarrollo (en su worktree)."""
    _origen_local(request)
    d = await request.json()
    try:
        tid = await anyio.to_thread.run_sync(lambda: laboratorio.pedir(d.get("proyecto", ""), d.get("texto", ""),
                                                                        d.get("modo", "desarrollo"), d.get("modelo", ""),
                                                                        bool(d.get("llevar", True))))
    except (ValueError, RuntimeError, ErrorPrivacidad) as e:
        raise HTTPException(400, str(e))
    _encolar(tid)
    return {"tarea_id": tid}


@app.post("/api/tareas/{tarea_id}/pausar")
def tarea_pausar(tarea_id: int, request: Request):
    _origen_local(request)
    try:
        laboratorio.pausar(tarea_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.post("/api/tareas/{tarea_id}/retomar")
async def tarea_retomar(tarea_id: int, request: Request):
    _origen_local(request)
    nota = ((await request.json()) if await request.body() else {}).get("nota", "")
    try:
        nuevo = await anyio.to_thread.run_sync(laboratorio.preparar_retomar, tarea_id, nota)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    _encolar(nuevo)
    return {"tarea_id": nuevo}


@app.get("/api/cola")
def cola_lista():
    """La fila de tareas, con el título de cada una para que el panel la muestre."""
    con = registro.conectar()
    filas = cola.listar(con=con)
    for f in filas:
        t = registro.tarea(con, f["tarea_id"])
        f["titulo"] = t["titulo"] if t else None
    return filas


@app.post("/api/cola/{id}/pausar")
def cola_pausar(id: int, request: Request):
    _origen_local(request)
    cola.pausar(id)
    return {"ok": True}


@app.post("/api/cola/{id}/reanudar")
def cola_reanudar(id: int, request: Request):
    _origen_local(request)
    cola.reanudar(id)
    return {"ok": True}


@app.post("/api/cola/{id}/cancelar")
def cola_cancelar(id: int, request: Request):
    _origen_local(request)
    cola.cancelar(id)
    return {"ok": True}


@app.post("/api/proyectos/{nombre}/perfil")
async def proyecto_perfil(nombre: str, request: Request):
    _origen_local(request)
    try:
        return catalogo.actualizar(nombre, (await request.json()).get("campos") or {})
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))


@app.get("/api/produccion/{proyecto}")
def produccion_estado(proyecto: str):
    try:
        return produccion.estado(proyecto)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/veredicto/{proyecto}")
async def veredicto_proyecto(proyecto: str):
    """El veredicto de lo que está en la zona de pruebas, antes de «Traer a mi proyecto» (tablero #137). Solo se
    calcula cuando la persona pulsa el botón: nada de fondo."""
    from . import veredicto
    try:
        v = await anyio.to_thread.run_sync(veredicto.de_proyecto, proyecto)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"nivel": v["nivel"], "cabeza": v["cabeza"], "texto": veredicto.texto(v)}


@app.post("/api/produccion/{proyecto}/{accion}")
async def produccion_accion(proyecto: str, accion: str, request: Request):
    """llevar («Traer a mi proyecto», con commit), probar (la zona de pruebas, en fondo), migrar (en
    fondo), actual (rollback) y abrir (carpeta de una versión)."""
    _origen_local(request)
    d = await request.json() if await request.body() else {}
    try:
        if accion == "llevar":
            r = await anyio.to_thread.run_sync(produccion.llevar, proyecto)
            _en_pruebas_cache["hora"] = 0
            return r
        if accion == "probar":
            produccion.probar_en_fondo(proyecto)
            return {"estado": "corriendo"}
        if accion == "vista_previa":
            from . import publicar_carpeta
            return await anyio.to_thread.run_sync(publicar_carpeta.vista_previa, proyecto)
        if accion == "publicar":  # el dueño, con el botón: espera la salud (hasta ~30 s) y devuelve el manifiesto
            from . import publicar_carpeta
            return await anyio.to_thread.run_sync(lambda: publicar_carpeta.publicar(
                proyecto, permitir_borrar=bool(d.get("borrar")), permitir_pisar=bool(d.get("pisar"))))
        if accion == "deshacer":
            from . import publicar_carpeta
            return await anyio.to_thread.run_sync(publicar_carpeta.deshacer_ultima, proyecto)
        if accion == "volver":   # «↩ Volver a la versión anterior», el dueño con el botón (con qué falló)
            from . import deshacer
            ultima = await anyio.to_thread.run_sync(deshacer.ultima_traida, proyecto)
            if not ultima:
                raise ValueError("No hay nada traído con commit que deshacer.")
            if int(d.get("tarea") or 0) != ultima["tarea"]:   # lo que vio en pantalla ya no es lo último
                raise ValueError("Lo último que se trajo cambió: vuelve a abrir el proyecto.")
            r = await anyio.to_thread.run_sync(deshacer.aplicar, ultima["tarea"], str(d.get("que_fallo") or ""))
            _en_pruebas_cache["hora"] = 0
            return r
        if accion == "migrar":
            return {"estado": produccion.migrar_en_fondo(proyecto)}
        if accion == "actual":
            return produccion.marcar_actual(proyecto, d.get("version", ""))
        if accion == "abrir":
            os.startfile(produccion.carpeta_version(proyecto, d.get("version", "")))
            return {"ok": True}
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    raise HTTPException(404, f"Acción desconocida: {accion}")


@app.post("/api/tareas/{tarea_id}/descartar")
def tarea_descartar(tarea_id: int, request: Request):
    _origen_local(request)
    try:
        laboratorio.descartar(tarea_id)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.post("/api/tareas/{tarea_id}/juicio")
async def tarea_juicio(tarea_id: int, request: Request):
    """El dueño dice si le sirve. Es lo que mide qué ejecutor acierta."""
    _origen_local(request)
    resultado = (await request.json()).get("resultado", "")
    if resultado not in ("correcta", "fallida"):
        raise HTTPException(400, "resultado: correcta o fallida")
    con = registro.conectar()
    registro.actualizar_tarea(con, tarea_id, estado=resultado, aprobada=int(resultado == "correcta"))
    registro.evento(con, tarea_id, f"El dueño la marcó {resultado} desde el panel")
    t = registro.tarea(con, tarea_id)
    if resultado == "correcta" and t and t.get("llevar"):
        laboratorio.llevar_si_pidio_en_fondo(tarea_id)  # la casilla «cuando esté revisado, déjalo en mi proyecto»
        return {"ok": True, "llevando": True}
    return {"ok": True}


@app.post("/api/tareas/{tarea_id}/abortar")
def abortar(tarea_id: int, request: Request):
    _origen_local(request)
    con = registro.conectar()
    t = registro.tarea(con, tarea_id)
    if not t or t["estado"] != "en_curso":
        raise HTTPException(409, "La tarea no está en curso")
    if t["sesion"]:
        opencode.abortar(t["sesion"], t["directorio"])
    registro.actualizar_tarea(con, tarea_id, estado="abortada")
    registro.evento(con, tarea_id, "abortada por el dueño desde el panel")
    return {"ok": True}


@app.post("/api/aprobaciones/{aprobacion_id}")
async def aprobar(aprobacion_id: int, request: Request):
    _origen_local(request)
    decision = (await request.json()).get("decision", "")
    con = registro.conectar()
    if not registro.resolver_aprobacion(con, aprobacion_id, decision):
        raise HTTPException(409, "Ya resuelta o la opción no existe")
    a = registro.aprobacion(con, aprobacion_id)
    accion = a["accion"] or {}
    if accion.get("tipo") == "publicar" and decision == a["opciones"][0]:
        # «Por aprobar» con un clic: Claude u OpenCode lo pidieron; el dueño aprueba y Neutron publica.
        produccion.publicar_en_fondo(accion["proyecto"], origen=f"aprobación {aprobacion_id}")
        return {"ok": True, "ejecutando": "publicar"}
    if accion.get("tipo") == "deshacer" and decision == a["opciones"][0]:
        # El dueño aprobó el «botón de deshacer»: Neutron revierte en el proyecto el commit de la tarea.
        from puente import deshacer
        try:
            r = deshacer.aplicar(accion["tarea"], accion.get("que_fallo", ""))
        except (ValueError, RuntimeError) as e:
            raise HTTPException(409, str(e))
        return {"ok": True, "ejecutando": "deshacer", "commit": r.get("commit"),
                "archivos": r.get("archivos", [])}
    return {"ok": True}


@app.post("/api/proyectos")
async def proyecto_agregar(request: Request):
    _origen_local(request)
    d = await request.json()
    try:
        return catalogo.agregar(d.get("nombre", ""), d.get("ruta", ""), d.get("privacidad", ""), d.get("verificacion", ""))
    except (ValueError, RuntimeError, ErrorPrivacidad) as e:
        raise HTTPException(400, str(e))


@app.post("/api/proyectos/{nombre}/quitar")
def proyecto_quitar(nombre: str, request: Request):
    _origen_local(request)
    try:
        return catalogo.quitar(nombre)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))


@app.get("/api/memoria")
def memoria_lista():
    return memoria.listar()


@app.post("/api/memoria")
async def memoria_subir(request: Request):
    _origen_local(request)
    d = await request.json()
    try:
        return memoria.guardar(d.get("proyecto", ""), d.get("nombre", ""), d.get("texto", ""))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/memoria/sincronizar")
def memoria_sincronizar(request: Request):
    _origen_local(request)
    return {"hechos": memoria.sincronizar()}


@app.post("/api/memoria/archivar")
async def memoria_retirar(request: Request):
    _origen_local(request)
    try:
        memoria.archivar((await request.json()).get("id", ""))
    except FileNotFoundError as e:
        raise HTTPException(404, str(e))
    return {"ok": True}


@app.get("/api/memoria/archivo", response_class=PlainTextResponse)
def memoria_archivo(id: str):
    try:
        return memoria.leer(id)
    except FileNotFoundError:
        raise HTTPException(404)


@app.get("/api/memoria/contexto", response_class=PlainTextResponse)
def memoria_contexto(grupo: str):
    return memoria.contexto(grupo)


@app.get("/api/bandeja", response_class=PlainTextResponse)
def bandeja(archivo: str):
    ruta = (RAIZ / archivo).resolve()
    if ruta.parent != (RAIZ / "bandeja").resolve() or not ruta.is_file():
        raise HTTPException(404)
    return ruta.read_text(encoding="utf-8")


# Al final, con todo lo de arriba ya definido: las rutas de puente/rutas/ (modo simple, tablero…).
from . import rutas  # noqa: E402
rutas.incluir(app)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=CONFIG["panel"]["puerto"], log_level="warning")
