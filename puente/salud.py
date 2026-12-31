"""Tablero de salud: cómo le va a Neutron de verdad, con su propio registro.

Sale de la medición del 2026-11-10 (83 de 257 intentos de código sirvieron, y casi ningún fallo era del código:
cupos, modelos que no responden y frenos). Sin estos números a la vista, la escalera se llena de peldaños que
nunca aciertan y nadie nota que la lentitud son las pruebas. Lo usan el panel (GET /api/salud) y `recursos()`.
"""

import re
import statistics
from collections import Counter
from datetime import datetime, timedelta

from . import registro

MOTIVOS = (  # en este orden: el primero que coincide
    # 2026-12-04 (evidencia.py con los datos reales): el 65 % de los fallos del mes salía «otro»; eran estos.
    ("el mensaje no se envió", re.compile(r"quedó escrito sin enviar", re.I)),
    ("la IA web no terminó a tiempo", re.compile(r"no terminó en \d+ s", re.I)),
    ("la IA web no devolvió archivos", re.compile(r"no devolvió ningún archivo", re.I)),
    ("error de Windows con rutas", re.compile(r"WinError", re.I)),
    # 2026-12-30 (evidencia con los datos reales: 46 % de los fallos del mes salía «otro»; eran estos).
    ("el encargo no cabe en la IA web", re.compile(r"ocupa [\d.,]+ caracteres", re.I)),
    ("la rechazó el dueño", re.compile(r"marcó fallida desde el panel", re.I)),
    ("se descartó a mano", re.compile(r"🗑 descartada", re.I)),
    ("cupo agotado", re.compile(r"limit|quota|balance|ración|cupo|saldo", re.I)),
    ("el modelo no respondió", re.compile(r"señal|no respondió", re.I)),
    ("cortada por leer sin avanzar", re.compile(r"turnos seguidos|presupuesto agotado|tope de", re.I)),
    ("no pasó las pruebas", re.compile(r"verificación terminó|✗ falló en", re.I)),
    ("no cambió nada", re.compile(r"no cambió ningún archivo", re.I)),
    ("se pasó del tiempo", re.compile(r"tiempo máximo", re.I)),
)


_SE_PARO = re.compile(r"terminó en \d(?:\.\d+)? s · 0 archivo")

# Los motivos que dicen algo del ENCARGO (o de cómo lo entendió el ejecutor). Los demás son del proveedor o del equipo
# (cupo, modelo mudo, llave, Windows, un encargo que no cabe en una IA web): no cuentan contra el encargo.
# Medido el 2026-12-30 con los 210 pedidos reales: contando los del proveedor, parar tras dos fallos habría perdido 10
# pedidos que al final salieron bien; contando solo estos, ninguno.
DEL_ENCARGO = ("no pasó las pruebas", "no cambió nada", "se pasó del tiempo", "cortada por leer sin avanzar",
               "la IA web no devolvió archivos", "la rechazó el dueño")
_AVISO_PROVEEDOR = re.compile(r"el proveedor dijo|prevent abuse|reached its|free usage", re.I)


def categoria(motivo: str) -> str:
    """El nombre del motivo de fallo (los de MOTIVOS), u «otro»."""
    return next((nombre for nombre, patron in MOTIVOS if patron.search(motivo or "")), "otro")


def del_encargo(motivo: str) -> bool:
    """¿Este fallo habla del encargo? (pruebas que fallan, nada cambiado, tiempo o lectura sin avanzar). Un aviso del
    proveedor dentro del motivo («no cambió ningún archivo (el proveedor dijo: …)») lo vuelve del proveedor."""
    return bool(motivo) and not _AVISO_PROVEEDOR.search(motivo) and categoria(motivo) in DEL_ENCARGO


def _motivo(eventos: list[str]) -> str:
    for texto in reversed(eventos):
        if any(s in texto for s in ("paso automático", "abortada", "presupuesto agotado", "falló", "no tiene saldo",
                                     "marcó fallida")):
            return categoria(texto)
    # Sin un evento de fallo: el ejecutor arrancó y se detuvo en segundos sin cambiar nada (medido 2026-12-04: la API
    # de DeepSeek, 0 de 9 en el mes, «terminó en 4 s · 0 archivo(s)»).
    if any(_SE_PARO.search(t) for t in eventos):
        return "se detuvo en segundos sin cambiar nada"
    if any("🗑 descartada" in t for t in eventos):  # solo si no hay otra causa: se descartó sin un fallo registrado
        return "se descartó a mano"
    return "otro"


def medir(dias: int = 30, ahora: datetime | None = None) -> dict:
    """Por modelo: intentos, cuántos sirvieron, minutos del ejecutor y tokens (medianas). Y por qué falla lo que
    falla. Solo tareas de código de los últimos `dias`; las descartadas a mano no cuentan."""
    desde = ((ahora or datetime.now()) - timedelta(days=dias)).isoformat(timespec="seconds")
    con = registro.conectar()
    tareas = [dict(f) for f in con.execute(
        "SELECT id, modelo, estado, tokens_entrada, tokens_salida, costo_usd FROM tareas "
        "WHERE tipo = 'codigo' AND creada >= ? AND estado NOT IN ('en_curso', 'en_cola', 'descartada')", (desde,))]
    eventos: dict[int, list[str]] = {}
    if tareas:
        for tid, texto in con.execute("SELECT tarea_id, texto FROM eventos WHERE tarea_id >= ? ORDER BY id",
                                      (min(t["id"] for t in tareas),)):
            eventos.setdefault(tid, []).append(texto)
    por_modelo: dict[str, dict] = {}
    motivos: Counter = Counter()
    pruebas = []
    for t in tareas:
        m = por_modelo.setdefault(t["modelo"] or "?", {"intentos": 0, "sirvieron": 0, "segundos": [], "tokens": [], "usd": 0.0})
        m["intentos"] += 1
        m["usd"] += t["costo_usd"] or 0
        sirvio = t["estado"] in ("correcta", "por_revisar")
        m["sirvieron"] += sirvio
        tokens = (t["tokens_entrada"] or 0) + (t["tokens_salida"] or 0)
        if tokens:
            m["tokens"].append(tokens)
        for texto in eventos.get(t["id"], []):
            a = re.search(r"terminó en ([\d.]+) s", texto)
            if a and float(a.group(1)) > 10:
                m["segundos"].append(float(a.group(1)))
            b = re.search(r"(?:pasó|falló) en ([\d.]+) s", texto)
            if b:
                pruebas.append(float(b.group(1)))
        if not sirvio:
            motivos[_motivo(eventos.get(t["id"], []))] += 1
    mediana = lambda v: round(statistics.median(v)) if v else 0
    modelos = sorted(({"modelo": nombre, "intentos": d["intentos"], "sirvieron": d["sirvieron"],
                       "pct": round(100 * d["sirvieron"] / d["intentos"]), "minutos": round(mediana(d["segundos"]) / 60, 1),
                       "tokens": mediana(d["tokens"]), "usd": round(d["usd"], 2)} for nombre, d in por_modelo.items()),
                     key=lambda x: -x["intentos"])
    total, bien = len(tareas), sum(m["sirvieron"] for m in modelos)
    return {"dias": dias, "intentos": total, "sirvieron": bien, "pct": round(100 * bien / total) if total else 0,
            "modelos": modelos, "motivos": dict(motivos.most_common()),
            "pruebas_min": round(mediana(pruebas) / 60, 1), "usd": round(sum(m["usd"] for m in modelos), 2)}


def consejos(m: dict) -> list[str]:
    """Lo que los números sugieren, en palabras simples. Pistas para el dueño, no cambios automáticos."""
    salida = []
    for x in m["modelos"]:
        if x["intentos"] >= 8 and x["pct"] <= 10:
            salida.append(f"{x['modelo']} acertó {x['sirvieron']} de {x['intentos']}: conviene sacarlo de la escalera.")
    fallos = sum(m["motivos"].values())
    if fallos and m["motivos"].get("cupo agotado", 0) >= 0.3 * fallos:
        salida.append("Casi un tercio de los fallos son por cupo agotado: reparte el trabajo o revisa las raciones.")
    if fallos and m["motivos"].get("cortada por leer sin avanzar", 0) >= 0.25 * fallos:
        salida.append("Muchas tareas se cortan por leer sin escribir: los encargos necesitan decir qué archivos y qué líneas.")
    if m["pruebas_min"] >= 5:
        salida.append(f"Cada corrida de pruebas tarda {m['pruebas_min']} min (mediana): es lo que más demora cada tarea.")
    return salida


def texto(m: dict | None = None) -> str:
    m = m or medir()
    if not m["intentos"]:
        return f"Sin tareas de código en los últimos {m['dias']} días."
    lineas = [f"Últimos {m['dias']} días: sirvieron {m['sirvieron']} de {m['intentos']} intentos ({m['pct']} %) · "
              f"US${m['usd']:.2f} · pruebas {m['pruebas_min']} min por corrida"]
    lineas += [f"- {x['modelo']}: {x['sirvieron']} de {x['intentos']} ({x['pct']} %) · {x['minutos']} min · "
               f"{x['tokens'] // 1000} mil tokens" for x in m["modelos"][:8]]
    if m["motivos"]:
        lineas.append("Por qué falla: " + ", ".join(f"{k} {v}" for k, v in m["motivos"].items()))
    return "\n".join(lineas + consejos(m))
