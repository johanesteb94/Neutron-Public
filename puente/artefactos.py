"""Artefactos: lo que una tarea produce y una persona puede abrir y probar (Laboratorio, Fase 1).

Plan: «Neutron — Laboratorio de experimentos y artefactos reales» (decisión del dueño, 2026-10-26). Cada tipo de
resultado lo describe un **adaptador** con el contrato del plan (§4): qué es, cómo se reconoce, cómo
se abre, cómo se comprueba, qué red y qué riesgo tiene. El núcleo no sabe de aplicaciones: solo
consulta esta tabla.

Reglas de seguridad del contrato:
- Las rutas son relativas y se resuelven dentro de la carpeta de la tarea (o de datos\\artefactos\\<n>):
  nada fuera, ni por `..` ni por enlaces.
- Ningún modelo elige el ejecutable ni los argumentos: cada adaptador los arma con una lista fija
  (`argv`), sin shell. Los adaptadores que aún no saben abrir (Fases 2 y 3) lo dicen.
"""

import hashlib
import json
import re
from pathlib import Path

from . import registro
from .config import DATOS

CARPETA_NEUTRON = DATOS / "artefactos"

_GUI = re.compile(r"^\s*(?:import|from)\s+(tkinter|customtkinter|PySide6|PySide2|PyQt5|PyQt6|pygame|flet|wx|kivy|"
                  r"dearpygui|webview|pywebview|ttkbootstrap)\b", re.M)
_BPY = re.compile(r"^\s*(?:import|from)\s+bpy\b", re.M)


def _contenido(p: Path, n: int = 20_000) -> str:
    try:
        return p.read_text(encoding="utf-8", errors="replace")[:n]
    except OSError:
        return ""


# El contrato (§4 del plan). `abrir`: cómo se abre hoy; None = todavía no (dice en qué fase).
ADAPTADORES: dict[str, dict] = {
    "html": {
        "nombre": "Página o mockup HTML", "extensiones": (".html", ".htm"),
        "abrir": "vista", "fase": 1, "red": "bloqueada", "riesgo": "bajo",
        "verificacion": ["existe", "sha256"], "salud": "la vista responde 200", "limpieza": "nada que cerrar",
        "probar": "«👁 Ver» en el Laboratorio: se abre aislado (otro puerto, CSP), sin acceso a Neutron ni a internet.",
    },
    "python_gui": {
        "nombre": "Aplicación Python con ventana", "extensiones": (".py",),
        "detectar": lambda p: bool(_GUI.search(_contenido(p))),
        "abrir": None, "fase": 2, "red": "bloqueada", "riesgo": "medio",
        "verificacion": ["existe", "sha256", "arranca y sigue viva 5 s"], "salud": "el proceso sigue vivo",
        "limpieza": "cerrar la jaula (mata la ventana y sus hijos)",
        "probar": "Fase 2: «▶ Abrir» la lanza con el .venv de su tarea, en la jaula, con botón «■ Detener».",
    },
    "blender": {
        "nombre": "Escena o script de Blender", "extensiones": (".blend", ".py"),
        "detectar": lambda p: p.suffix == ".blend" or bool(_BPY.search(_contenido(p))),
        "abrir": None, "fase": 3, "red": "bloqueada", "riesgo": "medio",
        "verificacion": ["existe", "sha256", "render generado"], "salud": "Blender termina con código 0",
        "limpieza": "cerrar Blender", "probar": "Fase 3: render en segundo plano y «Abrir en Blender». Falta instalar Blender.",
    },
    "imagen": {
        "nombre": "Imagen", "extensiones": (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"),
        "abrir": "vista", "fase": 1, "red": "bloqueada", "riesgo": "bajo",
        "verificacion": ["existe", "sha256"], "salud": "—", "limpieza": "—",
        "probar": "«👁 Ver» en el Laboratorio.",
    },
    "documento": {
        "nombre": "Documento", "extensiones": (".pdf", ".docx", ".odt", ".rtf"),
        "abrir": None, "fase": 4, "red": "bloqueada", "riesgo": "bajo",
        "verificacion": ["existe", "sha256", "se puede abrir"], "salud": "—", "limpieza": "cerrar el visor",
        "probar": "Más adelante: abrir una copia en LibreOffice (no está instalado en este equipo).",
    },
    "hoja_calculo": {
        "nombre": "Hoja de cálculo", "extensiones": (".xlsx", ".xls", ".ods", ".csv"),
        "abrir": None, "fase": 4, "red": "bloqueada", "riesgo": "bajo",
        "verificacion": ["existe", "sha256", "se puede abrir"], "salud": "—", "limpieza": "cerrar el visor",
        "probar": "Más adelante: abrir una copia; el original nunca se sobrescribe.",
    },
    "apk": {
        "nombre": "App de Android (APK)", "extensiones": (".apk",),
        "abrir": None, "fase": 2, "red": "—", "riesgo": "medio",
        "verificacion": ["existe", "sha256"], "salud": "se instala en el teléfono (adb: Success)",
        "limpieza": "desinstalarla del teléfono si ya no sirve",
        "probar": "«Instalar en mi teléfono»: android(accion=\"instalar\", tarea=N) con el teléfono conectado por USB y la depuración USB activa; luego android(accion=\"captura\").",
    },
    "reporte": {
        "nombre": "Informe de Neutron", "extensiones": (".md",),
        "abrir": "texto", "fase": 1, "red": "—", "riesgo": "bajo",
        "verificacion": ["existe", "sha256"], "salud": "—", "limpieza": "—",
        "probar": "Se lee en el Laboratorio. Lo genera Neutron (p. ej. una auditoría).",
    },
}


def tipos() -> dict:
    """El contrato sin las funciones de detección: para el panel y para Claude."""
    return {t: {k: v for k, v in a.items() if k != "detectar"} | {"extensiones": list(a["extensiones"])}
            for t, a in ADAPTADORES.items()}


def detectar_tipo(p: Path) -> str | None:
    """El primer adaptador que lo reconoce. `.py` solo cuenta si tiene ventana o es de Blender:
    un módulo cualquiera no es un artefacto para probar a mano."""
    suf = p.suffix.lower()
    for t, a in ADAPTADORES.items():
        if t == "reporte" or suf not in a["extensiones"]:
            continue
        if "detectar" in a and not a["detectar"](p):
            continue
        return t
    return None


def bases(t: dict) -> dict[str, Path]:
    """Dónde puede vivir un artefacto de esta tarea."""
    salida = {"neutron": (CARPETA_NEUTRON / str(t["id"])).resolve()}
    if t.get("directorio"):
        salida["tarea"] = Path(t["directorio"]).resolve()
    return salida


def resolver(t: dict, ruta: str, base: str = "tarea") -> Path:
    """Ruta relativa → absoluta, solo dentro de su base. Rechaza absolutas, `..` y enlaces que salgan."""
    raiz = bases(t).get(base)
    if raiz is None:
        raise ValueError(f"La tarea {t['id']} no tiene carpeta '{base}'.")
    rel = Path(ruta.replace("\\", "/"))
    if rel.is_absolute() or rel.drive or ".." in rel.parts:
        raise ValueError(f"Ruta no permitida: {ruta} (tiene que ser relativa a la carpeta de la tarea).")
    final = (raiz / rel).resolve()
    if final != raiz and raiz not in final.parents:
        raise ValueError(f"Ruta fuera de la carpeta de la tarea: {ruta}")
    return final


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for bloque in iter(lambda: f.read(1 << 20), b""):
            h.update(bloque)
    return h.hexdigest()


def registrar(tid: int, ruta: str, tipo: str = "", base: str = "tarea", origen: str = "claude",
              nota: str = "", corrida_id: int | None = None, con=None) -> dict:
    con = con or registro.conectar()
    t = registro.tarea(con, tid)
    if not t:
        raise ValueError(f"No hay una tarea {tid}.")
    p = resolver(t, ruta, base)
    if not p.is_file():
        raise FileNotFoundError(f"No existe el archivo {ruta} en la carpeta de la tarea {tid}.")
    tipo = tipo or detectar_tipo(p) or ("reporte" if p.suffix.lower() == ".md" and base == "neutron" else "")
    if tipo not in ADAPTADORES:
        raise ValueError(f"Tipo de artefacto desconocido: {tipo or '(no se reconoce)'}. Tipos: {', '.join(ADAPTADORES)}")
    rel = p.relative_to(bases(t)[base]).as_posix()
    aid = registro.guardar_artefacto(con, tarea_id=tid, corrida_id=corrida_id, tipo=tipo, nombre=p.name, ruta=rel,
                                     base=base, sha256=sha256(p), tamano=p.stat().st_size, origen=origen, notas=nota or None)
    return registro.artefacto(con, aid)


def guardar_de_neutron(tid: int, nombre: str, contenido: str, tipo: str = "reporte", con=None) -> dict:
    """Un artefacto que escribe Neutron (no el ejecutor): va a datos\\artefactos\\<tarea>\\."""
    carpeta = CARPETA_NEUTRON / str(tid)
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / nombre).write_text(contenido, encoding="utf-8")
    return registrar(tid, nombre, tipo, base="neutron", origen="neutron", con=con)


def detectar(tid: int, con=None) -> list[dict]:
    """Registra como artefactos los archivos que cambió la tarea y que algún adaptador reconoce,
    más los del perfil del proyecto (`artefactos:` en proyectos.yaml, patrones relativos)."""
    con = con or registro.conectar()
    t = registro.tarea(con, tid)
    if not t or not t.get("directorio") or not Path(t["directorio"]).is_dir():
        return []
    candidatos = list(json.loads(t["archivos"]) if t.get("archivos") else [])
    from .laboratorio import perfil  # aquí: laboratorio importa este módulo
    for patron in perfil(t["proyecto"]).get("artefactos") or []:
        if isinstance(patron, str) and not Path(patron).is_absolute() and ".." not in Path(patron).parts:
            candidatos += [p.relative_to(t["directorio"]).as_posix() for p in Path(t["directorio"]).glob(patron)]
    hechos = []
    for rel in dict.fromkeys(candidatos):
        try:
            p = resolver(t, rel)
        except ValueError:
            continue
        if p.is_file() and detectar_tipo(p):
            hechos.append(registrar(tid, rel, origen="detectado", con=con))
    return hechos


def comprobar(aid: int, con=None) -> dict:
    """¿Sigue ahí y es el mismo? Cambia el estado a listo / cambiado / falta."""
    con = con or registro.conectar()
    a = registro.artefacto(con, aid)
    if not a:
        raise ValueError(f"No hay un artefacto {aid}.")
    t = registro.tarea(con, a["tarea_id"])
    try:
        p = resolver(t, a["ruta"], a["base"])
    except ValueError:
        p = None
    estado = "falta" if not p or not p.is_file() else ("listo" if sha256(p) == a["sha256"] else "cambiado")
    registro.actualizar_artefacto(con, aid, estado=estado)
    return registro.artefacto(con, aid)


def para_paquete(tid: int, con=None) -> list[dict]:
    """Lo que va en el paquete de revisión: corto y con cómo probarlo."""
    return [{"id": a["id"], "tipo": a["tipo"], "nombre": a["nombre"], "ruta": a["ruta"], "base": a["base"],
             "sha256": a["sha256"][:12], "estado": a["estado"], "origen": a["origen"],
             "probar": ADAPTADORES.get(a["tipo"], {}).get("probar", "")}
            for a in registro.artefactos(con or registro.conectar(), tid)]
