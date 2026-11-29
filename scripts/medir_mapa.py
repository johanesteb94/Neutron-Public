"""Mide cuánto lee una tarea con el mapa del proyecto y sin él (tablero #21 y #40).

Hace las mismas preguntas de «dónde está» con el mismo modelo, en pedidos de información que no cambian
nada, y guarda en datos/medicion_mapa.jsonl lo que gastó cada una según opencode.db. Consume cupo de Go:
una pasada son 12 pedidos. Uso: python scripts/medir_mapa.py [correr|vagas|resumen]
"""

import json
import shutil
import sqlite3
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from puente import laboratorio, registro  # noqa: E402
from puente.config import CONFIG  # noqa: E402

SALIDA = RAIZ / "datos" / "medicion_mapa.jsonl"
BASE_OPENCODE = Path.home() / ".local" / "share" / "opencode" / "opencode.db"
MODELO = "go/deepseek-v4-pro"
PREGUNTAS = [
    ("¿En qué archivo y función se impide que un proyecto solo_local salga a la nube?", ["exigir_nube"]),
    ("¿Qué función corta una tarea cuando se pasa de turnos o de archivos, y en qué archivo está?", ["_motivo_exceso"]),
    ("¿Dónde se cambia un modelo deepseek por su equivalente del plan de OpenCode Go?", ["preferido"]),
    ("¿Quién escribe el archivo que dice de qué commit es el .exe y quién lo lee para decidir si abrirlo?",
     ["construir_app", "Neutron-app.bat"]),
    ("¿Qué impide que una página web abierta en el navegador apruebe una acción del panel?", ["_origen_local"]),
    ("¿Qué script decide qué archivos entran a la copia pública y cómo lo decide?", ["publicar.py", "ls-files"]),
]


PREGUNTAS_VAGAS = [
    ("¿Qué parte del programa impide que el trabajo de una IA afecte la carpeta del usuario antes de revisarlo?", ["aislamiento"]),
    ("Cuando un asistente gratis deja de contestar, ¿qué parte decide pasarle el trabajo a otro?", ["laboratorio"]),
    ("¿Qué parte pone un límite al dinero que se puede consumir?", ["gasto.py"]),
    ("Al probar lo que construyó una IA, ¿qué parte evita que use internet o demasiada memoria?", ["jaula"]),
    ("¿Qué parte pasa lo aprobado a la versión en uso y vuelve atrás si algo sale mal?", ["productivo"]),
]


# Resultado del 2026-11-02 con go/deepseek-v4-pro, muestra chica: obligar a abrir el mapa subió los tokens nuevos 37 %
# (51 208 a 70 131) con los mismos aciertos; opcional, no se abrió en ninguna de 5 preguntas vagas.


def gasto_real(sesion: str) -> dict:
    """Tokens por tipo y lecturas de la sesión, de la base de OpenCode (solo lectura)."""
    con = sqlite3.connect(f"file:{BASE_OPENCODE}?mode=ro", uri=True)
    total = {"nuevos": 0, "cache": 0, "salida": 0, "razonamiento": 0, "turnos": 0, "lecturas": 0, "busquedas": 0, "mapa": 0}
    for (dato,) in con.execute("SELECT data FROM session_message WHERE session_id = ? AND type = 'assistant'", (sesion,)):
        m = json.loads(dato)
        t = m.get("tokens") or {}
        total["nuevos"] += t.get("input", 0)
        total["cache"] += (t.get("cache") or {}).get("read", 0)
        total["salida"] += t.get("output", 0)
        total["razonamiento"] += t.get("reasoning", 0)
        total["turnos"] += 1
        for p in m.get("content") or []:
            if p.get("type") != "tool":
                continue
            entrada = (p.get("state") or {}).get("input") or {}
            if "read" in (str(p.get("name")), str(p.get("tool"))):
                total["lecturas"] += 1
                total["mapa"] += ".neutron" in str(entrada.get("filePath") or entrada.get("path"))
            else:
                total["busquedas"] += 1
    return total


def una(condicion: str, pregunta: str, claves: list[str]) -> dict:
    CONFIG["opencode"]["mapa"] = condicion == "con_mapa"
    if condicion == "sin_mapa":
        shutil.rmtree(RAIZ / ".neutron", ignore_errors=True)
    con = registro.conectar()
    tid = laboratorio.delegar_inicio(str(RAIZ), f"{pregunta}\n\nResponde en tres líneas o menos, con archivo y función. "
                                     "No cambies nada.", f"Medición mapa ({condicion})", MODELO, modo="informacion")
    r = laboratorio.delegar_correr(tid)
    t = registro.tarea(con, r.get("tarea_id") or tid)
    respuesta = t.get("resumen") or ""
    fila = {"condicion": condicion, "pregunta": pregunta, "tarea": t["id"], "modelo": t["modelo"], "estado": t["estado"],
            "acierto": all(c.lower() in respuesta.lower() for c in claves), "respuesta": respuesta[:500],
            **gasto_real(t["sesion"])}
    registro.actualizar_tarea(con, t["id"], estado="descartada")  # ni se revisa ni cuenta como acierto del ejecutor
    with open(SALIDA, "a", encoding="utf-8") as f:
        f.write(json.dumps(fila, ensure_ascii=False) + "\n")
    return fila


def resumen() -> None:
    vagas = {p for p, _ in PREGUNTAS_VAGAS}
    filas = [json.loads(linea) for linea in SALIDA.read_text(encoding="utf-8").splitlines()]
    filas = [f for f in filas if (f["pregunta"] in vagas) == (sys.argv[1:] == ["vagas"])]
    for condicion in ("sin_mapa", "con_mapa"):
        g = [f for f in filas if f["condicion"] == condicion]
        if g:
            campos = ("nuevos", "cache", "salida", "razonamiento", "turnos", "lecturas", "busquedas", "mapa")
            print(condicion, f"n={len(g)} aciertos={sum(f['acierto'] for f in g)}", {k: sum(f[k] for f in g) for k in campos})


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] != ["resumen"]:
        for i, (pregunta, claves) in enumerate(PREGUNTAS_VAGAS if sys.argv[1:] == ["vagas"] else PREGUNTAS):
            # Se alterna quién va primero: la caché del servidor no debe favorecer siempre a la misma.
            for condicion in (("sin_mapa", "con_mapa") if i % 2 == 0 else ("con_mapa", "sin_mapa")):
                f = una(condicion, pregunta, claves)
                print(condicion, f["tarea"], f["estado"], f["acierto"], f["nuevos"], f["cache"], f["turnos"], f["lecturas"], flush=True)
    resumen()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
