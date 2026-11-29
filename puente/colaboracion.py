"""Obras en marcha: el trabajo colaborativo de Neutron (el dueño, 2026-11-12; idea de Eigent/CAMEL Workforce).

Asignar es darle a cada IA su tarea. Colaborar es que lo que una descubre le sirva a la siguiente. Aquí:

- `lanzar(nombre)`: los segmentos de la obra (puente/obra.py) cuyas dependencias ya están hechas entran a la fila
  del panel a la vez (mismo grupo: corren en paralelo), y cada uno encuentra en su worktree una PIZARRA con el
  contrato y las notas que dejaron los segmentos de los que depende (puente/pizarra.py).
- `al_terminar(tarea, resultado)`: cuando un segmento termina, Neutron lee la nota que dejó su ejecutor
  (qué hizo, qué interfaz dejó, qué descubrió), la publica, marca el segmento hecho o fallido y lanza los que
  quedaron desbloqueados, que ya reciben esa nota.

Cada ejecutor escribe solo SU nota y edita solo SUS archivos (el contrato los reparte): nadie pisa a nadie.
El segmento se reconoce por la instrucción de la pizarra dentro de su encargo: así sigue siendo el mismo aunque
baje de modelo en la escalera (el reintento conserva el encargo).

Límite de esta primera versión: un segmento que depende de otro recibe su NOTA (interfaces y decisiones), no su
código; el código de todos se junta al integrar, en orden (DISENO_COLABORATIVO.md, C6).
"""

import re
import threading

from . import obra as obra_mod
from . import pizarra, registro

_lock = threading.RLock()
_MARCA = re.compile(r"segmento «([a-z0-9][a-z0-9-]*)» de la obra «([a-z0-9][a-z0-9-]*)»")


def de_encargo(especificacion: str) -> tuple[str, str] | None:
    """(obra, segmento) si el encargo es de un segmento de obra; None si es una tarea suelta."""
    m = _MARCA.search(especificacion or "")
    return (m.group(2), m.group(1)) if m else None


def encargo(o: dict, seg: dict) -> str:
    """El encargo de un segmento, con la plantilla de preparar-encargo y la instrucción de la pizarra."""
    letras = "abcdefghijklmnopqrstuvwxyz"
    partes = [f"OBJETIVO: {seg.get('titulo') or seg['id']}" + (f" — {seg['objetivo']}" if seg.get("objetivo") else ""),
              "", pizarra.instruccion(o["nombre"], seg["id"])]
    if seg.get("encargo"):
        partes += ["", str(seg["encargo"]).strip()]
    partes += ["", "ARCHIVOS PERMITIDOS: " + ", ".join(seg.get("archivos") or []),
               "NO TOCAR: todo lo demás, en especial los archivos de los otros segmentos de la obra.",
               "", "CRITERIOS"]
    partes += [f"{letras[i % 26]}) {c}" for i, c in enumerate(seg.get("criterios") or [])]
    if seg.get("verificacion"):
        partes += ["", f"VERIFICACIÓN: {seg['verificacion']}"]
    return "\n".join(partes)


def _segmento(o: dict, sid: str) -> dict | None:
    return next((s for s in o.get("segmentos") or [] if isinstance(s, dict) and s.get("id") == sid), None)


def lanzar(nombre: str) -> list[int]:
    """Encola los segmentos listos de la obra (sus dependencias hechas, ellos sin empezar). Devuelve las tareas."""
    from . import cola, laboratorio, privacidad
    with _lock:
        o = obra_mod.cargar(nombre)
        if o is None:
            raise ValueError(f"No hay una obra «{nombre}».")
        conf = privacidad.proyectos().get(o.get("proyecto") or "")
        if not conf:
            raise ValueError(f"La obra «{nombre}» no dice de qué proyecto es (clave «proyecto»).")
        estado = o.setdefault("estado", {})
        hechos = {s for s, e in estado.items() if e == "hecho"}
        empezados = {s for s, e in estado.items() if e in ("en_curso", "fallido")}
        con = registro.conectar()
        tareas = []
        for sid in obra_mod.listos(o, hechos, empezados):
            seg = _segmento(o, sid)
            tid = laboratorio.delegar_inicio(conf["ruta_abs"], encargo(o, seg), f"{nombre} · {seg.get('titulo') or sid}",
                                             origen="obra")
            t = registro.tarea(con, tid)
            pizarra.escribir(t["directorio"], pizarra.armar(nombre, sid, seg.get("depende_de") or [],
                                                            o.get("contrato", "")))
            registro.evento(con, tid, f"🧱 obra «{nombre}», segmento «{sid}»: su pizarra trae el contrato y "
                            f"{len(seg.get('depende_de') or [])} nota(s) de los segmentos de los que depende")
            cola.encolar(tid, o["proyecto"], con=con, grupo=nombre)
            estado[sid] = "en_curso"
            o.setdefault("tareas", {})[sid] = tid
            tareas.append(tid)
        if tareas:
            obra_mod.guardar(o)
        return tareas


def al_terminar(tid: int, resultado: dict) -> str:
    """Si la tarea es un segmento de obra: publica su nota, lo marca y lanza lo desbloqueado. Devuelve qué hizo."""
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t:
        return ""
    cual = de_encargo(t.get("especificacion") or "")
    if not cual:
        return ""
    nombre, sid = cual
    with _lock:
        o = obra_mod.cargar(nombre)
        if o is None or _segmento(o, sid) is None:
            return ""
        nota = pizarra.leer_nota(t.get("directorio") or "")
        if nota:
            pizarra.publicar(nombre, sid, nota)
        v = resultado.get("verificacion") or {}
        estado_tarea = resultado.get("estado")
        if estado_tarea == "por_revisar" and (not v or v.get("estado") == "paso"):
            nuevo = "hecho"
        elif estado_tarea in ("pausada", "pregunta", "en_curso"):
            return ""  # sigue viva: se decide cuando termine de verdad
        else:
            nuevo = "fallido"
        o.setdefault("estado", {})[sid] = nuevo
        o.setdefault("tareas", {})[sid] = tid
        obra_mod.guardar(o)
        registro.evento(con, tid, f"🧱 segmento «{sid}» {nuevo}" + (" · dejó su nota para los que siguen" if nota
                                                                    else " · no dejó nota"))
        lanzadas = lanzar(nombre) if nuevo == "hecho" else []
    if lanzadas:
        registro.evento(con, tid, f"🧱 desbloqueó {len(lanzadas)} segmento(s): tareas {', '.join(map(str, lanzadas))}")
    return f"{sid}: {nuevo}" + (f"; lanzó {lanzadas}" if lanzadas else "")


def resumen(nombre: str) -> str:
    """La obra para leerla en el chat: segmentos, de qué dependen, estado, tarea y si dejó nota."""
    o = obra_mod.cargar(nombre)
    if o is None:
        return f"No hay una obra «{nombre}». Hay: {', '.join(obra_mod.listar()) or 'ninguna'}."
    notas = pizarra.notas(nombre)
    filas = [f"Obra «{nombre}» · proyecto {o.get('proyecto', '¿?')}"]
    for capa_n, capa in enumerate(obra_mod.capas(o), 1):
        for sid in capa:
            seg = _segmento(o, sid)
            filas.append(f"  {capa_n}. {sid} [{(o.get('estado') or {}).get(sid, 'pendiente')}]"
                         + (f" tarea {o['tareas'][sid]}" if sid in (o.get("tareas") or {}) else "")
                         + (f" ← {', '.join(seg.get('depende_de'))}" if seg.get("depende_de") else "")
                         + (" · con nota" if sid in notas else ""))
    return "\n".join(filas)
