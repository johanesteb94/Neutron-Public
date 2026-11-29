"""La sala de «Probar» (Neutron v2, DISENO_NEUTRON_V2.md §5.6): levantar un
proyecto recién creado y dejarlo ver funcionando.

Busca cómo arrancar el proyecto, en este orden:

1. ``neutron.yaml`` del proyecto (lo de siempre), según su tipo:
   - ``estatico``: sirve la carpeta en un puerto libre de ``127.0.0.1`` con un
     servidor HTTP propio, solo para leer, en un hilo daemon. No sirve nada fuera
     de esa carpeta, manda ``Cache-Control: no-store`` y no escribe en la consola.
   - ``comando``: corre el comando en la jaula de Neutron (puente/jaula.py: Job
     Object y entorno sin llaves ni internet), con ``cwd`` en la carpeta y un
     tiempo máximo. Si empieza por «python», lo cambia por el python del ``.venv``
     de la carpeta (si existe) o por ``sys.executable``.
2. El perfil del proyecto («probar» + «salud»): lanza el comando en la jaula, en
   segundo plano, y espera a que la «salud» responda (hasta 30 s).
3. Los artefactos HTML de la tarea: sirve en estático la carpeta del primero.
4. Si no hay nada: ``sin_arranque`` (no es un error).

Esto es solo el motor: las pantallas (la ventana, los botones) van aparte.
"""

import csv
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import yaml

from . import jaula
from . import procesos

TIEMPO_MAX_S = 120
SALIDA_MAX = 4000   # últimos caracteres de la salida que se guardan
VISTA_MAX = 4000    # primeros caracteres de la vista de un archivo de texto
FILAS_CSV = 50      # primeras filas de la vista de un .csv
SALUD_ESPERA_S = 30  # cuánto se espera a que la «salud» del perfil responda

_candado = threading.Lock()
_registro: dict[str, dict] = {}   # id -> sala (la parte pública, más "_server"/"_hilo")
_siguiente = 0


class _Manejador(SimpleHTTPRequestHandler):
    """Sirve solo la carpeta que se le da, sin log en la consola y sin caché."""

    def __init__(self, *args, directory=None, **kw):
        super().__init__(*args, directory=directory, **kw)

    def log_message(self, *args):  # silencio: no escribir en la consola
        return

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def _nuevo_id() -> str:
    global _siguiente
    with _candado:
        _siguiente += 1
        return f"sala-{_siguiente}"


def _publico(sala: dict) -> dict:
    """La sala sin las llaves internas (_server, _hilo)."""
    return {k: v for k, v in sala.items() if not k.startswith("_")}


def _arranque_de_yaml(carpeta: Path) -> dict | None:
    """El «arranque» del neutron.yaml del proyecto. None si no hay neutron.yaml; un ValueError
    en español si lo hay pero no dice cómo arrancar (eso sí es un error de configuración)."""
    yaml_path = carpeta / "neutron.yaml"
    if not yaml_path.is_file():
        return None
    cfg = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
    arranque = cfg.get("arranque")
    if not isinstance(arranque, dict) or not arranque.get("tipo"):
        raise ValueError(f"El neutron.yaml de {carpeta} no dice cómo arrancar (falta «arranque.tipo»).")
    return arranque


def _con_python(comando: str, carpeta: Path) -> str:
    """«python» al principio pasa a ser el python del .venv de la carpeta o sys.executable."""
    if not (comando == "python" or comando.startswith("python ") or comando.startswith("python\t")):
        return comando
    venv = carpeta / ".venv" / "Scripts" / "python.exe"
    py = str(venv) if venv.exists() else sys.executable
    return f'"{py}"' + comando[len("python"):]


def _levantar_estatico(carpeta: Path, arranque: dict) -> dict:
    directorio = (carpeta / arranque.get("carpeta", ".")).resolve()
    inicio = arranque.get("inicio", "index.html")
    servidor = ThreadingHTTPServer(("127.0.0.1", 0),
                                   lambda *a, **k: _Manejador(*a, directory=str(directorio), **k))
    puerto = servidor.server_address[1]
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True, name=f"probar-{puerto}")
    hilo.start()
    return {"tipo": "estatico", "url": f"http://127.0.0.1:{puerto}/{inicio}", "puerto": puerto,
            "estado": "corriendo", "carpeta": str(carpeta), "_server": servidor, "_hilo": hilo}


def _correr_sin_jaula(comando: str, carpeta: Path, env: dict, tiempo_max_s: int) -> dict:
    """Respaldo si no se pudo crear el Job Object: igual sin llaves ni red, y con tope de tiempo."""
    p = procesos.lanzar(comando, shell=True, cwd=str(carpeta), env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        salida, _ = p.communicate(timeout=tiempo_max_s)
        codigo = p.returncode
    except subprocess.TimeoutExpired:
        p.kill()
        salida, _ = p.communicate()
        codigo = p.returncode
    return {"codigo": codigo, "salida": salida}


def _correr_en_jaula(comando: str, carpeta: Path, sid: str) -> dict:
    env = jaula.entorno(sid, red=False)
    try:
        caja = jaula.Jaula()
        r = caja.correr(comando, cwd=str(carpeta), env=env, tiempo_max_s=TIEMPO_MAX_S)
    except OSError:
        r = _correr_sin_jaula(comando, carpeta, env, TIEMPO_MAX_S)
    jaula.limpiar(sid)
    return r


def _archivo_salida(carpeta: Path, arranque: dict) -> str | None:
    rel = arranque.get("salida")
    if not rel:
        return None
    destino = carpeta / str(rel)
    return str(destino) if destino.is_file() else None


def _vista(archivo: str | None):
    """Primeras filas (si es .csv) o primeros caracteres (si es texto) del archivo de salida."""
    if not archivo:
        return None
    ruta = Path(archivo)
    if ruta.suffix.lower() == ".csv":
        try:
            with ruta.open("r", encoding="utf-8", newline="") as f:
                return list(csv.reader(f))[:FILAS_CSV]
        except OSError:
            return None
    try:
        return ruta.read_text(encoding="utf-8", errors="replace")[:VISTA_MAX]
    except OSError:
        return None


def _levantar_comando(carpeta: Path, arranque: dict, sid: str) -> dict:
    comando = str(arranque.get("comando") or "").strip()
    if not comando:
        raise ValueError(f"El arranque de {carpeta} es «comando» pero no trae el comando a correr.")
    comando = _con_python(comando, carpeta)
    r = _correr_en_jaula(comando, carpeta, sid)
    codigo = r["codigo"]
    archivo = _archivo_salida(carpeta, arranque)
    return {"tipo": "comando", "estado": "terminado" if codigo == 0 else "fallo", "codigo": codigo,
            "salida": r["salida"][-SALIDA_MAX:], "archivo_salida": archivo, "vista": _vista(archivo),
            "carpeta": str(carpeta)}


def _lanzar_fondo(comando: str, carpeta: Path, sid: str) -> tuple:
    """Lanza el comando del perfil en la jaula, en segundo plano. Devuelve (jaula, proceso)."""
    env = jaula.entorno(sid, red=False)
    try:
        caja = jaula.Jaula()
        p = caja.lanzar(comando, cwd=str(carpeta), env=env, stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                        creationflags=subprocess.CREATE_NO_WINDOW)
        return caja, p
    except OSError:  # sin jaula, pero igual sin llaves y escribiendo en su carpeta
        p = procesos.lanzar(comando, shell=True, cwd=str(carpeta), env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        return None, p


def _matar_proceso(p: subprocess.Popen) -> None:
    """Sin jaula, kill() solo mata al cmd: taskkill se lleva el árbol entero."""
    try:
        procesos.correr(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    except OSError:
        try:
            p.kill()
        except OSError:
            pass


def _esperar_salud(url: str) -> bool:
    """¿La url responde 200? Hasta SALUD_ESPERA_S, consultando cada segundo."""
    inicio = time.time()
    while True:
        try:
            if httpx.get(url, timeout=1, follow_redirects=True).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        if time.time() - inicio >= SALUD_ESPERA_S:
            return False
        time.sleep(1)


def _levantar_perfil(carpeta: Path, perfil: dict, sid: str) -> dict:
    """El «probar» (comando) y la «salud» (url) del perfil: lanza en la jaula, espera la salud."""
    comando = (perfil.get("probar") or "").strip()
    salud = (perfil.get("salud") or "").strip()
    from .publicar_carpeta import en_carpeta  # «iniciar.bat» con su ruta completa (cmd no busca en la carpeta)
    comando = _con_python(en_carpeta(comando, carpeta), carpeta)
    caja, p = _lanzar_fondo(comando, carpeta, sid)
    estado = "corriendo" if (not salud or _esperar_salud(salud)) else "sin_respuesta"
    sala = {"tipo": "perfil", "url": salud or None, "estado": estado, "carpeta": str(carpeta),
            "_jaula": caja, "_proceso": p}
    if estado == "sin_respuesta":
        sala["motivo"] = f"{salud} no respondió en {SALUD_ESPERA_S} s."
    return sala


def _primer_html(artefactos) -> Path | None:
    """El primer artefacto HTML, resuelto a su archivo. None si no hay."""
    for a in artefactos or []:
        if a.get("tipo") != "html":
            continue
        p = a.get("archivo") or a.get("ruta")
        if not p:
            continue
        p = Path(p)
        if p.is_file():
            return p
    return None


def _levantar_artefacto(html: Path, carpeta: Path) -> dict:
    """Sirve en estático la carpeta del primer artefacto HTML y devuelve su url."""
    directorio = html.parent.resolve()
    servidor = ThreadingHTTPServer(("127.0.0.1", 0),
                                   lambda *a, **k: _Manejador(*a, directory=str(directorio), **k))
    puerto = servidor.server_address[1]
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True, name=f"probar-{puerto}")
    hilo.start()
    return {"tipo": "estatico", "url": f"http://127.0.0.1:{puerto}/{html.name}", "puerto": puerto,
            "estado": "corriendo", "carpeta": str(carpeta), "_server": servidor, "_hilo": hilo}


def levantar(carpeta, perfil=None, artefactos=None) -> dict:
    """Levanta el proyecto de `carpeta`, en este orden: neutron.yaml, el perfil («probar» +
    «salud»), los artefactos HTML de la tarea, o ``sin_arranque`` si no hay nada."""
    carpeta = Path(carpeta).resolve()
    sid = _nuevo_id()
    arranque = _arranque_de_yaml(carpeta)
    if arranque is not None:
        tipo = arranque.get("tipo")
        if tipo == "estatico":
            sala = _levantar_estatico(carpeta, arranque)
        elif tipo == "comando":
            sala = _levantar_comando(carpeta, arranque, sid)
        else:
            raise ValueError(f"El arranque de {carpeta} es de tipo {tipo!r}, que no sé levantar. "
                             "Los tipos que sé levantar son «estatico» y «comando».")
    elif perfil and (perfil.get("probar") or "").strip():
        sala = _levantar_perfil(carpeta, perfil, sid)
    else:
        html = _primer_html(artefactos)
        if html is not None:
            sala = _levantar_artefacto(html, carpeta)
        else:
            sala = {"tipo": "sin_arranque", "estado": "sin_arranque",
                    "motivo": "Neutron aún no sabe cómo arrancar este proyecto."}
    sala["id"] = sid
    with _candado:
        _registro[sid] = sala
    return _publico(sala)


def detener(sid: str) -> bool:
    """Para la sala: el servidor estático (shutdown y server_close) o el proceso del perfil
    (mata el árbol entero). Para un comando ya terminado, True."""
    with _candado:
        sala = _registro.get(sid)
    if sala is None:
        return False
    servidor = sala.pop("_server", None)
    sala.pop("_hilo", None)
    caja = sala.pop("_jaula", None)
    proceso = sala.pop("_proceso", None)
    if servidor is not None:
        try:
            servidor.shutdown()
        except Exception:
            pass
        servidor.server_close()
        sala["estado"] = "detenido"
    if caja is not None:
        try:
            caja.matar()
        except Exception:
            pass
        caja.cerrar()  # con «matar al cerrar», no queda nada vivo
        jaula.limpiar(sid)
        sala["estado"] = "detenido"
    elif proceso is not None:
        _matar_proceso(proceso)
        jaula.limpiar(sid)
        sala["estado"] = "detenido"
    return True


def estado(sid: str) -> dict:
    with _candado:
        sala = _registro.get(sid)
    if sala is None:
        raise ValueError(f"No hay ninguna sala con el id {sid!r}.")
    return _publico(sala)


def listar() -> list[dict]:
    with _candado:
        salas = list(_registro.values())
    return [_publico(s) for s in salas]


def comprobar_carga(url: str, espera: str = "", tiempo_s: int = 5) -> dict:
    """GET con httpx. Pasa si responde 200 y, con espera «#algo», el HTML trae id="algo"."""
    try:
        r = httpx.get(url, timeout=tiempo_s, follow_redirects=True)
        codigo = r.status_code
    except httpx.HTTPError as e:
        return {"ok": False, "codigo": 0, "motivo": f"no respondió: {e}"}
    if codigo != 200:
        return {"ok": False, "codigo": codigo, "motivo": f"respondió {codigo}, se esperaba 200"}
    if espera.startswith("#"):
        ident = espera[1:]
        html = r.text
        if f'id="{ident}"' not in html and f"id='{ident}'" not in html:
            return {"ok": False, "codigo": codigo, "motivo": f"cargó (200) pero no trae id=\"{ident}\""}
    return {"ok": True, "codigo": codigo, "motivo": "cargó correctamente"}


def errores_de_consola(texto: str) -> list[str]:
    """De la salida de Edge/Chromium saca los mensajes de consola que son error:
    líneas de consola («CONSOLE(» o «CONSOLE:») que además traen «Uncaught», «Error»
    o «Failed to load resource». Sin duplicados y como mucho 5; [] si no hay.

    Ojo: el registro de Edge pone «INFO» tanto a console.log como a console.error, así
    que un console.error sin la palabra clave no se distingue; lo que sí se detecta son
    las excepciones no capturadas y los recursos que no cargan, que es lo que rompe la
    página."""
    marcadores = ("Uncaught", "Error", "Failed to load resource")
    errores: list[str] = []
    vistos: set[str] = set()
    for linea in (texto or "").splitlines():
        if "CONSOLE(" not in linea and ":CONSOLE:" not in linea:
            continue
        if not any(m in linea for m in marcadores):
            continue
        limpia = linea.strip()
        if limpia in vistos:
            continue
        vistos.add(limpia)
        errores.append(limpia)
        if len(errores) >= 5:
            break
    return errores


def _encontrar_edge() -> str | None:
    """La ruta de msedge.exe, buscando en Program Files y en el PATH. None si no está."""
    raices = [
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramFiles", r"C:\Program Files"),
    ]
    for raiz in raices:
        candidato = Path(raiz) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
        if candidato.is_file():
            return str(candidato)
    return shutil.which("msedge.exe") or shutil.which("msedge")


def comprobar_consola(url: str, tiempo_s: int = 20) -> dict:
    """Lanza el Edge del sistema en modo headless y saca de su salida los errores de
    consola. Devuelve {ok, motivo, errores}. Nunca lanza una excepción: si no hay
    navegador o no se puede lanzar, ok=False con un motivo claro."""
    edge = _encontrar_edge()
    if edge is None:
        return {"ok": False, "motivo": "no se pudo abrir un navegador para mirar la consola",
                "errores": []}
    comando = [edge, "--headless=new", "--disable-gpu", "--enable-logging=stderr", "--v=1",
               "--virtual-time-budget=6000", "--dump-dom", url]
    try:
        r = procesos.correr(comando, capture_output=True, text=True, timeout=tiempo_s,
                           encoding="utf-8", errors="replace")
    except (subprocess.TimeoutExpired, OSError):
        return {"ok": False, "motivo": "no se pudo abrir un navegador para mirar la consola",
                "errores": []}
    errores = errores_de_consola((r.stdout or "") + "\n" + (r.stderr or ""))
    if errores:
        return {"ok": False, "motivo": "la consola mostró errores", "errores": errores}
    # Edge puede salir al instante sin abrir nada (medido el 2026-10-30): sin la página en --dump-dom, no miró la consola.
    if not (r.stdout or "").strip():
        return {"ok": False, "motivo": "no se pudo abrir un navegador para mirar la consola", "errores": []}
    return {"ok": True, "motivo": "cargó sin errores de consola", "errores": []}


def comprobar_navegador(url: str, espera: str = "", sin_errores_consola: bool = False,
                        tiempo_s: int = 20) -> dict:
    """Comprueba que una url carga (comprobar_carga) y, si se pide, que la consola del
    navegador esté limpia (comprobar_consola). Devuelve {estado, salida}: «paso»,
    «fallo» o «no_comprobado»."""
    carga = comprobar_carga(url, espera, tiempo_s=tiempo_s)
    if not carga["ok"]:
        return {"estado": "fallo", "salida": carga["motivo"]}
    if not sin_errores_consola:
        return {"estado": "paso", "salida": "cargó correctamente"}
    consola = comprobar_consola(url, tiempo_s=tiempo_s)
    if not consola["ok"]:
        if consola.get("errores"):
            return {"estado": "fallo", "salida": "la consola mostró errores: " + "; ".join(consola["errores"])}
        return {"estado": "no_comprobado", "salida": consola["motivo"]}
    return {"estado": "paso", "salida": "cargó y la consola está limpia"}
