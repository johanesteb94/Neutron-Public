"""Deshacer: revertir en el proyecto lo que trajo una tarea (regla 12 de desarrollo seguro).

Cada tarea que llegó al proyecto guarda `commit_proyecto`. Deshacerla es revertir ESE commit,
nunca tocar lo que el dueño tenga sin commitear. Siempre lo aprueba el dueño desde «Por aprobar»:
`vista_previa` solo mira; `aplicar` es lo que corre al aprobar.
"""

from . import procesos, registro


def _git(repo: str, *args):
    return procesos.correr(["git", "-C", repo, *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")


def _repo_de(t: dict) -> str:
    repo = (t.get("repo") or "").strip()
    if not repo:
        raise ValueError(f"La tarea {t['id']} no dice en qué proyecto está: no sé dónde deshacer.")
    return repo


def _archivos(repo: str, commit: str) -> list[str]:
    r = _git(repo, "show", "--pretty=format:", "--name-only", commit)
    if r.returncode != 0:
        raise RuntimeError(f"No pude leer el commit {commit[:7]}: {(r.stderr or r.stdout).strip()[:200]}")
    return [a.strip() for a in r.stdout.splitlines() if a.strip()]


def _otras_tareas(con, tid: int, commit: str) -> list[dict]:
    """Otras tareas que llegaron al proyecto en el MISMO commit: también se deshacen."""
    return [{"id": t["id"], "titulo": t["titulo"]}
            for t in registro.tareas(con, limite=1000)
            if t["id"] != tid and (t.get("commit_proyecto") or "").strip() == commit]


def vista_previa(tid: int) -> dict:
    """Qué pasaría al deshacer una tarea, sin tocar nada. Si no hay commit_proyecto, lo dice."""
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t:
        raise ValueError(f"No hay una tarea {tid}.")
    commit = (t.get("commit_proyecto") or "").strip()
    base = {"tarea": tid, "proyecto": t.get("proyecto") or "", "titulo": t.get("titulo") or "",
            "commit_proyecto": commit or None, "archivos": [], "diffstat": "", "otras_tareas": []}
    if not commit:
        base["nota"] = ("esta tarea no llegó a tu proyecto; para lo que sigue en pruebas "
                        "está descartar_tarea")
        return base
    repo = _repo_de(t)
    base["repo"] = repo
    base["archivos"] = _archivos(repo, commit)
    stat = _git(repo, "show", "--stat", "--pretty=format:%h %s", commit)
    if stat.returncode != 0:
        raise RuntimeError(f"No pude leer el commit {commit[:7]}: {(stat.stderr or stat.stdout).strip()[:200]}")
    base["diffstat"] = stat.stdout.strip()
    base["otras_tareas"] = _otras_tareas(con, tid, commit)
    if base["otras_tareas"]:
        base["nota"] = ("ese mismo commit también trajo "
                        + ", ".join(f"#{o['id']} «{o['titulo']}»" for o in base["otras_tareas"])
                        + ": también se deshacen")
    else:
        base["nota"] = ""
    return base


def aplicar(tid: int) -> dict:
    """Revierte en el proyecto el commit de la tarea. Se niega si hay cambios sin commit en esos
    archivos; si el revert falla, lo aborta y lo dice. Deja el evento en la tarea."""
    v = vista_previa(tid)
    if not v["commit_proyecto"]:
        raise ValueError(v["nota"])
    repo, commit = v["repo"], v["commit_proyecto"]
    archivos = v["archivos"]
    if not archivos:
        raise ValueError(f"El commit {commit[:7]} no trae archivos que revertir.")
    estado = _git(repo, "status", "--porcelain", "--", *archivos)
    if estado.returncode != 0:
        raise RuntimeError(f"No pude revisar el estado del proyecto: "
                           f"{(estado.stderr or estado.stdout).strip()[:200]}")
    sucios = [linea.strip() for linea in estado.stdout.splitlines() if linea.strip()]
    if sucios:
        raise ValueError("no se deshace: tienes cambios sin commit en "
                         + ", ".join(s.split(maxsplit=1)[-1] for s in sucios)
                         + ". Guárdalos o descártalos y vuelve a intentar.")
    r = _git(repo, "revert", "--no-edit", commit)
    if r.returncode != 0:
        _git(repo, "revert", "--abort")
        raise RuntimeError(f"No pude deshacer el commit {commit[:7]}: "
                           f"{(r.stderr or r.stdout).strip()[:300]}")
    corto = commit[:7]
    registro.evento(registro.conectar(), tid, f"↩ deshecha en tu proyecto (commit {corto})")
    return {"ok": True, "commit": corto, "commit_proyecto": commit, "archivos": archivos,
            "otras_tareas": v["otras_tareas"]}
