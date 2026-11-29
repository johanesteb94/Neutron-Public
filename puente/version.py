"""Qué código corre cada pieza de Neutron, y cómo poner la app al día.

El MCP (lo lanza Claude Code) y la app de escritorio (Neutron-app.bat) corren el código con el
que arrancaron: si llegan cambios nuevos por git y no se reinician, siguen corriendo código viejo
sin que nadie lo note. Aquí se compara el commit de cada uno contra HEAD, se dice en palabras
simples y `reiniciar_app` deja la app de escritorio corriendo lo más nuevo.
"""

import json
import os
import subprocess
import time
from datetime import datetime

import httpx
import psutil

from . import procesos, registro
from .config import CONFIG, DATOS, RAIZ


def _git(*args: str) -> subprocess.CompletedProcess:
    return procesos.correr(["git", "-C", str(RAIZ), *args],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")


def _commit_actual() -> str:
    """El commit que hay ahora en disco (HEAD), o '' si git no responde."""
    try:
        r = _git("rev-parse", "--short", "HEAD")
        return (r.stdout or "").strip() if r.returncode == 0 else ""
    except Exception:
        return ""


COMMIT_AL_ARRANCAR = _commit_actual()  # el de ESTE proceso (el MCP) al importar
HORA_AL_ARRANCAR = datetime.now().strftime("%H:%M")


def _nuevos_desde(commit: str) -> dict:
    """Cuántos commits hay entre `commit` y HEAD, y hasta 5 de sus títulos."""
    if not commit:
        return {"nuevos": 0, "titulos": []}
    try:
        r = _git("log", "--oneline", f"{commit}..HEAD")
        if r.returncode != 0:
            return {"nuevos": 0, "titulos": []}
        lineas = [l for l in (r.stdout or "").splitlines() if l.strip()]
    except Exception:
        return {"nuevos": 0, "titulos": []}
    return {"nuevos": len(lineas), "titulos": lineas[:5]}


def _pieza(commit: str, **extra) -> dict:
    return {"commit": commit, **_nuevos_desde(commit), **extra}


def anotar_app() -> None:
    """Deja en datos/app_version.json con qué commit, pid y hora arrancó la app de escritorio.
    La llama `puente.arranque.preparar` al abrir Neutron-app.bat; no debe tumbar el arranque."""
    DATOS.mkdir(parents=True, exist_ok=True)
    (DATOS / "app_version.json").write_text(
        json.dumps({"commit": _commit_actual(), "pid": os.getpid(),
                    "inicio": datetime.now().strftime("%H:%M")}, ensure_ascii=False),
        encoding="utf-8")


def _estado_app() -> dict | None:
    """Lo que corre la app de escritorio, según lo que anotó al arrancar. Si el pid anotado ya no
    existe, se dice (el json queda de un arranque viejo)."""
    archivo = DATOS / "app_version.json"
    if not archivo.exists():
        return None
    try:
        datos = json.loads(archivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    pid = datos.get("pid")
    vivo = bool(pid is not None and psutil.pid_exists(pid))
    if not vivo:
        return {"commit": datos.get("commit", ""), "pid": pid, "vivo": False,
                "inicio": datos.get("inicio", ""), "nuevos": 0, "titulos": []}
    return {"commit": datos.get("commit", ""), "pid": pid, "vivo": True,
            "inicio": datos.get("inicio", ""), **_nuevos_desde(datos.get("commit", ""))}


def estado() -> dict:
    """El commit en disco ahora, el de este proceso (el MCP) y el de la app (solo si su pid sigue
    vivo). Para cada uno, cuántos commits nuevos hay hasta HEAD y hasta 5 títulos."""
    return {
        "disco": _pieza(_commit_actual()),
        "mcp": _pieza(COMMIT_AL_ARRANCAR, hora=HORA_AL_ARRANCAR),
        "app": _estado_app(),
    }


def texto(e: dict) -> str:
    """El estado en palabras simples: qué corre código viejo y cómo arreglarlo."""
    lineas = []
    mcp = e.get("mcp") or {}
    if mcp.get("nuevos"):
        lineas.append(f"Este MCP corre el código de las {mcp.get('hora', '?')}: hay {mcp['nuevos']} "
                      "cambios nuevos → en Claude Code usa /mcp o abre una sesión nueva.")
    app = e.get("app")
    if app:
        if not app.get("vivo"):
            lineas.append("La app no está corriendo (el proceso anotado ya no existe): ábrela con "
                          "Neutron-app.bat.")
        elif app.get("nuevos"):
            lineas.append(f"La app corre el código de las {app.get('inicio', '?')}: hay {app['nuevos']} "
                          "cambios nuevos → reiníciala con reiniciar_app.")
    return "\n".join(lineas) if lineas else "todo al día"


def _tareas_activas() -> list[dict]:
    """Tareas en curso o en cola: no se reinicia la app mientras algo está a medias."""
    con = registro.conectar()
    try:
        activas = [t for t in registro.tareas(con, limite=200)
                   if t.get("estado") in ("en_curso", "en_cola")]
        # Una tarea «por revisar» puede seguir corriendo su verificación completa (5-10 min): cortarla
        # a la mitad es justo lo que causó el #80. La corre el trabajador de la app.
        from . import laboratorio
        vistas = {t["id"] for t in activas}
        for t in registro.tareas(con, limite=50):
            if t["id"] not in vistas and laboratorio.verificacion_en_curso(t["id"], con):
                activas.append(t)
        return activas
    finally:
        con.close()


def _procesos_app() -> list:
    """Los `cmd.exe` cuya línea de comandos menciona Neutron-app.bat (el árbol de la app)."""
    encontrados = []
    for p in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            nombre = (p.info.get("name") or "").lower()
            linea = " ".join(p.info.get("cmdline") or [])
            if nombre == "cmd.exe" and "Neutron-app.bat" in linea:
                encontrados.append(p)
        except psutil.Error:
            continue
    return encontrados


def _dentro_de(procesos_app: list) -> bool:
    """¿Este mismo proceso cuelga de alguno de esos árboles?"""
    yo = os.getpid()
    for p in procesos_app:
        try:
            if yo == p.pid or any(h.pid == yo for h in p.children(recursive=True)):
                return True
        except psutil.Error:
            continue
    return False


def _terminar_arbol(proc) -> None:
    """Mata a `proc` y a sus hijos (recursivo), sin que un fallo detenga al resto."""
    try:
        hijos = proc.children(recursive=True)
    except psutil.Error:
        hijos = []
    for hijo in hijos:
        try:
            hijo.kill()
        except psutil.Error:
            pass
    try:
        proc.kill()
    except psutil.Error:
        pass


def _esperar_panel(segundos: int = 60) -> bool:
    """True cuando el panel vuelve a responder en el puerto de siempre."""
    puerto = CONFIG["panel"]["puerto"]
    url = f"http://127.0.0.1:{puerto}/api/encuentro/estado"
    cabeceras = {"X-Orq": "1", "Origin": f"http://127.0.0.1:{puerto}"}
    tope = time.monotonic() + segundos
    while time.monotonic() < tope:
        try:
            if httpx.get(url, headers=cabeceras, timeout=3).status_code < 500:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return False


def reiniciar_app(forzar: bool = False) -> str:
    """Reinicia la app de escritorio (Neutron-app.bat) para que corra el código más nuevo.

    Se niega si hay tareas en curso o en cola, salvo `forzar=True`. Mata el árbol de procesos de la
    app (hijos incluidos), espera 3 s, la relanza y espera hasta 60 s a que el panel responda.
    Devuelve qué pasó."""
    activas = _tareas_activas()
    if activas and not forzar:
        n = len(activas)
        return (f"No reinicio la app: hay {n} {'tarea' if n == 1 else 'tareas'} en curso o en cola. "
                "Termínalas antes, o reinicia con forzar=True si sabes lo que haces.")

    procesos_app = _procesos_app()
    if _dentro_de(procesos_app):
        # El MCP de OpenCode vive dentro del árbol de la app (la app lanza OpenCode): matarlo antes de
        # relanzar dejaría la app apagada y sin quien la vuelva a abrir.
        return ("No puedo reiniciar la app desde aquí: este proceso es parte de ella (OpenCode corre "
                "dentro de la app). Ciérrala y ábrela con Neutron-app.bat, o pídeselo a Claude.")
    for p in procesos_app:
        _terminar_arbol(p)
    if procesos_app:
        time.sleep(3)

    subprocess.Popen(["cmd", "/c", "start", "", str(RAIZ / "Neutron-app.bat")],
                     cwd=RAIZ,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)

    if not _esperar_panel():
        return "Reinicié la app, pero el panel no respondió en 60 s: ábrela a mano con Neutron-app.bat."
    n = len(procesos_app)
    return f"App reiniciada ({n} {'proceso' if n == 1 else 'procesos'} terminado): el panel ya responde."
