"""Evidencia de las tareas de código: qué se pidió, cómo se intentó y cómo terminó.

Una ficha por tarea terminada y un resumen de conclusiones que solo habla cuando hay datos: cada conclusión
cita los ids de las tareas que la sostienen, para poder comprobarla. Sin modelo y sin red: solo SQLite y las
mismas reglas que usa `salud`. Sirve para aprender qué encargos, modelos y orígenes funcionan y cuáles no.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta

from . import contrato, registro
from .salud import _motivo

# Estados que no cuentan: la tarea sigue viva, en espera, se descartó a mano o quedó a medias para retomarla.
# (2026-12-04: con los datos reales, pausada y retomada caían como fallos con motivo «otro».)
_EXCLUIDOS = ("en_curso", "en_cola", "descartada", "pausada", "retomada")
# El intento que falla deja «reintentada en la tarea N»: así se arma la cadena de un mismo PEDIDO. Medido el
# 2026-12-04: contado por intento, un paso gratis que falla y luego sale con Go aparecía como fallo.
_RE_REINTENTO = re.compile(r"reintentada en la tarea (\d+)")
# Estados que cuentan como «sirvió»: salió algo que se puede usar o revisar.
_SIRVIERON = ("correcta", "por_revisar")

_RE_TERMINO = re.compile(r"terminó en ([\d.]+) s")
_RE_VERIFICACION = re.compile(r"^\s*VERIFICACI[OÓ]N\s*:", re.I | re.M)


def _pct(parte: int, total: int) -> int:
    return round(100 * parte / total) if total else 0


def _ids(lista: list[dict]) -> list[int]:
    """Los ids que sostienen un grupo: los de cada ficha o, si es un pedido, los de toda su cadena."""
    return sorted({i for f in lista for i in f.get("ids", [f["id"]])})


def ficha(con, tarea_id: int) -> dict | None:
    """Lo que pasó con una tarea, en un solo diccionario. `None` si la tarea no existe.

    `sirvio` dice si el estado cuenta como bueno; cuando no, `motivo` explica el fallo con las palabras de
    `salud._motivo`. `segundos` es la última duración que dejó el ejecutor en sus eventos.
    """
    fila = con.execute("SELECT * FROM tareas WHERE id = ?", (tarea_id,)).fetchone()
    if not fila:
        return None
    t = dict(fila)
    textos = [e["texto"] for e in con.execute(
        "SELECT texto FROM eventos WHERE tarea_id = ? ORDER BY id", (tarea_id,))]
    sirvio = t.get("estado") in _SIRVIERON
    segundos = None
    for texto_evento in textos:
        encontrado = _RE_TERMINO.search(texto_evento)
        if encontrado:
            segundos = float(encontrado.group(1))
    especificacion = t.get("especificacion") or ""
    permitidos = contrato.permitidos(especificacion) or []
    return {
        "id": t["id"],
        "proyecto": t.get("proyecto") or "",
        "origen": t.get("origen") or "desconocido",
        "modelo": t.get("modelo") or "",
        "intento": t.get("intento") or 1,
        "estado": t.get("estado") or "",
        "sirvio": sirvio,
        "motivo": "" if sirvio else _motivo(textos),
        "segundos": segundos,
        "tokens": (t.get("tokens_entrada") or 0) + (t.get("tokens_salida") or 0),
        "usd": round(t.get("costo_usd") or 0.0, 4),
        "encargo_chars": len(especificacion),
        "archivos_permitidos": len(permitidos),
        "con_verificacion": bool(_RE_VERIFICACION.search(especificacion)),
    }


def fichas(con, dias: int = 30, ahora: datetime | None = None) -> list[dict]:
    """Las fichas de las tareas de código creadas en los últimos `dias`, de la más vieja a la más nueva.

    Se excluyen las que siguen en curso, en cola o se descartaron: todavía no dicen nada.
    """
    desde = ((ahora or datetime.now()) - timedelta(days=dias)).isoformat(timespec="seconds")
    marcas = ", ".join("?" * len(_EXCLUIDOS))
    ids = [f["id"] for f in con.execute(
        f"SELECT id FROM tareas WHERE tipo = 'codigo' AND creada >= ? AND estado NOT IN ({marcas}) ORDER BY id",
        (desde, *_EXCLUIDOS))]
    lista = [f for f in (ficha(con, i) for i in ids) if f]
    # Cada ficha sabe a qué pedido pertenece: el primer intento de su cadena de reintentos.
    padre: dict[int, int] = {}
    if lista:
        for tid, texto_evento in con.execute(
                "SELECT tarea_id, texto FROM eventos WHERE tarea_id >= ? AND texto LIKE 'reintentada en la tarea%'",
                (lista[0]["id"],)):
            m = _RE_REINTENTO.search(texto_evento)
            if m:
                padre[int(m.group(1))] = tid
    for f in lista:
        raiz, vistos = f["id"], set()
        while raiz in padre and raiz not in vistos:
            vistos.add(raiz)
            raiz = padre[raiz]
        f["pedido"] = raiz
    return lista


def por_pedido(lista: list[dict]) -> list[dict]:
    """Un renglón por PEDIDO (la cadena de reintentos): la ficha del primer intento, `sirvio` si alguno sirvió,
    `intentos` y los `ids` de toda la cadena. Así se mide lo que la persona vive, no cada escalón."""
    grupos: dict[int, list[dict]] = {}
    for f in lista:
        grupos.setdefault(f.get("pedido", f["id"]), []).append(f)
    salida = []
    for raiz, grupo in sorted(grupos.items()):
        primero = min(grupo, key=lambda f: f["id"])
        salida.append(primero | {"id": raiz, "sirvio": any(f["sirvio"] for f in grupo),
                                 "intentos": len(grupo), "ids": _ids(grupo)})
    return salida


def conclusiones(lista: list[dict], minimo: int = 4) -> list[dict]:
    """Lo que los datos dejan afirmar, sin exagerar: cada grupo necesita al menos `minimo` fichas.

    Cada conclusión trae `texto` y `tareas`: los ids de TODAS las fichas del grupo que la sostiene.
    Si no hay datos suficientes, devuelve una lista vacía (mejor callar que inventar).
    """
    salida: list[dict] = []
    # (a) y (b) se miden por PEDIDO (lo que la persona vive); (c) y (d), por intento (lo que hace cada modelo).
    pedidos = por_pedido(lista)
    if len(pedidos) >= minimo and len(pedidos) < len(lista):
        x, n = sum(f["sirvio"] for f in pedidos), len(pedidos)
        y, m = sum(f["sirvio"] for f in lista), len(lista)
        salida.append({
            "texto": (f"Por pedido sirvieron {x} de {n} ({_pct(x, n)} %); contado por intento parecían "
                      f"{y} de {m} ({_pct(y, m)} %): los reintentos rescatan pedidos."),
            "tareas": _ids(pedidos),
        })

    # (a) ¿Ayuda declarar los archivos permitidos en el encargo?
    con_permitidos = [f for f in pedidos if f["archivos_permitidos"]]
    sin_permitidos = [f for f in pedidos if not f["archivos_permitidos"]]
    if len(con_permitidos) >= minimo and len(sin_permitidos) >= minimo:
        x, n = sum(f["sirvio"] for f in con_permitidos), len(con_permitidos)
        y, m = sum(f["sirvio"] for f in sin_permitidos), len(sin_permitidos)
        salida.append({
            "texto": (f"Con archivos permitidos sirvieron {x} de {n} ({_pct(x, n)} %); "
                      f"sin ellos, {y} de {m} ({_pct(y, m)} %)."),
            "tareas": _ids(con_permitidos + sin_permitidos),
        })

    # (b) ¿Cambia algo según quién lo pidió?
    por_origen: dict[str, list[dict]] = {}
    for f in pedidos:
        por_origen.setdefault(f["origen"], []).append(f)
    for origen in sorted(por_origen):
        grupo = por_origen[origen]
        if len(grupo) < minimo:
            continue
        x, n = sum(f["sirvio"] for f in grupo), len(grupo)
        salida.append({
            "texto": f"Cuando lo pidió {origen}, sirvieron {x} de {n} ({_pct(x, n)} %).",
            "tareas": _ids(grupo),
        })

    # (c) ¿Un modelo acierta más que otro? Solo si hay al menos dos con datos suficientes.
    por_modelo: dict[str, list[dict]] = {}
    for f in lista:
        por_modelo.setdefault(f["modelo"] or "?", []).append(f)
    con_datos = {nombre: grupo for nombre, grupo in por_modelo.items() if len(grupo) >= minimo}
    if len(con_datos) >= 2:
        orden = sorted(con_datos.items(),
                       key=lambda kv: (sum(f["sirvio"] for f in kv[1]) / len(kv[1]), kv[0]))
        mejor, grupo_mejor = orden[-1]
        peor, grupo_peor = orden[0]
        x1, n1 = sum(f["sirvio"] for f in grupo_mejor), len(grupo_mejor)
        x2, n2 = sum(f["sirvio"] for f in grupo_peor), len(grupo_peor)
        salida.append({
            "texto": (f"{mejor} sirvió {x1} de {n1} ({_pct(x1, n1)} %); "
                      f"{peor}, {x2} de {n2} ({_pct(x2, n2)} %)."),
            "tareas": _ids(grupo_mejor + grupo_peor),
        })

    fallos = [f for f in lista if not f["sirvio"]]
    # (e) ¿De quién son los fallos? Los del proveedor (cupo, modelo mudo) no dicen nada del encargo; los del encargo
    # (pruebas, nada cambiado) son los que la escalera ya no repite tras dos (tablero #4).
    if len(fallos) >= minimo:
        from .salud import DEL_ENCARGO
        del_encargo = [f for f in fallos if f["motivo"] in DEL_ENCARGO]
        x, n = len(del_encargo), len(fallos)
        salida.append({
            "texto": (f"De {n} intentos fallidos, {n - x} fueron del proveedor o del equipo (cupo, modelo que no "
                      f"responde, llave, Windows) y {x} del encargo (pruebas, nada cambiado, tiempo)."),
            "tareas": _ids(fallos),
        })

    # (d) ¿Cuál es el fallo que más se repite? Solo si explica una parte importante de los fallos.
    if fallos:
        motivo, cuantos = Counter(f["motivo"] for f in fallos).most_common(1)[0]
        if cuantos >= minimo and cuantos >= 0.3 * len(fallos):
            grupo = [f for f in fallos if f["motivo"] == motivo]
            salida.append({
                "texto": (f"El fallo más común es «{motivo}»: {cuantos} de {len(fallos)} fallos "
                          f"({_pct(cuantos, len(fallos))} %)."),
                "tareas": _ids(grupo),
            })

    return salida


def texto(lista: list[dict] | None = None, dias: int = 30) -> str:
    """Para el que pregunta por MCP o CLI: un renglón por conclusión, con los ids que la sostienen al final."""
    if lista is None:
        con = registro.conectar()
        try:
            lista = fichas(con, dias)
        finally:
            con.close()
    resumen = conclusiones(lista)
    if not resumen:
        return "Aún no hay suficientes tareas para concluir (mínimo 4 por grupo)."
    lineas = []
    for c in resumen:
        ids = c["tareas"]
        visibles = ", ".join(f"#{i}" for i in ids[:8])
        if len(ids) > 8:
            visibles += f" +{len(ids) - 8}"
        lineas.append(f"{c['texto']} [{visibles}]")
    return "\n".join(lineas)
