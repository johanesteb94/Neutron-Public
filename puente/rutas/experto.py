"""Rutas del panel «modo experto» (Neutron v2): la sala de pruebas con sus
Comprobaciones y «¿Qué te parece?», el Consejo («Pregunta a varias IAs») y el
botón «⏸ Parar todo».

Son tres cosas sencillas y potentes que el dueño pidió traer del boceto
borradores/boceto_Estudio_2.html al panel actual, adaptadas a su estilo. Este
módulo solo define `router`; el panel lo incluye al final (puente/rutas/__init__.py).
"""

from datetime import date
from pathlib import Path

import anyio
import yaml
from fastapi import APIRouter, HTTPException, Request

from .. import artefactos, ataque, catalogo, cola, config, consejo, gasto, guardian, laboratorio, registro, sala
from ..privacidad import ErrorPrivacidad

router = APIRouter()


# ---- Sala de pruebas ---------------------------------------------------------

def _carpeta_de_tarea(t: dict) -> Path | None:
    """La carpeta de la tarea si existe; si no, la del proyecto (catálogo)."""
    d = t.get("directorio")
    if d and Path(d).is_dir():
        return Path(d).resolve()
    ruta = laboratorio.perfil(t.get("proyecto") or "").get("ruta_abs")
    if ruta and Path(ruta).is_dir():
        return Path(ruta).resolve()
    return None


def _artefactos_html(t: dict, con) -> list[dict]:
    """Los artefactos HTML de la tarea, resueltos a su archivo absoluto."""
    lista = []
    for a in artefactos.para_paquete(t["id"], con):
        if a.get("tipo") != "html":
            continue
        try:
            lista.append({"tipo": "html", "archivo": str(artefactos.resolver(t, a["ruta"], a["base"]))})
        except ValueError:
            continue
    return lista


@router.post("/api/experto/tareas/{tid}/sala")
def tarea_sala(tid: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t:
        raise HTTPException(404)
    carpeta = _carpeta_de_tarea(t)
    if carpeta is None:
        return {"tipo": "sin_arranque", "estado": "sin_arranque",
                "motivo": "La tarea no tiene una carpeta donde levantar la sala."}
    try:
        return sala.levantar(carpeta, perfil=laboratorio.perfil(t.get("proyecto") or ""),
                             artefactos=_artefactos_html(t, con))
    except ValueError as e:
        return {"error": str(e)}


@router.post("/api/experto/proyectos/{nombre}/arranque")
async def proyecto_arranque(nombre: str, request: Request):
    """Enseñar a Neutron cómo arrancar un proyecto: «web» (una carpeta relativa con index.html) o
    «comando» (el comando, con la «salud» opcional). «web» se guarda como neutron.yaml mínimo solo si
    el proyecto está en mis-proyectos/; si no, como «probar» en el perfil. «comando» va al «probar»."""
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    tipo = (d.get("tipo") or "").strip()
    valor = (d.get("valor") or "").strip()
    salud = (d.get("salud") or "").strip()
    if tipo not in ("web", "comando"):
        raise HTTPException(400, "El tipo es «web» (una carpeta con index.html) o «comando».")
    if not valor:
        raise HTTPException(400, "Falta el valor: la carpeta relativa o el comando.")
    conf = laboratorio.perfil(nombre)
    if not conf:
        raise HTTPException(400, f"No hay un proyecto «{nombre}» registrado.")
    if tipo == "web":
        return _guardar_web(nombre, conf, valor)
    try:
        catalogo.actualizar(nombre, {"probar": valor, "salud": salud})
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "proyecto": nombre, "probar": valor, "salud": salud or None}


def _guardar_web(nombre: str, conf: dict, valor: str) -> dict:
    raiz = Path(conf["ruta_abs"])
    carpeta_web = (raiz / valor).resolve()
    if not carpeta_web.is_dir() or not (carpeta_web / "index.html").is_file():
        raise HTTPException(400, f"{valor} no es una carpeta con index.html dentro de {raiz}.")
    if carpeta_web.is_relative_to((config.RAIZ / "mis-proyectos").resolve()):
        cfg = {"arranque": {"tipo": "estatico", "carpeta": valor, "inicio": "index.html"}}
        (raiz / "neutron.yaml").write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False),
                                           encoding="utf-8")
        return {"ok": True, "proyecto": nombre, "guardado": "neutron.yaml"}
    try:
        catalogo.actualizar(nombre, {"probar": valor})
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "proyecto": nombre, "guardado": "probar", "probar": valor}


@router.post("/api/experto/salas/{sid}/detener")
def sala_detener(sid: str, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    return {"detenida": sala.detener(sid)}


# ---- Prueba de seguridad -----------------------------------------------------

@router.post("/api/experto/tareas/{tid}/seguridad")
async def tarea_seguridad(tid: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t:
        raise HTTPException(404)
    carpeta = _carpeta_de_tarea(t)
    if carpeta is None:
        raise HTTPException(400, "La tarea no tiene una carpeta donde probar la app.")
    completo = bool((await request.json() if await request.body() else {}).get("completo"))
    perfil = laboratorio.perfil(t.get("proyecto") or "")

    def guardar(r):
        artefactos.guardar_de_neutron(tid, "prueba_seguridad.md", ataque.informe(r, carpeta.name))
        registro.evento(registro.conectar(), tid, "🛡 " + ataque.cabeza(r))

    try:
        return ataque.lanzar(f"tarea-{tid}", carpeta, al_terminar=guardar, perfil=perfil, completo=completo)
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.get("/api/experto/tareas/{tid}/seguridad")
def tarea_seguridad_estado(tid: int):
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t:
        raise HTTPException(404)
    carpeta = _carpeta_de_tarea(t)
    e = ataque.estado(f"tarea-{tid}", carpeta)
    if e.get("informe"):
        e["limites"] = ataque.limites(e["informe"])
    return e


@router.post("/api/experto/tareas/{tid}/seguridad/parar")
def tarea_seguridad_parar(tid: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    return {"parada": ataque.parar(f"tarea-{tid}")}


# ---- Prueba de flujo ---------------------------------------------------------

@router.post("/api/experto/tareas/{tid}/flujo")
async def tarea_flujo(tid: int, request: Request):
    from .. import flujo
    from ..flujo import correr
    from ..panel import _origen_local
    _origen_local(request)
    if not registro.tarea(registro.conectar(), tid):
        raise HTTPException(404)
    d = await request.json() if await request.body() else {}
    pedido = {k: str(d.get(k) or "") for k in ("objetivo", "criterios", "pasos", "archivo")}
    if not (pedido["objetivo"].strip() or pedido["pasos"].strip() or pedido["archivo"].strip()):
        raise HTTPException(400, "Escribe el objetivo en palabras, los pasos, o el archivo (boceto o video).")

    def trabajo(avisar, detener):
        return correr.probar(tarea=tid, movil=bool(d.get("movil")), animada=bool(d.get("animada")),
                             nivel=int(d.get("nivel") or 1), avisar=avisar, detener=detener, **pedido)["resultado"]

    def guardar(r):
        texto = (flujo.carpeta_de(f"tarea-{tid}") / "informe.md")
        if texto.is_file():
            artefactos.guardar_de_neutron(tid, "prueba_flujo.md", texto.read_text(encoding="utf-8"))
        registro.evento(registro.conectar(), tid, f"▶ Prueba de flujo: {r.get('veredicto', '?')}")

    try:
        return flujo.lanzar(f"tarea-{tid}", trabajo, al_terminar=guardar)
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.get("/api/experto/tareas/{tid}/flujo")
def tarea_flujo_estado(tid: int):
    from .. import flujo
    return flujo.estado(f"tarea-{tid}")


@router.post("/api/experto/tareas/{tid}/flujo/parar")
def tarea_flujo_parar(tid: int, request: Request):
    from .. import flujo
    from ..panel import _origen_local
    _origen_local(request)
    return {"parada": flujo.parar(f"tarea-{tid}")}


@router.get("/api/experto/tareas/{tid}/flujo/captura/{nombre}")
def tarea_flujo_captura(tid: int, nombre: str):
    """Una captura de la última prueba de flujo de la tarea (solo los PNG que deja la prueba)."""
    import re as _re
    from fastapi.responses import FileResponse
    from .. import flujo
    if not _re.fullmatch(r"(paso-\d{2}|cuadro-\d{2}|escritorio|celular)\.png", nombre):
        raise HTTPException(404)
    archivo = flujo.carpeta_de(f"tarea-{tid}") / nombre
    if not archivo.is_file():
        raise HTTPException(404)
    return FileResponse(archivo, media_type="image/png", headers={"Cache-Control": "no-store"})


# ---- Comprobaciones ----------------------------------------------------------

@router.post("/api/experto/tareas/{tid}/comprobar")
def tarea_comprobar(tid: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t or not t.get("directorio") or not Path(t["directorio"]).is_dir():
        raise HTTPException(400, "Esa tarea no tiene una carpeta donde comprobar.")
    directorio = t["directorio"]
    if (Path(directorio) / "checks.yaml").is_file():
        checks = guardian.comprobar(directorio)
        protegidos = guardian.leer_checks(directorio).get("protegidos") or []
        problemas = guardian.revisar(directorio, t.get("base") or "", protegidos=protegidos)
    else:
        # Sin checks.yaml: la verificación del proyecto, como un solo check.
        try:
            v = laboratorio.correr(tid)
        except ValueError as e:
            raise HTTPException(400, str(e))
        checks = [{"nombre": "Verificación del proyecto", "tipo": "comando", "critico": True,
                   "estado": "paso" if v["estado"] == "paso" else "fallo",
                   "salida": v["salida"], "segundos": v["segundos"]}]
        problemas = []
    return {"checks": checks, "problemas": problemas}


# ---- ¿Qué te parece? ---------------------------------------------------------

@router.post("/api/experto/tareas/{tid}/cambio")
async def tarea_cambio(tid: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    texto = (d.get("texto") or "").strip()
    if not texto:
        raise HTTPException(400, "Escribe el cambio en palabras normales.")
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t:
        raise HTTPException(404)
    try:
        nuevo = await anyio.to_thread.run_sync(lambda: laboratorio.preparar_reintento(tid, "", texto))
    except (ValueError, RuntimeError, ErrorPrivacidad) as e:
        raise HTTPException(400, str(e))
    cola.encolar(nuevo, t["proyecto"])
    return {"tarea_id": nuevo}


@router.post("/api/experto/tareas/{tid}/revision")
async def tarea_revision(tid: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json() if await request.body() else {}
    texto = (d.get("texto") or "").strip()
    con = registro.conectar()
    if not registro.tarea(con, tid):
        raise HTTPException(404)
    registro.evento(con, tid, "🔎 El dueño la envió a revisión: " + (texto or "(sin comentario)"))
    return {"ok": True}


# ---- Consejo (Asesores) ------------------------------------------------------

@router.post("/api/experto/consejo")
async def consejo_preguntar(request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    pregunta = (d.get("pregunta") or "").strip()
    proyecto = d.get("proyecto") or ""
    if not pregunta:
        raise HTTPException(400, "Escribe la pregunta.")
    try:
        return await anyio.to_thread.run_sync(lambda: consejo.consultar(pregunta, proyecto))
    except (ValueError, RuntimeError) as e:
        raise HTTPException(400, str(e))


@router.post("/api/experto/tareas/{tid}/adjuntar")
async def tarea_adjuntar(tid: int, request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    d = await request.json()
    asesor = (d.get("asesor") or "").strip() or "IA"
    texto = (d.get("texto") or "").strip()[:300]
    con = registro.conectar()
    if not registro.tarea(con, tid):
        raise HTTPException(404)
    registro.evento(con, tid, f"💬 Asesoría de {asesor}: {texto}")
    return {"ok": True}


# ---- Parar todo --------------------------------------------------------------

@router.post("/api/experto/parar_todo")
def parar_todo(request: Request):
    from ..panel import _origen_local
    _origen_local(request)
    con = registro.conectar()
    paradas = 0
    for f in cola.listar(con=con):
        if f["estado"] in ("en_cola", "corriendo"):
            cola.pausar(f["id"], con=con)
            paradas += 1
    for t in registro.tareas(con, 500):
        if t["estado"] == "en_curso":
            laboratorio.pausar(t["id"])
            paradas += 1
    return {"paradas": paradas}


# ---- Hoy (Resumen) -----------------------------------------------------------

@router.get("/api/experto/hoy")
def experto_hoy():
    con = registro.conectar()
    hoy = date.today().isoformat()
    todas = registro.tareas(con, 500)
    terminadas_hoy = sum(1 for t in todas if (t.get("terminada") or "").startswith(hoy))
    fila = cola.listar(con=con)
    for f in fila:
        t = registro.tarea(con, f["tarea_id"])
        f["titulo"] = t["titulo"] if t else None
    return {"terminadas_hoy": terminadas_hoy, "gasto": gasto.resumen(), "fila": fila}
