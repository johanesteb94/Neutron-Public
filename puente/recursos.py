"""Tu equipo: cuánto consume Neutron y el equipo, y cuánto se ha gastado, con semáforo.

Lo usan la herramienta `recursos()` del MCP y la tarjeta «Tu equipo» del panel (GET /api/recursos).
Medido a mano el 2026-11-06: Neutron entero ~850 MB (panel WebView2 347, OpenCode 264, app 132, MCP 66,
broker 42) y lo que más pesaba en el equipo eran otras aplicaciones. De las demás solo se dice el nombre
del ejecutable: nada de lo que hacen.
"""

import time

import httpx
import psutil

from . import colibri, cupos, gasto, laboratorio, local

OLLAMA_PS = "http://127.0.0.1:11434/api/ps"
GRUPOS = ("app", "opencode", "broker", "mcp", "ollama")
NOMBRES = {"app": "app y panel", "opencode": "OpenCode", "broker": "broker", "mcp": "MCP", "ollama": "Ollama"}
ICONO = {"verde": "🟢", "amarillo": "🟡", "rojo": "🔴"}


# 2026-11-18, medido: 2,8 s de cada medición se iban en ~200 procesos del sistema que niegan el acceso rápido;
# psutil cae entonces a proc_info, que fotografía TODOS los procesos (13 ms cada vez). Lo que tarda se guarda
# LENTO_TTL_S por (pid, nombre): su memoria no necesita frescura de 30 s. Los de Neutron se miden siempre.
LENTO_S = 0.004
LENTO_TTL_S = 300
_lentos: dict[tuple[int, str], tuple[float, int]] = {}


def _memoria(p) -> int:
    """Memoria privada en bytes (la que de verdad ocupa el proceso); rss si el sistema no la da."""
    clave = (p.pid, (getattr(p, "info", None) or {}).get("name") or "")
    guardado = _lentos.get(clave)
    if guardado and time.time() - guardado[0] < LENTO_TTL_S:
        return guardado[1]
    inicio = time.perf_counter()
    try:
        m = p.memory_info()
        valor = getattr(m, "private", 0) or m.rss
    except (psutil.Error, OSError):
        valor = 0
    if time.perf_counter() - inicio > LENTO_S:
        if len(_lentos) > 3000:
            _lentos.clear()
        _lentos[clave] = (time.time(), valor)
    return valor


PYTHON = ("python.exe", "pythonw.exe", "python")


def _linea(p) -> str:
    """La línea de comandos, solo de los Python (leerla de todos los procesos tardaba 17 s en Windows)."""
    if "cmdline" in p.info:
        return " ".join(p.info.get("cmdline") or []).lower()
    if (p.info.get("name") or "").lower() not in PYTHON:
        return ""
    try:
        p.info["cmdline"] = p.cmdline()
    except (psutil.Error, OSError):
        p.info["cmdline"] = []
    return " ".join(p.info["cmdline"]).lower()


def _grupo(p) -> str | None:
    nombre = (p.info.get("name") or "").lower()
    linea = _linea(p)
    if "puente.escritorio" in linea or nombre == "neutron.exe":
        return "app"
    if "puente.broker" in linea:
        return "broker"
    if "servidor_mcp.py" in linea or "neutron-mcp" in linea or nombre == "neutron-mcp.exe":
        return "mcp"
    if nombre.startswith("opencode"):
        return "opencode"
    if nombre in ("ollama.exe", "ollama"):
        return "ollama"
    return None


def _ollama() -> list[dict] | None:
    """Los modelos que Ollama tiene cargados; None si no responde."""
    try:
        r = local.get(OLLAMA_PS, timeout=2)
        r.raise_for_status()
        return [{"nombre": m.get("name", "?"), "vram_mb": round((m.get("size_vram") or 0) / 2**20),
                 "mb": round((m.get("size") or 0) / 2**20)} for m in r.json().get("models") or []]
    except (httpx.HTTPError, ValueError):
        return None


def _colibri(procesos) -> dict:
    """El motor local de modelos grandes (puente/colibri.py): si no se puede saber, que no tumbe la tarjeta."""
    try:
        return colibri.estado(procesos)
    except Exception:
        return {"instalado": False}


def _semaforo_ram(libre: float, total: float) -> str:
    fraccion = libre / total if total else 1
    return "rojo" if fraccion < 0.15 else "amarillo" if fraccion < 0.30 else "verde"


def _semaforo_gasto(g: dict) -> str:
    gastado, topes = g.get("gastado") or {}, g.get("topes") or {}
    usos = [gastado.get(p, 0) / topes[t] for p, t in (("hoy", "diario_usd"), ("mes", "mensual_usd")) if topes.get(t)]
    peor = max(usos, default=0)
    return "rojo" if peor >= 1 else "amarillo" if peor >= 0.8 else "verde"


def medir(procesos=None) -> dict:
    """Todo lo de la tarjeta, en un dict que se puede mandar como JSON."""
    if procesos is None:
        procesos = list(psutil.process_iter(["pid", "name"]))
    # El padre de cada uno, de una vez: pedirlo proceso por proceso tardaba 10 s con 590 procesos.
    mapa = getattr(psutil._psplatform, "ppid_map", None)
    padres = mapa() if mapa else {}
    padre = lambda p: p.info["ppid"] if "ppid" in p.info else padres.get(p.pid)
    memoria = {p.pid: _memoria(p) for p in procesos}
    grupos, contados, servidores_mcp = dict.fromkeys(GRUPOS, 0), set(), 0
    pids_mcp = {p.pid for p in procesos if _grupo(p) == "mcp"}
    for p in procesos:
        g = _grupo(p)
        if g:
            grupos[g] += memoria[p.pid]
            contados.add(p.pid)
            # El lanzador del .venv y su Python son dos procesos de un mismo servidor.
            if g == "mcp" and padre(p) not in pids_mcp:
                servidores_mcp += 1
    # Lo que cuelga de la app sin grupo propio (el WebView2 del panel) es de la app.
    hijos: dict[int, list[int]] = {}
    for p in procesos:
        hijos.setdefault(padre(p), []).append(p.pid)
    pendientes = [p.pid for p in procesos if _grupo(p) == "app"]
    while pendientes:
        for hijo in hijos.get(pendientes.pop(), []):
            if hijo not in contados:
                grupos["app"] += memoria[hijo]
                contados.add(hijo)
                pendientes.append(hijo)
    por_nombre: dict[str, int] = {}
    for p in procesos:
        nombre = p.info.get("name") or "?"
        por_nombre[nombre] = por_nombre.get(nombre, 0) + memoria[p.pid]
    top = sorted(por_nombre.items(), key=lambda x: -x[1])[:5]
    ram = psutil.virtual_memory()
    g = gasto.resumen()
    ahora = time.time()
    pausa = [{"modelo": m, "minutos": max(0, round((laboratorio.PAUSA_MUDO_S - (ahora - t)) / 60))}
             for m, t in sorted(laboratorio._mudos().items())]
    return {
        "ram": {"total_mb": round(ram.total / 2**20), "libre_mb": round(ram.available / 2**20)},
        "neutron": {k: round(v / 2**20) for k, v in grupos.items()} | {"servidores_mcp": servidores_mcp},
        "neutron_total_mb": round(sum(grupos.values()) / 2**20),
        "top": [{"nombre": n, "mb": round(b / 2**20)} for n, b in top],
        "ollama": _ollama(),
        "colibri": _colibri(procesos),
        "gasto": g,
        "en_pausa": pausa,
        "cupos": cupos.estado(),
        "semaforo": {"ram": _semaforo_ram(ram.available, ram.total), "gasto": _semaforo_gasto(g),
                     "cuotas": "amarillo" if pausa else "verde"},
    }


def _gb(mb: float) -> str:
    return f"{mb / 1024:.1f} GB".replace(".", ",") if mb >= 1024 else f"{mb:.0f} MB"


def texto(m: dict) -> str:
    """La tarjeta en palabras simples."""
    s, ram, n = m["semaforo"], m["ram"], m["neutron"]
    pct = round(100 * ram["libre_mb"] / ram["total_mb"]) if ram["total_mb"] else 0
    partes = [f"{NOMBRES[k]} {_gb(n[k])}" for k in GRUPOS if n.get(k)]
    if n.get("servidores_mcp", 0) > 1:
        partes = [p + (f" ({n['servidores_mcp']} servidores)" if p.startswith("MCP") else "") for p in partes]
    lineas = [f"{ICONO[s['ram']]} Memoria: libres {_gb(ram['libre_mb'])} de {_gb(ram['total_mb'])} ({pct} %)",
              f"Neutron usa {_gb(m['neutron_total_mb'])}: " + " · ".join(partes),
              "Lo que más memoria usa en el equipo: " + " · ".join(f"{t['nombre']} {_gb(t['mb'])}" for t in m["top"])]
    if m["ollama"] is None:
        lineas.append("Ollama apagado")
    elif not m["ollama"]:
        lineas.append("Ollama: sin modelos cargados")
    else:
        lineas.append("Ollama tiene cargado: " + ", ".join(
            f"{o['nombre']} ({_gb(o['vram_mb'])} en la GPU)" for o in m["ollama"]))
    g = m["gasto"]
    hoy, mes, topes = g["gastado"].get("hoy", 0), g["gastado"].get("mes", 0), g.get("topes") or {}
    lineas.append(f"{ICONO[s['gasto']]} Gasto: hoy US${hoy:.2f} de {topes.get('diario_usd', 0):.2f} · "
                  f"mes US${mes:.2f} de {topes.get('mensual_usd', 0):.2f}".replace(".", ","))
    if m["en_pausa"]:
        familias: dict[str, list[int]] = {}  # el plan Go entero se pausa junto: «go/* (8 modelos)»
        for p in m["en_pausa"]:
            familia = p["modelo"].split("/")[0] + "/*" if "/" in p["modelo"] else p["modelo"]
            familias.setdefault(familia, []).append(p["minutos"])
        lineas.append(f"{ICONO[s['cuotas']]} En pausa por cuota: " + ", ".join(
            (f"{f} ({len(ms)} modelos" if len(ms) > 1 else f"{f} (1 modelo") + f", faltan {max(ms)} min)"
            for f, ms in familias.items()))
    else:
        lineas.append("🟢 Ningún modelo en pausa por cuota")
    if m.get("cupos"):
        lineas.append("Raciones:\n" + cupos.texto(m["cupos"]))
    return "\n".join(lineas)
