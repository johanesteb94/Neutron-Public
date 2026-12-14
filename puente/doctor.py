"""Doctor: revisa que Neutron pueda trabajar en este equipo y dice cómo arreglar lo que falla.

Cada revisión es independiente y devuelve {area, nombre, estado, detalle, arreglo, accion}:
estado ok | aviso | error; accion, si hay un arreglo automático (botón en el panel).
Las revisiones son locales y rápidas; probar las llaves de las APIs sale a internet
(solo lista modelos: no gasta tokens) y por eso va aparte, cuando se pide.

El informe para compartir no lleva secretos: ni llaves ni contraseñas, y la carpeta
del usuario se escribe %USERPROFILE%.

  .venv\\Scripts\\python.exe -m puente.doctor            (informe en la terminal)
  .venv\\Scripts\\python.exe -m puente.doctor --llaves
"""

import json
import os
import platform
import shutil
import subprocess
import sys
import threading
from importlib import metadata
from pathlib import Path

import httpx

from . import aislamiento, catalogo, opencode, registro
from . import gasto as gasto_mod
from . import llaves as llaves_mod
from .config import CONFIG, DATOS, RAIZ, WORKTREES
from . import procesos

ESTADOS = ("ok", "aviso", "error")
LLAVES = [(v, p, para, prueba, oblig) for v, p, para, _, prueba, oblig in llaves_mod.LLAVES]


def _r(area, nombre, estado, detalle, arreglo="", accion=None) -> dict:
    return {"area": area, "nombre": nombre, "estado": estado, "detalle": detalle, "arreglo": arreglo, "accion": accion}


def _salida(*cmd, tiempo=10) -> str | None:
    try:
        r = procesos.correr(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=tiempo,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return (r.stdout or r.stderr).strip() if r.returncode == 0 else None


# ---- Revisiones -----------------------------------------------------------------

def python() -> list[dict]:
    faltan, versiones = [], []
    for paquete in ("mcp", "fastapi", "uvicorn", "httpx", "psutil", "pyyaml"):
        try:
            versiones.append(f"{paquete} {metadata.version(paquete)}")
        except metadata.PackageNotFoundError:
            faltan.append(paquete)
    # La ventana nativa es opcional: sin pywebview, Neutron-app.bat cae al navegador.
    ventana = []
    try:
        versiones.append(f"pywebview {metadata.version('pywebview')}")
    except metadata.PackageNotFoundError:
        ventana = [_r("Equipo", "Ventana de app", "aviso", "falta pywebview: Neutron-app.bat usará el navegador",
                      "Correr la reparación del entorno.", "setup")]
    v = sys.version_info
    res = [_r("Equipo", "Python", "ok" if v >= (3, 12) else "aviso", f"{platform.python_version()} · {sys.executable}",
              "" if v >= (3, 12) else "Neutron está probado con Python 3.12.")]
    res.append(_r("Equipo", "Dependencias", "error" if faltan else "ok",
                  f"faltan: {', '.join(faltan)}" if faltan else ", ".join(versiones),
                  "Correr la reparación del entorno." if faltan else "", "setup" if faltan else None))
    # uv arma los entornos de Python (tareas, voz, sonido, grafo). La app instalada lo trae en herramientas\uv.
    uv = shutil.which("uv")
    res.append(_r("Equipo", "uv (entornos de Python)", "ok" if uv else "aviso", uv or "no está",
                  "" if uv else "Reinstala Neutron con el instalador más reciente (trae uv) o «winget install astral-sh.uv»."))
    return res + ventana


def paquetes_repetidos(carpetas=None) -> dict[str, list[str]]:
    """Paquetes instalados en dos o más versiones (dos carpetas *.dist-info con el mismo nombre).

    Mira solo carpetas que existan y terminen en "site-packages" (o las que reciba en `carpetas`,
    lista de Path). Del nombre de cada carpeta `<nombre>-<version>.dist-info` saca el nombre
    normalizado (minúsculas y "_" → "-") y devuelve solo los nombres con 2 o más versiones
    distintas: {"pydantic": ["2.11.1", "2.12.0"]}, con las versiones ordenadas como texto.
    """
    filas = [Path(p) for p in sys.path if p] if carpetas is None else carpetas
    por_nombre: dict[str, set[str]] = {}
    for carpeta in filas:
        if not carpeta.is_dir():
            continue
        if carpetas is None and not carpeta.name.lower().endswith("site-packages"):
            continue
        for dist in carpeta.glob("*.dist-info"):
            nombre_version = dist.name[: -len(".dist-info")]
            if "-" not in nombre_version:
                continue
            nombre, version = nombre_version.rsplit("-", 1)
            por_nombre.setdefault(nombre.lower().replace("_", "-"), set()).add(version)
    return {nombre: sorted(versiones) for nombre, versiones in por_nombre.items() if len(versiones) >= 2}


def repetidos() -> list[dict]:
    paquetes = paquetes_repetidos()
    if not paquetes:
        return [_r("Equipo", "Paquetes repetidos", "ok", "ninguno", "")]
    detalle = ", ".join(f"{nombre} ({', '.join(versiones)})" for nombre, versiones in paquetes.items())
    return [_r("Equipo", "Paquetes repetidos", "aviso", detalle,
               "Desinstalar las versiones viejas: pip uninstall y volver a instalar la más nueva. "
               "Rompen las copias de trabajo de las tareas.")]


def herramientas() -> list[dict]:
    git = _salida("git", "--version")
    node = _salida("node", "--version") if shutil.which("node") else None
    return [
        _r("Equipo", "Git", "ok" if git else "error", git or "no está instalado",
           "" if git else "Instálalo desde git-scm.com: sin git no hay worktrees ni forma de deshacer."),
        _r("Equipo", "Node.js", "ok" if node else "aviso", node or "no está instalado",
           "" if node else "Solo hace falta para instalar o actualizar OpenCode (nodejs.org, versión LTS)."),
    ]


def servicio_opencode() -> list[dict]:
    exe = opencode.ejecutable()
    if not exe:
        return [_r("Ejecutores", "OpenCode", "error", "no está instalado",
                   "Correr la reparación del entorno (instala OpenCode con npm; necesita Node.js).", "setup")]
    version = _salida(exe, "--version", tiempo=15) or "¿?"
    d = opencode.diagnostico()
    return [_r("Ejecutores", "OpenCode", "ok" if d["ok"] else "error",
               f"{version} · {d['url']} · {'responde' if d['ok'] else d['motivo']}",
               "" if d["ok"] else "Reiniciarlo. Si sigue igual, el detalle está en datos\\opencode.log.",
               None if d["ok"] else "reiniciar_opencode")] + ([] if opencode.hay_v2() else [
        _r("Ejecutores", "OpenCode 2 (modelos gratis)", "aviso", "no está la app de escritorio de OpenCode 2",
           "Los modelos gratis de OpenCode solo responden con OpenCode 2: instala la app desde opencode.ai "
           "y reinicia Neutron. Mientras tanto, la escalera empieza en NVIDIA.", None)])


def llaves(probar: bool = False) -> list[dict]:
    res = []
    for var, proveedor, para, url, obligatoria in LLAVES:
        valor = os.environ.get(var, "").strip()
        if not valor:
            res.append(_r("Llaves", proveedor, "error" if obligatoria else "aviso", f"falta {var}",
                          f"Sin ella no se puede {para}." + ("" if obligatoria else
                                                             " Es opcional: ponla arriba, en «Tus llaves».")))
            continue
        if not (probar and url):
            res.append(_r("Llaves", proveedor, "ok", f"{var} presente" + (" (sin probar)" if url else ""), ""))
            continue
        try:
            codigo = httpx.get(url, headers={"Authorization": f"Bearer {valor}"}, timeout=10).status_code
        except httpx.HTTPError as e:
            res.append(_r("Llaves", proveedor, "aviso", f"no se pudo probar: {type(e).__name__}", "¿Hay internet?"))
            continue
        bien = codigo == 200
        res.append(_r("Llaves", proveedor, "ok" if bien else "error",
                      f"{var}: " + ("válida" if bien else f"rechazada (HTTP {codigo})"),
                      "" if bien else f"Revisa o renueva la llave de {proveedor} en .env."))
    return res


def modelos_necesarios() -> dict[str, list[str]]:
    """Los modelos locales que usa Neutron según la config, con para qué. Un equipo nuevo (2026-11-11: el personal de
    el dueño, que solo recibe el instalador) no los trae: Ollama no viaja."""
    o, usos = CONFIG.get("ollama") or {}, {}
    for modelo, uso in ((o.get("modelo_lector"), "vigilantes y paquete por significado"),
                        (o.get("modelo_vectores"), "búsqueda por significado"),
                        ((CONFIG.get("lecciones") or {}).get("modelo"), "lecciones"),
                        ((CONFIG.get("encargos") or {}).get("modelo") or (CONFIG.get("lecciones") or {}).get("modelo"),
                         "encargos que se arman solos")):
        if modelo and not str(modelo).startswith("colibri/"):
            usos.setdefault(_con_etiqueta(modelo), []).append(uso)
    return usos


def _con_etiqueta(modelo: str) -> str:
    return modelo if ":" in modelo else f"{modelo}:latest"


_descarga = {"modelos": [], "hechos": [], "error": "", "activa": False}


def ollama() -> list[dict]:
    try:
        modelos = [m["name"] for m in httpx.get(f"{CONFIG['ollama']['url']}/api/tags", timeout=2).json()["models"]]
    except (httpx.HTTPError, ValueError, KeyError):
        return [_r("Ejecutores", "Ollama", "aviso", "no responde",
                   "Instálalo desde ollama.com: vigilantes, lecciones y encargos lo usan (sin él se omiten, nada se rompe).")]
    res = [_r("Ejecutores", "Ollama", "ok", f"{len(modelos)} modelo(s)")]
    instalados = {_con_etiqueta(m) for m in modelos}
    faltan = {m: u for m, u in modelos_necesarios().items() if m not in instalados}
    if _descarga["activa"]:
        res.append(_r("Ejecutores", "Modelos locales", "aviso",
                      f"descargando: {', '.join(_descarga['modelos'])} (listos: {', '.join(_descarga['hechos']) or 'ninguno'})",
                      "Sigue en segundo plano; vuelve a revisar en unos minutos."))
    elif faltan:
        res.append(_r("Ejecutores", "Modelos locales", "aviso",
                      "faltan: " + "; ".join(f"{m} ({', '.join(u)})" for m, u in faltan.items())
                      + (f" · la última descarga falló: {_descarga['error']}" if _descarga["error"] else ""),
                      "Descárgalos una vez (unos GB, necesita internet).", "descargar_modelos"))
    else:
        res.append(_r("Ejecutores", "Modelos locales", "ok", "están los que usa Neutron: " + ", ".join(modelos_necesarios())))
    return res


def descargar_modelos() -> str:
    """`ollama pull` de los que faltan, en segundo plano (gemma4:e4b son 6,6 GB): el panel no se queda esperando."""
    if _descarga["activa"]:
        return f"Ya estoy descargando {', '.join(_descarga['modelos'])}."
    try:
        instalados = {_con_etiqueta(m["name"]) for m in
                      httpx.get(f"{CONFIG['ollama']['url']}/api/tags", timeout=5).json()["models"]}
    except (httpx.HTTPError, ValueError, KeyError):
        return "Ollama no responde: instálalo desde ollama.com y ábrelo."
    faltan = [m for m in modelos_necesarios() if m not in instalados]
    if not faltan:
        return "Ya están todos los modelos que usa Neutron."
    _descarga.update(modelos=faltan, hechos=[], error="", activa=True)

    def trabajo():
        try:
            for m in faltan:
                r = httpx.post(f"{CONFIG['ollama']['url']}/api/pull", json={"model": m, "stream": False},
                               timeout=httpx.Timeout(10, read=7200))
                if r.status_code >= 400 or (r.json() or {}).get("status") != "success":
                    raise RuntimeError(f"{m}: {r.text[:200]}")
                _descarga["hechos"].append(m)
        except Exception as e:  # noqa: BLE001 — se muestra en el Doctor
            _descarga["error"] = str(e)[:300]
        finally:
            _descarga["activa"] = False
    threading.Thread(target=trabajo, daemon=True, name="descargar-modelos").start()
    return f"Descargando {', '.join(faltan)} en segundo plano. Puedes seguir usando Neutron; el Doctor muestra el avance."


def dueno_ajeno(ruta) -> bool:
    """Git se niega a trabajar en una carpeta cuyo dueño es otro usuario («dubious ownership»).
    Pasó el 2026-10-26: al mover Neutron de carpeta, esta quedó a nombre de
    Administradores y git dejó de funcionar ahí (y con él los worktrees). El Doctor lo
    confundía con «no tiene commits»."""
    try:  # mensajes de git en inglés: en un Windows en español podrían venir traducidos
        r = procesos.correr(["git", "-C", str(ruta), "rev-parse", "--git-dir"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=10, creationflags=subprocess.CREATE_NO_WINDOW,
                           env={**os.environ, "LC_ALL": "C", "LANG": "C", "LANGUAGE": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return False
    return r.returncode != 0 and "dubious ownership" in r.stderr


def _remotos_locales() -> list[str]:
    """Los respaldos de Neutron que son carpetas de este equipo (p. ej. Respaldos\\orquestador.git):
    sin ellos en safe.directory, el push falla igual."""
    try:
        r = procesos.correr(["git", "-c", f"safe.directory={RAIZ.as_posix()}", "-C", str(RAIZ), "remote", "-v"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=10,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        return []
    urls = {linea.split()[1] for linea in r.stdout.splitlines() if len(linea.split()) >= 2}
    return [u for u in urls if Path(u).is_dir()]


def carpetas_ajenas() -> list[str]:
    rutas = [str(RAIZ)] + [p["ruta"] for p in catalogo.listar().values() if p["existe"]]
    repos = [r for r in dict.fromkeys(rutas) if (Path(r) / ".git").exists()] + _remotos_locales()
    return [r for r in dict.fromkeys(repos) if dueno_ajeno(r)]


def confiar_carpetas() -> list[str]:
    """Lo que hace Neutron.bat al arrancar en un equipo donde la carpeta llegó de otro (USB, disco
    movido): git confía en Neutron, sus proyectos y su respaldo, uno por uno (nunca «*»). Es
    configuración de git del usuario, no de Windows: no pide administrador. La alternativa más
    limpia es que la carpeta sea del usuario (copiarla con su cuenta, o tomar la propiedad como
    administrador); así se hizo en la oficina el 2026-10-26."""
    hechas = []
    for r in carpetas_ajenas():
        if procesos.correr(["git", "config", "--global", "--add", "safe.directory", Path(r).as_posix()],
                          capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0:
            hechas.append(r)
    return hechas


def reparar_worktrees() -> list[str]:
    """Si la carpeta llegó en una USB con otra letra (o se movió), los worktrees apuntan a la ruta
    vieja y git los da por perdidos. `git worktree repair` reescribe los enlaces en los dos sentidos.
    Solo toca los worktrees de Neutron cuyo enlace no va al .git de su repositorio: ya no existe, o
    existe pero es el de OTRA copia (2026-10-28: la carpeta llegó copiada desde la memoria, que en este
    equipo es E:, y el worktree dev seguía apuntando a E:; como E: existía, no se reparaba)."""
    if not WORKTREES.is_dir():
        return []
    repos = [RAIZ] + [Path(p["ruta"]) for p in catalogo.listar().values() if p["existe"]]
    reparados = []
    for d in WORKTREES.iterdir():
        enlace = d / ".git"
        if not enlace.is_file():
            continue
        repo = next((r for r in dict.fromkeys(repos) if (r / ".git" / "worktrees" / d.name).is_dir()), None)
        if repo is None:
            continue
        try:  # uno que falle no deja a los demás sin reparar (ni tumba el arranque)
            destino = enlace.read_text(encoding="utf-8", errors="replace").partition("gitdir:")[2].strip()
            propio = os.path.normcase(str((repo / ".git" / "worktrees" / d.name).resolve()))
            if destino and (not Path(destino).exists() or os.path.normcase(str(Path(destino).resolve())) != propio):
                if procesos.correr(["git", "-C", str(repo), "worktree", "repair", str(d)], capture_output=True,
                                  creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0:
                    reparados.append(d.name)
            sin_venv = (repo / ".venv").exists() and not (d / ".venv").exists()  # llegó copiado sin él
            if sin_venv or not aislamiento.venv_sano(d):  # o su .venv apunta al Python del otro equipo
                r = aislamiento.rehacer_entorno(str(repo), str(d))
                if r.get("modo") in ("fallo", "sin_uv"):  # antes se daba por rehecho aunque quedara vacío
                    raise RuntimeError(f"su .venv no se pudo rehacer: {r.get('detalle', '')}")
                reparados.append(f"{d.name} (.venv)")
        except (OSError, RuntimeError, subprocess.SubprocessError) as e:
            reparados.append(f"{d.name} (no se pudo: {str(e).splitlines()[0][:120]})")
    return reparados


def git_dueno() -> list[dict]:
    ajenas = carpetas_ajenas()
    if not ajenas:
        return []
    return [_r("Equipo", "Git: carpetas de otro dueño", "error",
               f"git no confía en {len(ajenas)} carpeta(s) porque su dueño es otro usuario (p. ej. Administradores "
               f"tras copiarlas): {', '.join(ajenas)}. Sin eso no hay worktrees ni commits.",
               "Marcarlas como seguras para tu usuario (git config --global --add safe.directory <carpeta>). "
               "Alternativa: tomar la propiedad de la carpeta en Windows.", "confiar_carpetas")]


def proyectos() -> list[dict]:
    res = []
    for nombre, p in catalogo.listar().items():
        if not p["existe"]:
            res.append(_r("Proyectos", nombre, "error", f"la carpeta no existe: {p['ruta']}",
                          "Quítalo en Proyectos o vuelve a registrarlo con la ruta correcta."))
            continue
        problemas = []
        if not (Path(p["ruta"]) / ".git").exists():
            problemas.append("no es un repositorio git: no se le puede delegar código")
        elif dueno_ajeno(p["ruta"]):
            problemas.append("git no confía en la carpeta (su dueño es otro usuario): ver «Git: carpetas de otro dueño»")
        elif not _salida("git", "-C", p["ruta"], "rev-parse", "--verify", "HEAD"):
            problemas.append("no tiene commits: haz el primero para poder delegar")
        if not p.get("verificacion"):
            problemas.append("sin comando de verificación: el Laboratorio no podrá probar solo")
        ajena = any("no confía" in x for x in problemas)
        res.append(_r("Proyectos", nombre, "aviso" if problemas else "ok",
                      "; ".join(problemas) or f"{p['ruta']} · {p['privacidad']} · verificación: {p['verificacion']}",
                      "Primero el arreglo de «Git: carpetas de otro dueño» (arriba)." if ajena else
                      "Desde la sesión de Claude de ese proyecto, pide «registra este proyecto en Neutron con su "
                      "comando de tests» (quita el registro viejo y lo crea bien)." if problemas else "",
                      "confiar_carpetas" if ajena else None))
    return res


def claude_code() -> list[dict]:
    res = []
    destino = Path.home() / ".claude" / "skills"
    for skill in sorted(d.name for d in (RAIZ / "skill").iterdir() if (d / "SKILL.md").is_file()):
        origen = RAIZ / "skill" / skill
        al_dia = all((destino / skill / f.relative_to(origen)).is_file()
                     and (destino / skill / f.relative_to(origen)).read_bytes() == f.read_bytes()
                     for f in origen.rglob("*") if f.is_file())
        res.append(_r("Claude Code", f"skill {skill}", "ok" if al_dia else "aviso",
                      "instalada y al día" if al_dia else "no instalada o desactualizada",
                      "" if al_dia else "Reinstalar la conexión con Claude Code.", None if al_dia else "instalar_claude"))
    try:
        mcp = json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8")).get("mcpServers", {}).get("orq-puente")
    except (OSError, ValueError):
        mcp = None
    from . import instalar
    esperado = instalar.comando_mcp()[0]  # el .exe de consola o el Python del .venv, según cómo corre
    bien = bool(mcp) and mcp.get("command") == esperado
    # Corriendo Dev con la app instalada registrada: es lo correcto (el candado de instalar.py)
    instalada = bool(mcp) and not bien and instalar._dev_respeta(mcp.get("command"), False)
    bien = bien or instalada
    res.append(_r("Claude Code", "servidor MCP orq-puente", "ok" if bien else "error",
                  f"lo atiende la app instalada: {mcp.get('command')}" if instalada else
                  "registrado con las rutas de esta carpeta" if bien else
                  "no registrado" if not mcp else f"apunta a otra carpeta: {mcp.get('command')}",
                  "" if bien else "Reinstalar la conexión y abrir una sesión nueva de Claude Code.",
                  None if bien else "instalar_claude"))
    return res


def huerfanos() -> list[Path]:
    """Worktrees en disco que ninguna tarea reclama (p. ej. si se cortó la luz a mitad)."""
    if not WORKTREES.is_dir():
        return []
    con = registro.conectar()
    vivos = {Path(f["directorio"]).name for f in con.execute("SELECT directorio FROM tareas WHERE rama IS NOT NULL")}
    # <proyecto>-dev es la integración persistente: nunca es huérfano.
    return [d for d in WORKTREES.iterdir() if d.is_dir() and d.name not in vivos and not d.name.endswith("-dev")]


def datos() -> list[dict]:
    con = registro.conectar()
    integridad = con.execute("PRAGMA quick_check").fetchone()[0]
    res = [_r("Neutron", "Base de datos", "ok" if integridad == "ok" else "error", f"tareas.db: {integridad}",
              "" if integridad == "ok" else "Haz una copia de datos\\tareas.db y avísale a Claude.")]
    sobras = huerfanos()
    vivos = len(list(WORKTREES.iterdir())) - len(sobras) if WORKTREES.is_dir() else 0
    res.append(_r("Neutron", "Worktrees", "aviso" if sobras else "ok",
                  f"{vivos} en uso" + (f"; {len(sobras)} sin tarea: {', '.join(d.name for d in sobras)}" if sobras else ""),
                  "Limpiar los que no tienen tarea (no toca ningún proyecto)." if sobras else "",
                  "limpiar_worktrees" if sobras else None))
    log = DATOS / "puente.log"
    errores = [l for l in log.read_text(encoding="utf-8", errors="replace").splitlines()[-400:]
               if " ERROR " in l] if log.exists() else []
    res.append(_r("Neutron", "Errores recientes del puente", "aviso" if errores else "ok",
                  f"{len(errores)} en las últimas 400 líneas; el último: {errores[-1][:160]}" if errores else "ninguno",
                  "Si se repiten, comparte el informe con Claude." if errores else ""))
    return res


def gasto() -> list[dict]:
    g, t = gasto_mod.gastado(), gasto_mod.topes()
    filas = []
    for periodo, clave, nombre in (("hoy", "diario_usd", "hoy"), ("mes", "mensual_usd", "este mes")):
        tope, usado = t[clave], g[periodo]
        estado = "aviso" if tope and usado >= 0.8 * tope else "ok"
        filas.append(_r("Gasto", f"APIs de pago {nombre}", "aviso" if tope and usado >= tope else estado,
                        f"{usado:.2f} de {tope:.2f} USD" if tope else "tope en 0: nada de pago",
                        "Llegaste (o casi) al tope: sube el tope en Agentes o sigue con el modelo gratis."
                        if estado == "aviso" else ""))
    return filas


def revisar(probar_llaves: bool = False) -> list[dict]:
    res = []
    revisiones = [("python", python), ("repetidos", repetidos), ("herramientas", herramientas), ("git_dueno", git_dueno),
                  ("llaves", lambda: llaves(probar_llaves)),
                  ("opencode", servicio_opencode), ("ollama", ollama), ("proyectos", proyectos),
                  ("claude_code", claude_code), ("gasto", gasto), ("datos", datos)]
    for nombre, revision in revisiones:
        try:
            res += revision()
        except Exception as e:  # una revisión rota no tumba el Doctor
            res.append(_r("Neutron", nombre, "error", f"la revisión falló: {type(e).__name__}: {e}"))
    return res


# ---- Arreglos ---------------------------------------------------------------------

def arreglar(accion: str) -> str:
    """Los arreglos automáticos. Devuelven un texto con lo que pasó."""
    if accion == "reiniciar_opencode":
        return "OpenCode responde." if opencode.reiniciar() else f"Sigue sin responder: {opencode.diagnostico()['motivo']}"
    if accion == "instalar_claude":
        from . import instalar  # en este proceso: también en el .exe, que no trae intérprete
        return "\n".join(instalar.todo()) + "\nAbre una sesión nueva de Claude Code para que lo tome."
    if accion == "setup":
        script = RAIZ / "scripts" / "setup.ps1"
        if not script.exists():
            return ("Esta copia es la app empaquetada: para reparar el entorno usa Neutron.bat en la "
                    "carpeta del proyecto.")
        r = procesos.correr(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                            str(script), "-Silencioso"], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=900, creationflags=subprocess.CREATE_NO_WINDOW)
        return (r.stdout + r.stderr).strip() or "Todo quedó al día."
    if accion == "descargar_modelos":
        return descargar_modelos()
    if accion == "confiar_carpetas":
        return f"Git ya confía en: {', '.join(confiar_carpetas()) or 'ninguna (ya estaba bien)'}."
    if accion == "limpiar_worktrees":
        hechos = []
        for d in huerfanos():
            comun = _salida("git", "-C", str(d), "rev-parse", "--path-format=absolute", "--git-common-dir")
            rama = _salida("git", "-C", str(d), "branch", "--show-current") or ""
            if comun:
                aislamiento.descartar(str(Path(comun).parent), str(d), rama)
                hechos.append(d.name)
            elif not (d / ".git").is_dir():
                # Carpeta que git ya soltó (integrar no pudo borrarla porque algo la tenía abierta):
                # ninguna tarea la reclama y no es -dev, así que es solo una sobra en worktrees\.
                shutil.rmtree(d, ignore_errors=True)
                if not d.exists():
                    hechos.append(d.name)
        return f"Limpiados: {', '.join(hechos) or 'ninguno'}."
    raise ValueError(f"No hay un arreglo llamado {accion!r}.")


# ---- Informe ----------------------------------------------------------------------

def informe(resultados: list[dict]) -> str:
    """Texto para copiar y compartir: sin secretos y sin la ruta personal del usuario."""
    marcas = {"ok": "✓", "aviso": "!", "error": "✗"}
    lineas = [f"Diagnóstico de Neutron · {platform.platform()} · Python {platform.python_version()}"]
    for r in resultados:
        lineas.append(f"{marcas[r['estado']]} [{r['area']}] {r['nombre']}: {r['detalle']}"
                      + (f" → {r['arreglo']}" if r["arreglo"] else ""))
    texto = "\n".join(lineas)
    for var, *_ in LLAVES:  # por si alguna llave terminara en un detalle
        if os.environ.get(var):
            texto = texto.replace(os.environ[var], "«oculta»")
    return texto.replace(str(Path.home()), "%USERPROFILE%")


if __name__ == "__main__":
    print(informe(revisar(probar_llaves="--llaves" in sys.argv)))
