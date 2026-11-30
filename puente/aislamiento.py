"""Aislamiento: un git worktree con su propio entorno por tarea, y una rama de integración.

El flujo (decidido el 2026-10-24 con DeepSeek, ChatGPT y Nemotron):

  tarea      → worktrees\\<p>-<n>, rama neutron/tarea-<n>, desde neutron/dev (o el último
               commit), con SU propio .venv: si la IA instala algo, el proyecto no se entera.
  integrar   → la rama de la tarea se fusiona en neutron/dev (worktrees\\<p>-dev, persistente).
               Ningún agente trabaja directo en dev: ahí se junta lo aprobado y se prueba junto.
  llevar     → dev pasa a la carpeta real del proyecto, preparado (staged) y SIN commit.
  productivo → produccion.py, desde una copia limpia del commit del dueño.

El .venv de cada worktree es una copia fiel del real: se congelan sus paquetes (uv pip
freeze) y se instalan en uno nuevo con uv. Con la caché de uv en el mismo disco, uv enlaza
en vez de copiar (medido: 2,1 s y 2,8 MB reales para el entorno de un proyecto real). node_modules se
sigue enlazando con un junction; antes de borrar un worktree se quitan los enlaces, porque
borrar por dentro de un junction borraría el original.
"""

import os
import re
import shutil
import subprocess
import tempfile
import time
import tomllib
from pathlib import Path

from .config import CACHE_UV, WORKTREES
from . import procesos

DEV = "neutron/dev"
ENLAZAR = (".venv", "venv", "node_modules")  # .venv/venv solo si no se pudo crear uno propio
AUTOR = ("-c", "user.name=Neutron", "-c", "user.email=neutron@localhost")


def _git(directorio, *args, revisar: bool = True) -> str:
    r = procesos.correr(["git", "-C", str(directorio), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if revisar and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])}: {(r.stderr or r.stdout).strip()[:400]}")
    return r.stdout


def _cambios(directorio) -> list[str]:
    return [l[3:] for l in _git(directorio, "status", "--porcelain", "--untracked-files=all").splitlines() if l]


def _existe_rama(repo, rama: str) -> bool:
    return bool(_git(repo, "rev-parse", "--verify", "--quiet", rama, revisar=False).strip())


def rama_actual(repo) -> str:
    return _git(repo, "rev-parse", "--abbrev-ref", "HEAD").strip()


# ---- Entorno propio ----------------------------------------------------------------

def _env_uv() -> dict:
    CACHE_UV.mkdir(exist_ok=True)
    return {**os.environ, "UV_CACHE_DIR": str(CACHE_UV)}


def version_python(repo) -> str | None:
    """La versión de Python del .venv del proyecto, para que el de la tarea sea igual."""
    cfg = Path(repo) / ".venv" / "pyvenv.cfg"
    if not cfg.is_file():
        return None
    m = re.search(r"^version(?:_info)?\s*=\s*(\d+\.\d+(?:\.\d+)?)", cfg.read_text(encoding="utf-8"), re.M)
    return m.group(1) if m else None


def _ignorar(destino: Path, nombre: str) -> None:
    """Que git no vea la carpeta como archivo nuevo: se agrega a info/exclude del repo."""
    if procesos.correr(["git", "-C", str(destino), "check-ignore", "-q", nombre]).returncode == 0:
        return
    comun = Path(_git(destino, "rev-parse", "--path-format=absolute", "--git-common-dir").strip())
    excluir = comun / "info" / "exclude"
    excluir.parent.mkdir(exist_ok=True)
    with open(excluir, "a", encoding="utf-8") as f:
        f.write(f"\n{nombre}/\n")


def _correr(comando, cwd, tiempo=900) -> subprocess.CompletedProcess:
    return procesos.correr(comando, cwd=cwd, env=_env_uv(), capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=tiempo, shell=isinstance(comando, str),
                          creationflags=subprocess.CREATE_NO_WINDOW)


def preparar_entorno(repo, destino, comando: str = "") -> dict:
    """Le da al worktree su propio .venv. Con `comando` (perfil del proyecto), lo usa tal cual.
    Devuelve {modo: propio|perfil|ninguno|enlace, segundos, detalle}."""
    repo, destino, inicio = Path(repo), Path(destino), time.time()
    fin = lambda modo, detalle="": {"modo": modo, "segundos": round(time.time() - inicio, 1), "detalle": detalle}
    if comando:
        r = _correr(comando, destino)
        return fin("perfil" if r.returncode == 0 else "fallo", (r.stdout + r.stderr).strip()[-300:])
    real = repo / ".venv" / "Scripts" / "python.exe"
    requisitos = [f for f in ("requirements.txt", "requirements-dev.txt") if (destino / f).is_file()]
    if not (real.is_file() or requisitos or (destino / "pyproject.toml").is_file()):
        return fin("ninguno")
    if not shutil.which("uv"):
        return fin("sin_uv", "uv no está instalado")
    venv = destino / ".venv"
    _ignorar(destino, ".venv")
    r = _correr(["uv", "venv", "-q", "-p", version_python(repo) or "3.12", str(venv)], destino)
    if r.returncode != 0:
        return fin("fallo", r.stderr.strip()[-300:])
    if real.is_file() and not venv_sano(repo):
        # El .venv del proyecto es de otro equipo y aquí no arranca (2026-11-05, un proyecto traído del portátil): su lista
        # de paquetes sale vacía y el worktree quedaba sin nada. Se arma con los requisitos del proyecto.
        real = Path()
        if not (requisitos or (destino / "pyproject.toml").is_file()):
            return fin("fallo", "el .venv del proyecto no arranca en este equipo y no hay requirements.txt: "
                                "abre el proyecto una vez aquí para que rehaga su entorno")
    if real.is_file():
        # Copia fiel del entorno real: sus paquetes, sin los editables ni los locales.
        congelados = _correr(["uv", "pip", "freeze", "--exclude-editable", "-p", str(real)], destino).stdout
        lineas = _sin_repetidos([l for l in congelados.splitlines() if l.strip() and " @ file:" not in l])
        if not lineas:
            return fin("propio", "el entorno real está vacío")
        with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as f:
            f.write("\n".join(lineas))
        try:
            r = _correr(["uv", "pip", "install", "-q", "-p", str(venv), "-r", f.name], destino)
        finally:
            os.unlink(f.name)
    else:
        origen = requisitos or ["pyproject.toml"]
        r = _correr(["uv", "pip", "install", "-q", "-p", str(venv)] + sum((["-r", o] for o in origen), []), destino)
        de_prueba = _requisitos_de_prueba(destino)
        if r.returncode == 0 and de_prueba:
            # requirements.txt no trae con qué probar: la verificación de un proyecto fallaba con «No module named
            # pytest» al integrar (2026-11-06). Lo de pruebas lo declara el pyproject.
            r = _correr(["uv", "pip", "install", "-q", "-p", str(venv), *de_prueba], destino)
    return fin("propio" if r.returncode == 0 else "fallo", (r.stderr or "").strip()[-300:])


def _sin_repetidos(lineas: list[str]) -> list[str]:
    """Un paquete, una línea: un .venv con restos de una actualización registra dos versiones del mismo
    paquete (typing-inspection 0.4.4 y 0.4.5, 2026-11-20) y uv rechaza la lista entera; quedaba la última."""
    por_nombre = {}
    for linea in lineas:
        nombre = re.split(r"[=<>!~ @;\[]", linea.strip(), maxsplit=1)[0].lower().replace("_", "-")
        por_nombre[nombre] = linea
    return list(por_nombre.values())


def _requisitos_de_prueba(destino: Path) -> list[str]:
    """Lo que el pyproject.toml declara para probar y desarrollar: los extras y grupos dev, test o tests."""
    try:
        datos = tomllib.loads((Path(destino) / "pyproject.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    grupos = [datos.get("project", {}).get("optional-dependencies") or {}, datos.get("dependency-groups") or {}]
    return [r for g in grupos for nombre in ("dev", "test", "tests") for r in (g.get(nombre) or [])
            if isinstance(r, str)]


def venv_sano(carpeta) -> bool:
    """¿El .venv del worktree arranca? Uno que viajó en la USB apunta al Python del otro equipo
    («No Python at <el Python del otro equipo>», dev el 2026-10-26). Sin .venv: nada que reparar."""
    py = Path(carpeta) / ".venv" / "Scripts" / "python.exe"
    if not py.exists():
        return True
    try:
        return procesos.correr([str(py), "-c", "pass"], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def rehacer_entorno(repo, carpeta) -> dict:
    shutil.rmtree(Path(carpeta) / ".venv", ignore_errors=True)
    return preparar_entorno(repo, carpeta)


def _mismo_disco(a: Path, b: Path) -> bool:
    return Path(a).resolve().drive.upper() == Path(b).resolve().drive.upper()


def _enlazar(repo: Path, destino: Path, nombres) -> list[str]:
    """Junctions a lo que git ignora (node_modules; .venv solo si no hubo entorno propio). NUNCA entre discos distintos:
    en Windows 11 un junction de C: a E: es un «punto de montaje no confiable» (Redirection Guard) y recorrer la carpeta
    de la tarea falla con WinError 448 (2026-11-20, otro equipo: proyecto en E:, copias en C:/Neutron)."""
    if not _mismo_disco(repo, destino):
        return []
    hechos = []
    for nombre in nombres:
        origen = repo / nombre
        # Solo lo que git ignora: si no, el enlace saldría en el diff como archivo nuevo.
        if origen.is_dir() and not (destino / nombre).exists() and \
                procesos.correr(["git", "-C", str(repo), "check-ignore", "-q", nombre]).returncode == 0:
            procesos.correr(["cmd", "/c", "mklink", "/J", str(destino / nombre), str(origen)], capture_output=True)
            hechos.append(nombre)
    return hechos


def _quitar_enlaces(directorio: Path) -> None:
    for nombre in ENLAZAR:
        p = directorio / nombre
        if os.path.isjunction(p):
            os.rmdir(p)  # quita el enlace, no lo que hay detrás


# ---- Worktree de una tarea -------------------------------------------------------------

def crear(repo: str, proyecto: str, tid: int, entorno: str = "") -> dict:
    """Crea el worktree de la tarea desde neutron/dev (si existe) o desde el último commit, con
    su propio entorno. Devuelve su carpeta, rama, commit base, entorno y cambios sin commit del
    proyecto (el ejecutor no los ve)."""
    repo = Path(repo)
    if not _git(repo, "rev-parse", "--verify", "HEAD", revisar=False).strip():
        raise ValueError(f"{repo} no tiene ningún commit: haz el primero para que Neutron pueda partir de él.")
    destino, rama = WORKTREES / f"{proyecto}-{tid}", f"neutron/tarea-{tid}"
    WORKTREES.mkdir(exist_ok=True)
    desde = DEV if _existe_rama(repo, DEV) else "HEAD"
    if desde == DEV:
        # Antes de partir de dev, traerle lo nuevo del proyecto: la tarea 44 partió de un dev con 4
        # commits de atraso y sus pruebas fallaron por lo que le faltaba (2026-10-26).
        asegurar_dev(str(repo), proyecto)
    _git(repo, "worktree", "add", "-q", "-b", rama, str(destino), desde)
    env, enlaces = _preparar_y_enlazar(repo, destino, entorno)
    return {"directorio": str(destino), "rama": rama, "desde": desde, "enlaces": enlaces, "entorno": env,
            "base": _git(destino, "rev-parse", "HEAD").strip(), "pendientes": _cambios(repo)}


def descartar(repo: str, directorio: str, rama: str) -> bool:
    """Borra el worktree y su rama. La carpeta real del proyecto no se toca. Devuelve False si la
    carpeta no se pudo borrar porque otro programa la tiene abierta (en Windows, un proceso con su
    carpeta de trabajo ahí): git ya la soltó y la rama se borra igual; la carpeta queda para el Doctor
    («Limpiar»). Antes eso cortaba integrar a la mitad (tarea 57, 2026-10-26)."""
    d, limpia = Path(directorio), True
    if d.exists():
        _quitar_enlaces(d)
        try:
            _git(repo, "worktree", "remove", "--force", str(d))
        except RuntimeError:
            shutil.rmtree(d, ignore_errors=True)
            limpia = not d.exists()
    _git(repo, "worktree", "prune", revisar=False)
    if rama:
        _git(repo, "branch", "-D", rama, revisar=False)
    return limpia


def dependencias_nuevas(directorio: str, base: str) -> list[str]:
    """Lo que la tarea agregó a requirements*.txt o pyproject.toml: cada dependencia nueva se
    aprueba antes de integrar (pip install ejecuta código de terceros)."""
    if not base:
        return []
    archivos = [f for f in ("requirements.txt", "requirements-dev.txt", "pyproject.toml")]
    # Lo nuevo sin commit también cuenta: git diff contra el commit base, con el árbol de trabajo.
    texto = _git(directorio, "diff", base, "--", *archivos, revisar=False)
    return [l[1:].strip() for l in texto.splitlines()
            if l.startswith("+") and not l.startswith("+++") and l[1:].strip() and not l[1:].strip().startswith("#")]


# ---- Rama de integración (dev) -----------------------------------------------------------

def _worktree_de_rama(repo, rama: str) -> Path | None:
    """La carpeta donde git ya tiene abierta esa rama, si hay una (y existe en disco)."""
    salida = _git(repo, "worktree", "list", "--porcelain", revisar=False)
    carpeta = None
    for linea in salida.splitlines():
        if linea.startswith("worktree "):
            carpeta = Path(linea[len("worktree "):].strip())
        elif linea.strip() == f"branch refs/heads/{rama}" and carpeta and (carpeta / ".git").exists():
            return carpeta
    return None


def ruta_dev(proyecto: str, repo=None) -> Path:
    """El worktree de integración del proyecto. Si otra instalación de Neutron ya tiene abierta neutron/dev de ese
    repositorio (la app en C:\\Neutron y la copia de desarrollo en E: comparten el repo de Neutron), se usa esa:
    git no deja abrir la misma rama dos veces y la app instalada no podía delegar sobre Neutron (2026-11-20)."""
    propia = WORKTREES / f"{proyecto}-dev"
    if (propia / ".git").exists():
        return propia
    if repo is None:
        try:
            from . import catalogo
            repo = (catalogo.listar().get(proyecto) or {}).get("ruta")
        except Exception:
            repo = None
    if repo and Path(repo).is_dir():
        otra = _worktree_de_rama(repo, DEV)
        if otra:
            return otra
    return propia


def _entorno_dev(repo: Path, d: Path) -> None:
    """El entorno de dev: el suyo (cada ecosistema prepara lo suyo) o, si no se puede, un enlace al del proyecto."""
    _preparar_y_enlazar(repo, d)


def _preparar_y_enlazar(repo: Path, destino: Path, entorno: str = "") -> tuple[dict, list[str]]:
    """Cada ecosistema del proyecto prepara lo suyo en la copia (puente/ecosistemas: Python con uv, Node con su
    lockfile y sin scripts, Rust con cargo fetch…; con `entorno` en el perfil, manda el perfil). Lo que no se pudo
    preparar se enlaza como antes: el .venv del proyecto si Python falló, node_modules si Node no instaló el suyo."""
    from . import ecosistemas
    env = ecosistemas.preparar(repo, destino, {"entorno": entorno} if entorno else None)
    if env["modo"] in ("fallo", "sin_uv"):
        # Sin entorno propio: el de antes (compartido). Que se note en la bitácora.
        shutil.rmtree(destino / ".venv", ignore_errors=True)
        return env, _enlazar(repo, destino, ENLAZAR)
    node_propio = any(e.get("ecosistema") == "node" and e.get("carpeta") == "." and e.get("modo") == "propio"
                      for e in env.get("ecosistemas") or [])
    return env, ([] if node_propio else _enlazar(repo, destino, ("node_modules",)))


def _es_python(carpeta: Path) -> bool:
    """¿La raíz de la copia es un proyecto de Python (requirements, pyproject…)? Entonces necesita su .venv: un dev sin
    él hacía fallar la verificación al integrar aunque el proyecto real tampoco tenga uno (proyectos del modo simple)."""
    try:
        from . import ecosistemas
        return any(x.ecosistema == "python" and x.carpeta == "." for x in ecosistemas.detectar(carpeta))
    except Exception:  # noqa: BLE001 — si no se puede saber, se deja como estaba
        return False


def asegurar_dev(repo: str, proyecto: str) -> Path:
    """El worktree persistente de integración, con su entorno. Si en el proyecto hay commits
    nuevos (del dueño), los trae a dev, para que las tareas partan de lo último."""
    repo, d = Path(repo), ruta_dev(proyecto, repo)
    if not (d / ".git").exists():
        _git(repo, "worktree", "prune", revisar=False)
        if _existe_rama(repo, DEV):
            _git(repo, "worktree", "add", "-q", str(d), DEV)
        else:
            _git(repo, "worktree", "add", "-q", "-b", DEV, str(d), "HEAD")
        _entorno_dev(repo, d)
    elif not venv_sano(d) or (not (d / ".venv").exists() and ((repo / ".venv").exists() or _es_python(d))):
        # dev llegó de otro equipo: su .venv no sirve aquí, o no vino (2026-10-28: la carpeta copiada
        # desde la memoria traía dev sin .venv y la verificación al integrar decía «no encuentra la ruta»)
        shutil.rmtree(d / ".venv", ignore_errors=True)
        _entorno_dev(repo, d)
    real = rama_actual(repo)
    if real != DEV and _git(repo, "rev-list", "--count", f"{DEV}..{real}").strip() != "0":
        if _dev_ya_llevado(repo) and not _git(d, "status", "--porcelain", "--untracked-files=no").strip():
            # Todo lo de dev ya está en el proyecto: dev pasa a ser el proyecto tal cual. Fusionar chocaba:
            # llevar pasa dev como un solo commit nuevo (squash), git no sabe que es lo mismo y un cambio
            # posterior del dueño o de Claude en esas líneas era un conflicto que frenaba toda tarea nueva
            # (2026-11-06: encuentro.py, después de la tarea 232).
            _git(d, "reset", "-q", "--hard", real)
            return d
        r = procesos.correr(["git", "-C", str(d), *AUTOR, "merge", "--no-edit", "-q", real],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0:
            _git(d, "merge", "--abort", revisar=False)
            raise RuntimeError(f"No se pudieron traer a dev los commits nuevos de {real}: hay conflictos. "
                               f"{(r.stdout + r.stderr).strip()[:300]}")
    return d


def integrar_en_dev(repo: str, proyecto: str, directorio: str, rama: str, mensaje: str) -> list[str]:
    """Fusiona la tarea en neutron/dev y borra su worktree. El proyecto real no cambia."""
    if _cambios(directorio):
        _git(directorio, "add", "-A")
        _git(directorio, *AUTOR, "commit", "-q", "-m", mensaje)
    d = asegurar_dev(repo, proyecto)
    archivos = [a for a in _git(d, "diff", "--name-only", f"HEAD...{rama}").splitlines() if a]
    if not archivos:
        raise ValueError("La tarea no tiene cambios que integrar.")
    r = procesos.correr(["git", "-C", str(d), *AUTOR, "merge", "--no-ff", "-q", "-m", f"Integra {rama}: {mensaje}", rama],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        _git(d, "merge", "--abort", revisar=False)
        raise RuntimeError(f"No se pudo integrar en dev sin conflictos: {(r.stdout + r.stderr).strip()[:300]}. "
                           f"La rama {rama} sigue intacta.")
    descartar(repo, directorio, rama)
    return archivos


def _dev_ya_llevado(repo) -> bool:
    """¿Todo lo de dev ya llegó al proyecto? Su punta está dentro de lo último que se llevó
    (refs/neutron/llevado)."""
    if not _existe_rama(repo, DEV) or not _existe_rama(repo, "refs/neutron/llevado"):
        return False
    r = procesos.correr(["git", "-C", str(repo), "merge-base", "--is-ancestor", DEV, "refs/neutron/llevado"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode == 0


def pendiente_en_dev(repo: str) -> dict:
    """Lo que está en dev y todavía no en la carpeta real del proyecto."""
    if not _existe_rama(repo, DEV):
        return {"commits": [], "archivos": []}
    real = rama_actual(repo)
    archivos = [a for a in _git(repo, "diff", "--name-only", f"{real}...{DEV}").splitlines() if a]
    # Llevar usa --squash: los commits de dev no quedan como ancestros de la rama real, así que
    # «lo ya llevado» se marca con refs/neutron/llevado y se excluye.
    excluir = [real] + (["refs/neutron/llevado"] if _existe_rama(repo, "refs/neutron/llevado") else [])
    commits = [l for l in _git(repo, "log", "--no-merges", "--format=%h %s", DEV, "--not", *excluir).splitlines()
               if l] if archivos else []
    return {"commits": commits, "archivos": archivos}


def tareas_en_dev(repo: str) -> dict[int, str]:
    """Las tareas integradas en dev que todavía no llegaron al proyecto: {número: título del commit}.
    Integrar hace un commit «<título> (Neutron, tarea N, modelo)»: si sigue pendiente en dev, la tarea
    está «lista para incorporar». OJO: el número es de la base del equipo donde se integró (la USB viaja
    entre dos equipos, cada uno con su tareas.db): para nombrarla se usa el título del commit, y para
    reconocer una tarea local hay que comparar también el título (ver laboratorio.ubicacion)."""
    pendientes = {}
    for linea in pendiente_en_dev(repo)["commits"]:
        sin_hash = linea.split(" ", 1)[1] if " " in linea else linea
        for m in re.findall(r"tarea (\d+)[,)]", linea):
            pendientes[int(m)] = re.sub(r"\s*\(Neutron, tarea \d+.*$", "", sin_hash)
    return pendientes


def llevar_al_proyecto(repo: str, proyecto: str) -> list[str]:
    """Pasa dev a la carpeta real como cambios preparados SIN commit (el commit es del dueño).
    Se niega si el proyecto tiene cambios sin commit en los mismos archivos."""
    asegurar_dev(repo, proyecto)  # trae primero los commits nuevos del proyecto: la diferencia queda limpia
    archivos = pendiente_en_dev(repo)["archivos"]
    if not archivos:
        raise ValueError("Dev no tiene nada nuevo que llevar al proyecto.")
    choque = sorted(set(archivos) & set(_cambios(repo)))
    if choque:
        raise RuntimeError("Tienes cambios sin commit en archivos que también cambiaron en dev: "
                           f"{', '.join(choque)}. Haz commit o guárdalos (git stash) y vuelve a intentarlo.")
    r = procesos.correr(["git", "-C", str(repo), "merge", "--squash", DEV], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        _git(repo, "reset", "--merge", revisar=False)  # deja el proyecto como estaba
        raise RuntimeError(f"No se pudo llevar dev al proyecto sin conflictos: {(r.stdout + r.stderr).strip()[:300]}")
    _git(repo, "update-ref", "refs/neutron/llevado", DEV)
    return archivos
