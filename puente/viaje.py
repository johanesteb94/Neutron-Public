"""Revisión antes de desconectar el disco del encuentro: ¿está todo listo para viajar?

Lo que no tiene commit no viaja, y las tareas a medias viven en worktrees que tampoco viajan. Esta
revisión no toca nada (ni fetch ni push): solo mira lo que hay y lo dice en palabras simples.

La usa la herramienta MCP `listo_para_viajar`."""

import subprocess

from . import aislamiento, encuentro, procesos, registro

ESTADOS = ("en_curso", "en_cola", "por_revisar")
NOMBRES = {"en_curso": "en curso", "en_cola": "en cola", "por_revisar": "por revisar"}


def _git(repo, *args) -> subprocess.CompletedProcess:
    return procesos.correr(["git", "-C", str(repo), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _sucios(repo) -> list[str]:
    """Archivos con cambios sin commit; los generados (TABLERO.md) no cuentan."""
    r = _git(repo, "status", "--porcelain", "-z", "--untracked-files=all")
    if r.returncode != 0:
        return []
    nombres, entradas, i = [], (r.stdout or "").split("\0"), 0
    while i < len(entradas):
        entrada = entradas[i]
        if len(entrada) > 3:
            ruta = entrada[3:]
            if ruta not in encuentro.GENERADOS:
                nombres.append(ruta)
            if entrada[0] in "RC":
                i += 1  # en un renombrado la entrada siguiente es la ruta de antes
        i += 1
    return nombres


def _sin_disco(repo, rama: str) -> int:
    """Commits de la rama que el disco todavía no tiene, según la referencia que ya se conoce.
    No hace fetch: si nunca se sincronizó, no hay con qué comparar y no se inventa nada."""
    ref = f"{encuentro.REMOTO}/{rama}"
    if _git(repo, "rev-parse", "--verify", "--quiet", ref).returncode != 0:
        return 0
    r = _git(repo, "rev-list", "--count", f"{ref}..{rama}")
    salida = (r.stdout or "").strip()
    return int(salida) if salida.isdigit() else 0


def _revisar_repo(nombre: str, ruta) -> dict:
    rama = _git(ruta, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if not rama or rama == "HEAD":
        rama = ""
    try:
        dev = aislamiento.pendiente_en_dev(str(ruta))
    except Exception as e:  # un repo raro no debe impedir revisar los demás
        dev = {"commits": [], "archivos": [], "error": str(e)[:200]}
    return {
        "nombre": nombre,
        "ruta": str(ruta),
        "rama": rama,
        "sucios": _sucios(ruta),
        "commits": _sin_disco(ruta, rama) if rama else 0,
        "dev": dev,
    }


def _revisar_tareas() -> list[dict]:
    """Tareas en curso, en cola o por revisar: sus worktrees no viajan con el disco."""
    try:
        con = registro.conectar()
    except Exception:
        return []
    try:
        return [{"id": t["id"], "titulo": t.get("titulo") or "", "proyecto": t.get("proyecto") or "",
                 "estado": t["estado"]}
                for t in registro.tareas(con, limite=200) if t.get("estado") in ESTADOS]
    finally:
        con.close()


def revisar() -> dict:
    """El estado del viaje: el disco, cada repositorio y las tareas a medias. No modifica nada."""
    disco = encuentro.buscar()
    return {
        "disco": str(disco) if disco else None,
        "repos": [_revisar_repo(nombre, ruta) for nombre, ruta in encuentro.repos()],
        "tareas": _revisar_tareas(),
    }


def _cuenta(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


def _lista(nombres: list[str], tope: int = 5) -> str:
    vistos = ", ".join(nombres[:tope])
    return vistos + ("…" if len(nombres) > tope else "")


def texto(r: dict) -> str:
    """La revisión en palabras simples: ✓ o ✗ y, en cada ✗, qué hacer."""
    lineas, fallas = [], 0
    if r.get("disco"):
        lineas.append(f"✓ Disco del encuentro: {r['disco']}")
    else:
        lineas.append("✗ No encontré el disco del encuentro: conéctalo (la carpeta Neutron-encuentro) "
                      "y vuelve a mirar")
        fallas += 1

    for repo in r.get("repos", []):
        nombre, sucios = repo["nombre"], repo["sucios"]
        problemas = []
        if sucios:
            problemas.append(f"✗ {nombre}: {_cuenta(len(sucios), 'archivo', 'archivos')} con cambios sin "
                             f"commit ({_lista(sucios)}): haz commit para que viajen")
        if repo["commits"]:
            problemas.append(f"✗ {nombre}: {_cuenta(repo['commits'], 'commit', 'commits')} que el disco "
                             "todavía no tiene: sincroniza (cierra la app o usa sincronizar_equipos)")
        dev = repo.get("dev") or {}
        if dev.get("error"):
            problemas.append(f"✗ {nombre}: no pude revisar dev ({dev['error']}): revisa el repositorio a mano")
        elif dev.get("commits"):
            # Solo los commits cuentan: «Traer a mi proyecto» hace squash, así que los archivos de dev se ven
            # distintos de los del proyecto aunque ya estén traídos (pendiente_en_dev ya descuenta lo llevado
            # en sus commits). Contar archivos daba «sin traer» lo que ya estaba en main (06/11).
            commits = dev["commits"]
            problemas.append(f"✗ {nombre}: {_cuenta(len(commits), 'tarea', 'tareas')} en dev sin traer al proyecto "
                             f"({_lista(commits)}): tráela al proyecto antes de viajar")
        if problemas:
            lineas.extend(problemas)
            fallas += len(problemas)
        else:
            lineas.append(f"✓ {nombre}: al día")

    for t in r.get("tareas", []):
        estado = NOMBRES.get(t["estado"], t["estado"])
        lineas.append(f"✗ Tarea {t['id']} «{t['titulo']}» {estado}: termina o trae la tarea {t['id']}")
        fallas += 1

    lineas.append("Listo para viajar" if not fallas else f"Todavía no: {fallas} cosas")
    return "\n".join(lineas)
