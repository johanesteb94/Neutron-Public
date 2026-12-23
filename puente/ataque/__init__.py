"""Prueba de seguridad: Neutron ataca la app de una tarea ANTES de que llegue a la gente (2026-12-22).

Idea de Strix (Apache 2.0; de ahí el cierre en tres estados y exigir una prueba), hecha a la medida de Neutron: sin
Docker, sin modelo y sin gastar cupo. La app corre en la jaula sobre una COPIA desechable y se le mandan datos
inofensivos. Cada resultado queda:
  confirmada  la prueba lo demostró (y dice cómo repetirla)
  abierta     hay una señal, pero no quedó demostrado: lo mira una persona o Claude

Dos frenos: solo se habla con 127.0.0.1, y si el puerto de la app YA está ocupado no se hace nada, porque lo que
responde ahí sería la app de verdad con sus datos. Por omisión solo se consulta (GET); los formularios (POST) se
prueban con `completo=True`, porque una app puede escribir en una base de datos que está fuera de la copia.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from .. import auditoria, jaula, procesos, sala
from ..config import DATOS
from . import codigo, pruebas
from .superficie import Superficie, de_openapi, de_pagina, del_codigo

CARPETA = DATOS / "ataques"
PESADAS = (".venv", "venv", "node_modules")   # se enlazan, no se copian
NO_COPIAR = {".git", ".neutron", "__pycache__", ".pytest_cache", "worktrees", "cache-uv", *PESADAS}
MAX_COPIA = 1_500_000_000
ORDEN = {"alta": 0, "media": 1, "baja": 2}
SENUELO_EXT = ".txt"
AVISO_SENUELO = ("Archivo señuelo de la prueba de seguridad de Neutron. Si lo estás viendo abierto, la app que se está "
                 "probando lo abrió por su cuenta: es una señal de que ejecuta comandos con lo que le escriben. Puedes "
                 "cerrarlo; se borra solo al terminar la prueba.\n")


def senuelo(base: Path) -> dict:
    """El archivo señuelo: si su texto aparece en una respuesta, la app leyó un archivo que no debía.

    Cuidado medido el 2026-12-22 (al dueño se le llenó el Bloc de notas de pestañas): una app que pasa lo que le
    escriben a `cmd` (p. ej. `echo <dato>`) con un dato `../../X` hace que cmd EJECUTE el archivo `echo/../X`
    (quita los puntos de «echo..»): abre `X` una carpeta más arriba de lo pedido, y como es .txt Windows lo abre con
    el Bloc de notas, que sale de la jaula. Dos defensas: el nombre lleva «^», que cmd consume como escape (lo que
    intenta abrir nunca existe; Python sí lo lee tal cual, así la detección sigue igual), y NO hay copia dentro de la
    carpeta de la app (donde caía `../../X`). Medido: 0 aperturas en 18 (seis valores por tres formas de llamar a cmd).
    """
    canario = {"nombre": f"senuelo^{secrets.token_hex(3)}{SENUELO_EXT}", "texto": f"NEUTRON-{secrets.token_hex(12)}"}
    canario["ruta"] = str(base / canario["nombre"])
    (base / canario["nombre"]).write_text(AVISO_SENUELO + canario["texto"] + "\n", encoding="utf-8")
    return canario

_candado = threading.Lock()
_vivos: dict[str, dict] = {}


# ---- La copia -------------------------------------------------------------------------------------------------

def _archivos(carpeta: Path) -> list[Path]:
    """Lo que se copia para probar. Si es un repositorio git: lo versionado más lo nuevo NO ignorado, nunca lo
    ignorado (datos, bóvedas, modelos, secretos). Es lo mismo que recibe una tarea en su worktree. Medido con un
    proyecto real el 2026-12-23: 36 GB en la carpeta (modelos, datos y la bóveda personal) contra 13,7 MB versionados;
    copiar la carpeta entera llevaba los datos personales a la jaula y además se negaba por el tamaño."""
    carpeta = Path(carpeta)
    if (carpeta / ".git").exists():
        r = procesos.correr(["git", "-C", str(carpeta), "ls-files", "-co", "--exclude-standard", "-z"],
                            capture_output=True, timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode == 0:
            salida = []
            for rel in (r.stdout or b"").decode("utf-8", "replace").split("\0"):
                if rel and not (set(Path(rel).parts[:-1]) & NO_COPIAR) and (carpeta / rel).is_file():
                    salida.append(carpeta / rel)
            return sorted(salida)
    salida = []
    for raiz, dirs, nombres in os.walk(carpeta):
        dirs[:] = [d for d in dirs if d not in NO_COPIAR]
        salida += [Path(raiz) / n for n in nombres if n != ".git"]  # en un worktree, .git es un archivo
    return sorted(salida)


def huella(carpeta) -> str:
    """El contenido del código: si cambia, el informe anterior ya no vale."""
    carpeta, h = Path(carpeta), hashlib.sha256()
    for f in _archivos(carpeta):
        if f.suffix.lower() in auditoria.EXTENSIONES:
            h.update(f.relative_to(carpeta).as_posix().encode())
            h.update(f.read_bytes())
    return h.hexdigest()[:16]


def _copiar(origen: Path, destino: Path) -> None:
    archivos = _archivos(origen)
    if sum(f.stat().st_size for f in archivos) > MAX_COPIA:
        raise ValueError("El proyecto pesa más de 1,5 GB: no se puede probar sobre una copia.")
    for f in archivos:
        d = destino / f.relative_to(origen)
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, d)
    for nombre in PESADAS:
        if (origen / nombre).is_dir():
            procesos.correr(["cmd", "/c", "mklink", "/J", str(destino / nombre), str(origen / nombre)],
                            capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def _borrar(base: Path) -> None:
    for nombre in PESADAS:  # primero el enlace: nunca borrar a través de él
        enlace = base / "app" / nombre
        if enlace.is_junction():
            os.rmdir(enlace)
    for _ in range(5):
        shutil.rmtree(base, ignore_errors=True)
        if not base.exists():
            return
        time.sleep(0.4)


def _ocupado(url: str) -> bool:
    u = urlsplit(url)
    for familia, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        with socket.socket(familia, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            try:
                if s.connect_ex((host, u.port or 80)) == 0:
                    return True
            except OSError:
                continue
    return False


# ---- El ataque ------------------------------------------------------------------------------------------------

def _app(url: str, app: Path, archivos: list[Path], canario: dict, r: dict, completo: bool, estatica: bool,
         max_peticiones: int, max_s: int, detener: threading.Event, avisar) -> None:
    s = Superficie()
    if not estatica:
        del_codigo(app, archivos, s)
    c = pruebas.Cliente(url, max_peticiones, max_s, detener)
    trampa = pruebas.Trampa()
    ruta0 = urlsplit(url).path or "/"
    fallas, vistas = r["hallazgos"], set()

    def anotar(f):
        if f and (f["tipo"], f["donde"]) not in vistas:
            vistas.add((f["tipo"], f["donde"]))
            fallas.append(f)
            avisar(("⛔ " if f["estado"] == "confirmada" else "• ") + f["titulo"])

    try:
        avisar("Buscando por dónde entra información a la app")
        inicio = c.pedir("GET", ruta0)
        if not estatica:
            doc = c.pedir("GET", "/openapi.json")
            if doc.estado == 200:
                try:
                    de_openapi(json.loads(doc.texto), s)
                except (ValueError, AttributeError, TypeError):
                    pass
        s.pagina(ruta0, "navegando")
        cola, hechas = [ruta0] + [p for p in s.paginas if p != ruta0], set()
        while cola and len(hechas) < 40:
            ruta = cola.pop(0)
            if ruta in hechas:
                continue
            hechas.add(ruta)
            p = c.pedir("GET", ruta)
            anotar(pruebas.traza(p, f"GET {ruta}"))
            if "html" in p.cabeceras.get("content-type", ""):
                cola += de_pagina(p.texto, ruta, c.base, s)
        bases = [f.relative_to(app).as_posix() for f in archivos if f.suffix.lower() in (".db", ".sqlite", ".sqlite3")]
        avisar("Probando si entrega archivos que no debería")
        for f in pruebas.expuestos(c, bases[:10]):
            anotar(f)
        if not estatica:
            for f in pruebas.rutas_estaticas(c, list(s.paginas), canario) + pruebas.cabeceras(c, inicio, ruta0):
                anotar(f)
            for ruta in dict.fromkeys(s.con_llave):
                x = c.pedir("GET", ruta)
                if 200 <= x.estado < 300:
                    anotar(pruebas._falla("acceso", "alta", "Dice pedir inicio de sesión, pero responde sin él", None,
                                          f"Sin identificarnos respondió {x.estado} con {len(x.texto)} caracteres.",
                                          "Si trae datos de alguien, cualquiera puede verlos.",
                                          "Exigir la sesión en esa dirección, o quitarle el candado si es pública.",
                                          f"GET {ruta}", "abierta", f"GET {ruta}"))
            puntos = [p for p in s.puntos.values() if completo or p.metodo == "GET"]
            r["entradas"] = len(puntos)
            r["sin_probar_post"] = 0 if completo else sum(p.metodo == "POST" for p in s.puntos.values())
            for i, p in enumerate(puntos, 1):
                avisar(f"Entrada {i} de {len(puntos)}: {p.metodo} {p.ruta} · «{p.nombre}»")
                raro = c.enviar(p, "\u00f1'\"<{[" + "9" * 40)
                anotar(pruebas.traza(raro, f"{p.metodo} {p.ruta}"))
                for prueba in (lambda: pruebas.sql(c, p), lambda: pruebas.xss(c, p),
                               lambda: pruebas.plantilla_y_comando(c, p), lambda: pruebas.archivos(c, p, canario),
                               lambda: pruebas.direcciones(c, p, trampa)):
                    anotar(prueba())
                r["entradas_probadas"] = i
    except pruebas.Limite as e:
        r["corte"] = str(e)
    finally:
        r["peticiones"], r["paginas"] = c.n, len(s.paginas)
        r["omitidas"], r["login"] = sorted(s.omitidas)[:30], s.login
        c.cerrar()
        trampa.cerrar()


def atacar(carpeta, perfil: dict | None = None, artefactos: list[dict] | None = None, completo: bool = False,
           clave: str = "", avisar=None, detener: threading.Event | None = None, max_peticiones: int = 3000,
           max_s: int = 240) -> dict:
    """Prueba la app de `carpeta` sobre una copia. Devuelve el informe (y lo guarda si hay `clave`)."""
    carpeta, avisar = Path(carpeta).resolve(), avisar or (lambda t: None)
    detener, t0 = detener or threading.Event(), time.time()
    r = {"fecha": time.strftime("%Y-%m-%d %H:%M"), "huella": huella(carpeta), "completo": completo, "hallazgos": [],
         "web": False, "motivo": "", "peticiones": 0, "paginas": 0, "entradas": 0, "entradas_probadas": 0,
         "sin_probar_post": 0, "omitidas": [], "login": False, "corte": ""}
    avisar("Leyendo el código")
    r["hallazgos"] += codigo.revisar(carpeta, auditoria.archivos_de(carpeta))
    salud = ((perfil or {}).get("salud") or "").strip()
    base = jaula.carpeta(f"ataque-{secrets.token_hex(4)}")
    sid = None
    try:
        if salud and urlsplit(salud).hostname not in pruebas.LOCALES:
            r["motivo"] = f"La dirección del proyecto ({salud}) no es de este equipo: solo se prueba lo que corre aquí."
        elif salud and _ocupado(salud):
            r["motivo"] = (f"Ya hay algo respondiendo en {salud}. Puede ser tu app de verdad, con tus datos: ciérrala y "
                           "vuelve a intentarlo.")
        else:
            app = base / "app"
            _copiar(carpeta, app)
            canario = senuelo(base)
            htmls = []
            for a in artefactos or []:
                p = Path(a.get("archivo") or "")
                if p.is_absolute() and p.is_relative_to(carpeta):
                    htmls.append({"tipo": "html", "archivo": str(app / p.relative_to(carpeta))})
            avisar("Encendiendo una copia de la app, encerrada y sin internet")
            try:
                s = sala.levantar(app, perfil=perfil, artefactos=htmls)
                sid = s["id"]
            except (ValueError, OSError) as e:
                s = {"motivo": str(e)}
            if s.get("url") and s.get("estado") == "corriendo":
                r["web"] = True
                _app(s["url"], app, auditoria.archivos_de(app) + [f for f in _archivos(app) if f.suffix.lower() in (
                    ".db", ".sqlite", ".sqlite3")], canario, r, completo, s["tipo"] == "estatico", max_peticiones, max_s,
                    detener, avisar)
            else:
                r["motivo"] = s.get("motivo") or "No es una página ni un servidor: solo se revisó el código."
    finally:
        if sid:
            sala.detener(sid)
        _borrar(base)
    _atar_al_codigo(r["hallazgos"])
    r["hallazgos"].sort(key=lambda h: (h["estado"] != "confirmada", ORDEN[h["severidad"]]))
    r["segundos"] = round(time.time() - t0)
    if clave:
        CARPETA.mkdir(parents=True, exist_ok=True)
        (CARPETA / f"{_seguro(clave)}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    return r


def _atar_al_codigo(hallazgos: list[dict]) -> None:
    """Una sospecha del código que el ataque ya demostró en el mismo archivo no se cuenta dos veces."""
    probadas = {(h["tipo"], m.group(1)) for h in hallazgos if h["estado"] == "confirmada"
                for m in [re.search(r"· ([^\s·]+):\d+$", h["donde"])] if m}
    hallazgos[:] = [h for h in hallazgos if h["estado"] == "confirmada" or h["repetir"]
                    or (h["tipo"], h["donde"].rsplit(":", 1)[0]) not in probadas]


def _seguro(clave: str) -> str:
    return re.sub(r"[^\w\-]", "_", clave)


def ultimo(clave: str, carpeta=None) -> dict | None:
    """El último informe. Con `carpeta`, dice en «vigente» si el código sigue siendo el que se probó."""
    f = CARPETA / f"{_seguro(clave)}.json"
    try:
        r = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    r["vigente"] = carpeta is None or huella(carpeta) == r["huella"]
    return r


# ---- En segundo plano (el panel) ------------------------------------------------------------------------------

def lanzar(clave: str, carpeta, al_terminar=None, **kw) -> dict:
    with _candado:
        if any(v["estado"] == "corriendo" for v in _vivos.values()):
            raise ValueError("Ya hay una prueba de seguridad corriendo: espera a que termine o detenla.")
        vivo = _vivos[clave] = {"estado": "corriendo", "pasos": [], "_detener": threading.Event()}

    def avisar(texto):
        vivo["pasos"] = (vivo["pasos"] + [texto])[-60:]

    def correr():
        try:
            r = atacar(carpeta, clave=clave, avisar=avisar, detener=vivo["_detener"], **kw)
            if al_terminar:
                al_terminar(r)
            vivo["estado"] = "listo"
        except Exception as e:  # noqa: BLE001 — el hilo no puede morir callado
            vivo.update(estado="error", motivo=str(e)[:400])

    threading.Thread(target=correr, daemon=True, name=f"ataque-{clave}").start()
    return estado(clave)


def estado(clave: str, carpeta=None) -> dict:
    vivo = _vivos.get(clave) or {"estado": "nada", "pasos": []}
    e = {k: v for k, v in vivo.items() if not k.startswith("_")}
    if e["estado"] != "corriendo":
        e["informe"] = ultimo(clave, carpeta)
        if e["informe"]:
            e["cabeza"] = cabeza(e["informe"])
    return e


def parar(clave: str) -> bool:
    vivo = _vivos.get(clave)
    if not vivo or vivo["estado"] != "corriendo":
        return False
    vivo["_detener"].set()
    return True


# ---- En palabras ----------------------------------------------------------------------------------------------

def confirmadas(r: dict) -> list[dict]:
    return [h for h in r["hallazgos"] if h["estado"] == "confirmada"]


def cabeza(r: dict) -> str:
    si, dudas = confirmadas(r), len(r["hallazgos"]) - len(confirmadas(r))
    graves = sum(h["severidad"] == "alta" for h in si)
    if graves:
        t = f"No la publiques todavía: {graves} falla(s) grave(s) demostrada(s)."
    elif si:
        t = f"Sin fallas graves demostradas; {len(si)} cosa(s) por mejorar."
    elif r["web"]:
        t = "Ninguna de las pruebas encontró una falla."
    else:
        t = "La app no se pudo atacar en marcha: solo se revisó el código."
    return t + (f" {dudas} señal(es) por revisar." if dudas else "")


def limites(r: dict) -> list[str]:
    """Lo que NO se probó: un informe limpio no puede leerse como «es segura»."""
    n = []
    if not r["web"]:
        n.append(r["motivo"] or "La app no se encendió.")
    if r["login"]:
        n.append("Hay inicio de sesión: lo que está detrás no se probó.")
    if r["sin_probar_post"]:
        n.append(f"{r['sin_probar_post']} dato(s) de formularios sin probar (marca «probar formularios»).")
    if r["omitidas"]:
        n.append("No se tocaron, por si borran, cobran o envían: " + ", ".join(r["omitidas"][:8]) + ".")
    if r["corte"]:
        n.append(f"Quedó a medias: {r['corte']} ({r['entradas_probadas']} de {r['entradas']} entradas).")
    n.append("No reemplaza a una revisión profesional: no juzga permisos entre usuarios ni la lógica del negocio.")
    return n


def informe(r: dict, titulo: str) -> str:
    t = [f"# Prueba de seguridad: {titulo}", "", f"**{cabeza(r)}**", "",
         f"{r['fecha']} · {r['paginas']} página(s) · {r['entradas_probadas']} entrada(s) · {r['peticiones']} "
         f"petición(es) · {r['segundos']} s · en una copia, sin internet y sin modelo", ""]
    for nombre, lista in (("Demostradas", confirmadas(r)),
                          ("Por revisar (hay una señal, no una prueba)",
                           [h for h in r["hallazgos"] if h["estado"] != "confirmada"])):
        if lista:
            t += [f"## {nombre}", ""]
        for h in lista[:60]:
            t += [f"### [{h['severidad']}] {h['titulo']}", f"- Dónde: `{h['donde']}`", f"- Prueba: {h['prueba']}",
                  f"- Qué puede pasar: {h['por_que']}", f"- Arreglo: {h['arreglo']}"]
            t += [f"- Para repetirla: `{h['repetir']}`"] if h["repetir"] else []
            t.append("")
    return "\n".join(t + ["## Lo que no se probó", ""] + [f"- {x}" for x in limites(r)])


def encargo(r: dict) -> str:
    """El pedido de arreglo para el ejecutor: solo lo demostrado."""
    lista = confirmadas(r)
    if not lista:
        return ""
    t = ["Corrige estas fallas de seguridad, demostradas por la prueba de Neutron. No cambies lo que la app hace para "
         "un uso normal y agrega una prueba automática por cada una.", ""]
    for i, h in enumerate(lista[:12], 1):
        t += [f"{i}. {h['titulo']} — {h['donde']}", f"   Prueba: {h['prueba']}", f"   Para repetirla: {h['repetir']}",
              f"   Arreglo esperado: {h['arreglo']}"]
    return "\n".join(t + ["", "Criterio: al repetir cada petición ya no pasa lo que dice su prueba."])
