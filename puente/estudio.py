"""Motor del modo simple de Neutron v2."""

from __future__ import annotations

import json
import re
import shutil
import unicodedata
from pathlib import Path

import yaml

from . import (catalogo, cola, guardian, laboratorio, planificador, produccion,
               registro, sala, versiones)
from .config import CONFIG, DATOS, RAIZ
from . import procesos

ESQUEMA_PLANES = """
CREATE TABLE IF NOT EXISTS planes (
  id INTEGER PRIMARY KEY,
  proyecto TEXT,
  idea TEXT,
  json TEXT,
  ok INTEGER,
  errores TEXT,
  estado TEXT,
  tarea_id INTEGER,
  creado TEXT
)
"""

_SALAS: dict[str, str] = {}
_TIPOS = {"juego-web", "programa-archivos"}


def _slug(texto: str) -> str:
    base = unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode("ascii")
    limpio = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-")
    return limpio[:40]


def _con():
    DATOS.mkdir(parents=True, exist_ok=True)
    con = registro.conectar(DATOS / "tareas.db")
    con.execute(ESQUEMA_PLANES)
    return con


def _mis_proyectos() -> Path:
    ruta = RAIZ / "mis-proyectos"
    ruta.mkdir(parents=True, exist_ok=True)
    return ruta


def _carpeta_proyecto(proyecto: str) -> Path:
    carpeta = (_mis_proyectos() / proyecto).resolve()
    if not carpeta.is_dir():
        raise ValueError("No se encontró ese proyecto en Mis proyectos.")
    return carpeta


def _meta(carpeta: Path) -> dict:
    neutron = carpeta / "neutron.yaml"
    if not neutron.is_file():
        raise ValueError("El proyecto no tiene neutron.yaml: no parece una plantilla válida.")
    return yaml.safe_load(neutron.read_text(encoding="utf-8")) or {}


def _plan(con, plan_id: int) -> dict:
    fila = con.execute("SELECT * FROM planes WHERE id = ?", (plan_id,)).fetchone()
    if not fila:
        raise ValueError("No se encontró ese plan.")
    return dict(fila)


def _ultimo_plan(con, proyecto: str) -> dict | None:
    fila = con.execute("SELECT * FROM planes WHERE proyecto = ? ORDER BY id DESC LIMIT 1", (proyecto,)).fetchone()
    return dict(fila) if fila else None


def _cola_de_tarea(proyecto: str, tarea_id: int | None) -> dict | None:
    if not tarea_id:
        return None
    filas = [f for f in cola.listar(proyecto=proyecto) if f.get("tarea_id") == tarea_id]
    return filas[-1] if filas else None


def _etapa(version: int | None, plan: dict | None, tarea: dict | None, fila_cola: dict | None) -> str:
    estado_cola = (fila_cola or {}).get("estado", "")
    estado_tarea = (tarea or {}).get("estado", "")

    if estado_cola in ("en_cola", "corriendo") or estado_tarea == "en_curso":
        return "construyendo"
    if estado_cola in ("fallida", "pausada", "cancelada") or estado_tarea in ("fallida", "abortada", "pausada"):
        return "fallo"
    if estado_tarea in ("por_revisar", "correcta"):
        return "probar"
    if plan and plan.get("ok") and not plan.get("tarea_id") and plan.get("estado") == "propuesto":
        return "plan"
    if plan and plan.get("estado") == "construyendo":
        return "construyendo"
    return "funciona" if version else "plan"


def _detener_sala_anterior(proyecto: str) -> None:
    sid = _SALAS.get(proyecto)
    if sid:
        sala.detener(sid)


def _verificacion_por_defecto() -> str:
    # El .venv lo arma Neutron en cada tarea desde requirements-dev.txt de la plantilla (aislamiento).
    return r".venv\Scripts\python.exe -m pytest -q"


def crear(tipo: str, nombre: str) -> dict:
    if tipo not in _TIPOS:
        raise ValueError("El tipo debe ser «juego-web» o «programa-archivos».")
    slug = _slug(nombre)
    if not slug:
        raise ValueError("Escribe un nombre de proyecto más claro.")
    origen = RAIZ / "plantillas" / tipo
    if not origen.is_dir():
        raise ValueError(f"No se encontró la plantilla «{tipo}».")
    destino = _mis_proyectos() / slug
    if destino.exists():
        raise ValueError(f"Ya existe un proyecto llamado «{slug}». Elige otro nombre.")

    shutil.copytree(origen, destino)
    procesos.correr(["git", "-C", str(destino), "init", "-q", "-b", "main"], check=True)
    procesos.correr(["git", "-C", str(destino), "config", "user.name", "Neutron"], check=True)
    procesos.correr(["git", "-C", str(destino), "config", "user.email", "neutron@localhost"], check=True)
    v = versiones.aceptar(destino, "Versión inicial")

    catalogo.agregar(slug, str(destino.resolve()), "permite_nube", _verificacion_por_defecto())
    return {"proyecto": slug, "carpeta": str(destino.resolve()), "version": v["version"]}


def planificar(proyecto: str, idea: str) -> dict:
    carpeta = _carpeta_proyecto(proyecto)
    r = planificador.planificar(idea, str(carpeta))
    con = _con()
    estado = "propuesto" if r.get("ok") else "descartado"
    cur = con.execute(
        "INSERT INTO planes (proyecto, idea, json, ok, errores, estado, tarea_id, creado) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (
            proyecto,
            idea,
            json.dumps(r.get("plan"), ensure_ascii=False) if r.get("plan") is not None else None,
            int(bool(r.get("ok"))),
            json.dumps(r.get("errores") or [], ensure_ascii=False),
            estado,
            None,
            registro.ahora(),
        ),
    )
    con.commit()
    return {
        "plan_id": cur.lastrowid,
        "ok": bool(r.get("ok")),
        "plan": r.get("plan"),
        "errores": r.get("errores") or [],
    }


def _especificacion(plan_id: int, idea: str, datos_plan: dict, instrucciones: str) -> str:
    pasos = []
    for paso in datos_plan.get("pasos") or []:
        pasos.append(
            f"Paso {paso.get('id')}:\n"
            f"- objetivo: {paso.get('objetivo', '')}\n"
            f"- archivos: {', '.join(paso.get('archivos') or [])}\n"
            f"- criterios: {', '.join(paso.get('criterios') or [])}\n"
            f"- comprobación: {paso.get('comprobacion', '')}"
        )
    return (
        f"Tarea del modo simple de Neutron (plan {plan_id}).\n\n"
        f"Idea original de la persona:\n{idea}\n\n"
        f"Objetivo:\n{datos_plan.get('objetivo', '')}\n\n"
        f"Pasos:\n{chr(10).join(pasos)}\n\n"
        f"Instrucciones de neutron.yaml:\n{instrucciones}\n\n"
        "Reglas obligatorias:\n"
        "- No toques tests/, checks.yaml ni neutron.yaml.\n"
        "- Usa solo los archivos del plan.\n"
    )


def construir(plan_id: int) -> dict:
    con = _con()
    p = _plan(con, plan_id)
    if not p.get("ok"):
        raise ValueError("Ese plan tiene errores y no se puede construir.")
    if not p.get("json"):
        raise ValueError("Ese plan no trae pasos para construir.")
    carpeta = _carpeta_proyecto(p["proyecto"])
    meta = _meta(carpeta)
    plan_json = json.loads(p["json"])
    espec = _especificacion(plan_id, p.get("idea") or "", plan_json, str(meta.get("instrucciones") or "").strip())
    titulo = str(plan_json.get("objetivo") or f"Plan {plan_id}")
    modelo = CONFIG.get("v2", {}).get("modelo_construir", "deepseek/deepseek-v4-pro")
    tid = laboratorio.delegar_inicio(str(carpeta), espec, titulo, modelo=modelo)
    cola_id = cola.encolar(tid, p["proyecto"], con=con)
    con.execute("UPDATE planes SET estado = 'construyendo', tarea_id = ? WHERE id = ?", (tid, plan_id))
    con.commit()
    return {"tarea_id": tid, "cola_id": cola_id}


def estado(proyecto: str) -> dict:
    carpeta = _carpeta_proyecto(proyecto)
    meta = _meta(carpeta)
    ultima = versiones.ultima(carpeta)
    con = _con()
    p = _ultimo_plan(con, proyecto)
    tarea = registro.tarea(con, p.get("tarea_id")) if p and p.get("tarea_id") else None
    fila_cola = _cola_de_tarea(proyecto, p.get("tarea_id") if p else None)

    plan_out = None
    if p and p.get("json"):
        cargado = json.loads(p["json"])
        plan_out = {"plan_id": p["id"], "objetivo": cargado.get("objetivo"), "pasos": cargado.get("pasos") or []}

    tarea_out = None
    if tarea:
        eventos = [f"{e['hora']} {e['texto']}" for e in registro.eventos(con, tarea["id"])[-8:]]
        tarea_out = {
            "id": tarea["id"],
            "estado": tarea.get("estado"),
            "cola_id": (fila_cola or {}).get("id"),
            "cola_estado": (fila_cola or {}).get("estado"),
            "eventos": eventos,
            "resumen": tarea.get("resumen") or "",
        }

    return {
        "proyecto": proyecto,
        "nombre": meta.get("nombre") or proyecto,
        "tipo": meta.get("tipo") or "",
        "version": ultima["version"] if ultima else None,
        "etapa": _etapa(ultima["version"] if ultima else None, p, tarea, fila_cola),
        "plan": plan_out,
        "tarea": tarea_out,
    }


def _base_tarea_o_head(tarea: dict | None) -> str:
    base = (tarea or {}).get("base")
    return base or "HEAD"


def _check_navegador(check: dict, url_sala: str) -> dict:
    """Corre un check de tipo navegador contra la sala. Sin sala queda «no_comprobado»;
    si la url quedó vacía, «fallo»; si no, lo que diga la sala."""
    nombre = check.get("nombre") or "comprobación"
    critico = bool(check.get("critico", False))
    url = str(check.get("url") or "").replace("${ENTORNO_URL}", url_sala or "")
    if not url_sala:
        return {"nombre": nombre, "tipo": "navegador", "critico": critico,
                "estado": "no_comprobado", "salida": "no hay sala levantada", "segundos": 0.0}
    if not url:
        return {"nombre": nombre, "tipo": "navegador", "critico": critico,
                "estado": "fallo", "salida": "el check de navegador quedó sin una url para probar",
                "segundos": 0.0}
    r = sala.comprobar_navegador(
        url,
        espera=str(check.get("espera") or ""),
        sin_errores_consola=bool(check.get("sin_errores_consola", False)),
    )
    return {"nombre": nombre, "tipo": "navegador", "critico": critico,
            "estado": r["estado"], "salida": r["salida"], "segundos": 0.0}


def _revisar_para_probar(carpeta: Path, tarea: dict | None, url_sala: str = "") -> tuple[list[dict], list[str]]:
    checks = guardian.leer_checks(carpeta)
    protegidos = list(checks.get("protegidos") or [])
    problemas = guardian.revisar(carpeta, _base_tarea_o_head(tarea), protegidos=protegidos)
    comprobaciones = guardian.comprobar(carpeta)
    for i, check in enumerate(checks.get("checks") or []):
        if (isinstance(check, dict)
                and str(check.get("tipo") or "").strip().lower() == "navegador"
                and i < len(comprobaciones)):
            comprobaciones[i] = _check_navegador(check, url_sala)
    return comprobaciones, problemas


def _tarea_plan_actual(con, proyecto: str) -> dict | None:
    p = _ultimo_plan(con, proyecto)
    if not p or not p.get("tarea_id"):
        return None
    return registro.tarea(con, p["tarea_id"])


def probar(proyecto: str) -> dict:
    con = _con()
    tarea = _tarea_plan_actual(con, proyecto)
    carpeta = Path(tarea["directorio"]).resolve() if tarea and tarea.get("directorio") else _carpeta_proyecto(proyecto)

    _detener_sala_anterior(proyecto)
    s = sala.levantar(carpeta)
    _SALAS[proyecto] = s["id"]
    comprobaciones, problemas = _revisar_para_probar(carpeta, tarea, s.get("url") or "")
    return {
        "sala": s,
        "comprobaciones": comprobaciones,
        "problemas": problemas,
        "aprobado": bool(not problemas and guardian.aprobado(comprobaciones)),
    }


def detener(proyecto: str) -> dict:
    sid = _SALAS.get(proyecto)
    if sid:
        sala.detener(sid)
        _SALAS.pop(proyecto, None)
    return {"ok": True}


def aceptar(proyecto: str) -> dict:
    con = _con()
    p = _ultimo_plan(con, proyecto)
    if not p or not p.get("tarea_id"):
        raise ValueError("No hay una construcción lista para aceptar en este proyecto.")
    tarea = registro.tarea(con, p["tarea_id"])
    if not tarea:
        raise ValueError("No se encontró la tarea de esa construcción.")

    carpeta_tarea = Path(tarea["directorio"]).resolve() if tarea.get("directorio") else _carpeta_proyecto(proyecto)

    checks = guardian.leer_checks(carpeta_tarea)
    hay_navegador = any(isinstance(c, dict)
                        and str(c.get("tipo") or "").strip().lower() == "navegador"
                        for c in (checks.get("checks") or []))

    sid = None
    url_sala = ""
    try:
        if hay_navegador:
            try:
                s = sala.levantar(carpeta_tarea)
            except ValueError as e:
                raise ValueError(f"No se puede aceptar: no se pudo levantar la sala para probar el navegador. {e}")
            sid = s.get("id")
            url_sala = s.get("url") or ""
            if not url_sala:
                raise ValueError("No se puede aceptar: no se pudo levantar la sala para probar el navegador.")
        comprobaciones, problemas = _revisar_para_probar(carpeta_tarea, tarea, url_sala)
        if problemas:
            raise ValueError("No se puede aceptar: hay problemas del guardián. Revísalos en Probar.")
        if not guardian.aprobado(comprobaciones):
            raise ValueError("No se puede aceptar: falló una comprobación crítica.")
    finally:
        if sid is not None:
            sala.detener(sid)

    if tarea.get("rama"):
        laboratorio.integrar(p["tarea_id"])
    produccion.llevar(proyecto)
    carpeta = _carpeta_proyecto(proyecto)
    titulo = "Cambio aceptado"
    if p.get("json"):
        titulo = (json.loads(p["json"]).get("objetivo") or titulo)
    v = versiones.aceptar(carpeta, titulo)
    con.execute("UPDATE planes SET estado = 'aceptado' WHERE id = ?", (p["id"],))
    con.commit()
    return {"version": v["version"]}


def volver(proyecto: str) -> dict:
    carpeta = _carpeta_proyecto(proyecto)
    con = _con()
    p = _ultimo_plan(con, proyecto)
    if p and p.get("tarea_id"):
        for f in cola.listar(proyecto=proyecto, con=con):
            if f.get("tarea_id") == p["tarea_id"] and f.get("estado") in ("en_cola", "corriendo", "pausada"):
                cola.cancelar(f["id"], con=con)
        tarea = registro.tarea(con, p["tarea_id"])
        if tarea and tarea.get("rama") and tarea.get("estado") != "en_curso":
            laboratorio.descartar(p["tarea_id"])
        con.execute("UPDATE planes SET estado = 'descartado' WHERE id = ?", (p["id"],))
        con.commit()
    return versiones.volver_atras(carpeta)


def proyectos() -> list[dict]:
    base = _mis_proyectos()
    salida = []
    for carpeta in sorted([d for d in base.iterdir() if d.is_dir()], key=lambda x: x.name):
        proyecto = carpeta.name
        try:
            e = estado(proyecto)
        except ValueError:
            continue
        salida.append(
            {
                "proyecto": proyecto,
                "nombre": e["nombre"],
                "tipo": e["tipo"],
                "version": e["version"],
                "etapa": e["etapa"],
            }
        )
    return salida
