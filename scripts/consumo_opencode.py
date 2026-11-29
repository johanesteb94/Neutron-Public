"""Cuánto consumió OpenCode en un día: quién (Neutron o tu OpenCode local), qué modelo, cuántas
respuestas, tokens y dólares, y a qué hora llegó al límite gratis. Solo lee la base de OpenCode
(~/.local/share/opencode/opencode.db); no toca nada.

Uso: .venv\\Scripts\\python.exe scripts\\consumo_opencode.py [AAAA-MM-DD]   (por defecto, hoy)
"""

import collections
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path

BASE = Path.home() / ".local" / "share" / "opencode" / "opencode.db"


def medir(dia: dt.date, base: Path = BASE) -> dict:
    inicio = dt.datetime.combine(dia, dt.time()).timestamp() * 1000
    fin = inicio + 86_400_000
    c = sqlite3.connect(f"file:{base.as_posix()}?mode=ro", uri=True)
    carpetas = dict(c.execute("select id, directory from session_v2"))
    filas = collections.defaultdict(lambda: {"respuestas": 0, "entrada": 0, "salida": 0, "cache": 0, "usd": 0.0})
    tareas = collections.defaultdict(float)
    limite = None
    for sesion, t, data in c.execute("select session_id, time_created, data from session_message "
                                     "where time_created >= ? and time_created < ? order by time_created",
                                     (inicio, fin)):
        d = json.loads(data)
        if (d.get("error") or {}).get("type") == "provider.free-limit" and limite is None:
            limite = dt.datetime.fromtimestamp(t / 1000).strftime("%H:%M")
        tok = d.get("tokens")
        if not tok:
            continue
        m = d.get("model") or {}
        modelo = f"{m.get('providerID')}/{m.get('modelID') or m.get('id')}" if isinstance(m, dict) else str(m)
        carpeta = carpetas.get(sesion, "")
        quien = "Neutron" if "worktrees" in carpeta else "OpenCode local"
        f = filas[(quien, modelo)]
        f["respuestas"] += 1
        f["entrada"] += tok.get("input", 0) or 0
        f["salida"] += tok.get("output", 0) or 0
        f["cache"] += (tok.get("cache") or {}).get("read", 0) or 0
        f["usd"] += d.get("cost", 0) or 0
        if quien == "Neutron":
            tareas[Path(carpeta).name] += d.get("cost", 0) or 0
    return {"filas": dict(filas), "tareas": dict(tareas), "limite_gratis": limite}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    dia = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date.today()
    r = medir(dia)
    print(f"OpenCode el {dia}:")
    for (quien, modelo), f in sorted(r["filas"].items()):
        print(f"  {quien:14} {modelo:45} {f['respuestas']:4} resp  entrada {f['entrada']:>9,}  "
              f"salida {f['salida']:>8,}  caché {f['cache']:>11,}  {f['usd']:.2f} USD")
    if r["tareas"]:
        total = sum(r["tareas"].values())
        print(f"  Tareas de Neutron: {len(r['tareas'])}, {total:.2f} USD, "
              f"{total / len(r['tareas']):.2f} USD por tarea en promedio")
    print(f"  Límite gratis de OpenCode: {'alcanzado a las ' + r['limite_gratis'] if r['limite_gratis'] else 'no se alcanzó'}")


if __name__ == "__main__":
    main()
