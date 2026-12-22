"""Estadísticas del repositorio público (2026-11-30): cuántos descargan el instalador, estrellas, forks, visitas y
clones, guardadas una vez por semana. GitHub solo guarda 14 días de visitas y clones: tomadas cada semana, con el
detalle por día, no se pierde ninguno.

Se configura en equipo.yaml (no viaja por git ni va a la copia pública):

    estadisticas_publicas:
      repo: <usuario>/<repositorio>
      cada_dias: 7          # opcional

Sin `repo`, no hace nada. Con el GitHub CLI (`gh`) con sesión iniciada trae también visitas, clones y de dónde llegan
(GitHub los da solo a quien puede escribir en el repo); sin él, lo público: descargas, estrellas y forks. Cada toma
es una línea en datos/estadisticas/publico.jsonl. Solo lee: nunca escribe en GitHub."""

from __future__ import annotations

import json
import logging
import re
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path

from .config import CONFIG, DATOS

CARPETA = DATOS / "estadisticas"
ARCHIVO = CARPETA / "publico.jsonl"
_REPO = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")


def conf() -> dict:
    c = CONFIG.get("estadisticas_publicas") or {}
    return c if isinstance(c, dict) else {}


def repo() -> str:
    r = str(conf().get("repo") or "").strip()
    return r if _REPO.match(r) else ""


def _gh(ruta: str, correr=None):
    """GET a la API de GitHub con el `gh` del equipo (argv fijo, sin shell). None si no se pudo."""
    if correr is None:
        if not shutil.which("gh"):
            return None
        from . import procesos

        def correr(args):
            return procesos.correr(args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                   timeout=60)
    r = correr(["gh", "api", "-H", "Accept: application/vnd.github+json", ruta])
    if r.returncode != 0:
        return None
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return None


def _publica(ruta: str, cliente=None):
    """Lo público sin `gh` (sin sesión): la API anónima de GitHub."""
    import httpx
    c = cliente or httpx.Client(timeout=30, headers={"Accept": "application/vnd.github+json"})
    try:
        r = c.get(f"https://api.github.com/{ruta}")
        return r.json() if r.status_code == 200 else None
    except httpx.HTTPError:
        return None


def tomar(nombre: str = "", pedir=None) -> dict:
    """Una toma de las estadísticas de `nombre` (o del repo configurado). `pedir(ruta)` es para las pruebas."""
    nombre = nombre or repo()
    if not _REPO.match(nombre or ""):
        raise ValueError("Falta el repositorio: estadisticas_publicas.repo en equipo.yaml (usuario/repositorio).")
    if pedir is None:
        con_gh = _gh(f"repos/{nombre}") is not None
        pedir = (lambda ruta: _gh(ruta)) if con_gh else _publica
    datos = pedir(f"repos/{nombre}") or {}
    if not datos:
        raise RuntimeError(f"GitHub no respondió por {nombre} (¿sin internet o el repositorio no existe?).")
    toma = {"fecha": datetime.now().isoformat(timespec="seconds"), "repo": nombre,
            "estrellas": datos.get("stargazers_count", 0), "forks": datos.get("forks_count", 0),
            "observadores": datos.get("subscribers_count", 0), "issues": datos.get("open_issues_count", 0),
            "releases": []}
    for r in pedir(f"repos/{nombre}/releases") or []:
        toma["releases"].append({"tag": r.get("tag_name", ""), "publicada": (r.get("published_at") or "")[:10],
                                 "descargas": {a.get("name", ""): a.get("download_count", 0)
                                               for a in r.get("assets") or []}})
    for clave, ruta in (("visitas", "traffic/views"), ("clones", "traffic/clones")):
        d = pedir(f"repos/{nombre}/{ruta}")
        if isinstance(d, dict) and "count" in d:
            lista = d.get("views") or d.get("clones") or []
            toma[clave] = {"total_14_dias": d.get("count", 0), "unicos_14_dias": d.get("uniques", 0),
                           "por_dia": {x["timestamp"][:10]: [x.get("count", 0), x.get("uniques", 0)] for x in lista}}
    ref = pedir(f"repos/{nombre}/traffic/popular/referrers")
    if isinstance(ref, list):
        toma["llegan_desde"] = {x.get("referrer", ""): x.get("count", 0) for x in ref}
    return toma


def guardar(toma: dict, archivo: Path = ARCHIVO) -> None:
    archivo.parent.mkdir(parents=True, exist_ok=True)
    with archivo.open("a", encoding="utf-8") as f:
        f.write(json.dumps(toma, ensure_ascii=False) + "\n")


def tomas(archivo: Path = ARCHIVO) -> list[dict]:
    if not archivo.is_file():
        return []
    salida = []
    for linea in archivo.read_text(encoding="utf-8").splitlines():
        try:
            salida.append(json.loads(linea))
        except json.JSONDecodeError:
            continue
    return salida


def toca(archivo: Path = ARCHIVO, ahora: datetime | None = None) -> bool:
    """¿Pasaron `cada_dias` (7) desde la última toma?"""
    ultimas = tomas(archivo)
    if not ultimas:
        return True
    try:
        ultima = datetime.fromisoformat(ultimas[-1]["fecha"])
    except (KeyError, ValueError):
        return True
    dias = int(conf().get("cada_dias") or 7)
    return (ahora or datetime.now()) - ultima >= timedelta(days=max(1, dias))


def tomar_si_toca() -> str:
    """Lo llama la app al arrancar, en segundo plano: una toma si ya pasó la semana. Nunca tumba nada."""
    if not repo() or not toca():
        return ""
    try:
        guardar(tomar())
        return "Estadísticas del repositorio público guardadas."
    except Exception as e:  # noqa: BLE001 — sin internet o sin gh: se intenta la próxima vez
        logging.warning("estadísticas públicas: %s", e)
        return ""


def en_fondo() -> None:
    threading.Thread(target=tomar_si_toca, daemon=True, name="estadisticas-publicas").start()


def _descargas(t: dict) -> dict[str, int]:
    return {f"{r['tag']} · {n}": c for r in t.get("releases", []) for n, c in r.get("descargas", {}).items()}


def resumen(lista: list[dict] | None = None) -> dict:
    """Lo que muestra el panel: la última toma, el cambio desde la anterior y las visitas y clones acumulados (GitHub
    solo guarda 14 días: los días de todas las tomas se juntan sin repetir)."""
    lista = [t for t in (tomas() if lista is None else lista) if t.get("repo") == repo()]
    if not lista:
        return {"repo": repo(), "fecha": ""}
    t, antes = lista[-1], (lista[-2] if len(lista) > 1 else {})

    def descargas(toma, instalador):
        return sum(c for r in toma.get("releases", []) for n, c in r.get("descargas", {}).items()
                   if n.lower().endswith((".exe", ".msi")) == instalador)
    salida = {"repo": t["repo"], "fecha": t["fecha"], "antes": antes.get("fecha", ""),
              "estrellas": t["estrellas"], "forks": t["forks"],
              "instalador": descargas(t, True), "otras": descargas(t, False),
              "versiones": [{"tag": r["tag"], "publicada": r["publicada"],
                             "instalador": descargas({"releases": [r]}, True)} for r in t["releases"]],
              "cambio": {k: t[k] - antes[k] for k in ("estrellas", "forks") if k in antes}
              | ({"instalador": descargas(t, True) - descargas(antes, True)} if antes else {}),
              "llegan_desde": t.get("llegan_desde") or {}}
    for clave in ("visitas", "clones"):
        dias: dict[str, int] = {}
        for toma in lista:
            for dia, par in ((toma.get(clave) or {}).get("por_dia") or {}).items():
                dias[dia] = max(dias.get(dia, 0), par[0])   # el día de la toma viene a medias: gana el mayor
        if dias:
            v = t.get(clave) or {}
            salida[clave] = {"dias14": v.get("total_14_dias"), "unicos14": v.get("unicos_14_dias"),
                             "acumulado": sum(dias.values()), "desde": min(dias)}
    return salida


def texto(lista: list[dict] | None = None) -> str:
    """La última toma en palabras y cuánto cambió desde la anterior."""
    lista = tomas() if lista is None else lista
    if not lista:
        return ("Aún no hay estadísticas guardadas." if repo() else
                "No está configurado: estadisticas_publicas.repo en equipo.yaml.")
    t, antes = lista[-1], (lista[-2] if len(lista) > 1 else None)

    def cambio(clave):
        return f" ({t[clave] - antes[clave]:+d})" if antes and clave in antes else ""
    lineas = [f"{t['repo']} · {t['fecha'][:16].replace('T', ' ')} · {len(lista)} toma(s) guardada(s)",
              f"Estrellas {t['estrellas']}{cambio('estrellas')} · forks {t['forks']}{cambio('forks')} · "
              f"observadores {t['observadores']}"]
    previas = _descargas(antes) if antes else {}
    for nombre, n in _descargas(t).items():
        extra = f" ({n - previas[nombre]:+d})" if nombre in previas else ""
        lineas.append(f"  {nombre}: {n} descargas{extra}")
    for clave, rotulo in (("visitas", "Visitas"), ("clones", "Clones")):
        if clave in t:
            v = t[clave]
            lineas.append(f"{rotulo} (14 días): {v['total_14_dias']} · {v['unicos_14_dias']} únicos")
    if t.get("llegan_desde"):
        lineas.append("Llegan desde: " + ", ".join(f"{k} {v}" for k, v in t["llegan_desde"].items()))
    return "\n".join(lineas)
