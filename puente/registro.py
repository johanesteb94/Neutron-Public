"""Registro de tareas, eventos, aprobaciones y consultas (datos/tareas.db).

Lo escriben el servidor MCP y el panel, que son procesos distintos: SQLite en
modo WAL deja leer mientras otro escribe."""

import json
import sqlite3
from datetime import datetime

from .config import DATOS

ESQUEMA = """
CREATE TABLE IF NOT EXISTS tareas (
  id INTEGER PRIMARY KEY, proyecto TEXT, creada TEXT, terminada TEXT,
  tipo TEXT, titulo TEXT, ejecutor TEXT, modelo TEXT, intento INTEGER DEFAULT 1,
  tokens_entrada INTEGER DEFAULT 0, tokens_salida INTEGER DEFAULT 0,
  tokens_ahorrados INTEGER DEFAULT 0, costo_usd REAL DEFAULT 0,
  estado TEXT, aprobada INTEGER, especificacion TEXT, resumen TEXT, notas TEXT,
  sesion TEXT, directorio TEXT
);
CREATE TABLE IF NOT EXISTS eventos (
  id INTEGER PRIMARY KEY, tarea_id INTEGER, hora TEXT, texto TEXT
);
CREATE TABLE IF NOT EXISTS aprobaciones (
  id INTEGER PRIMARY KEY, creada TEXT, tarea_id INTEGER, proyecto TEXT,
  titulo TEXT, detalle TEXT, opciones TEXT, estado TEXT DEFAULT 'pendiente',
  decision TEXT, resuelta TEXT
);
CREATE TABLE IF NOT EXISTS consultas (
  id INTEGER PRIMARY KEY, proyecto TEXT, fecha TEXT, asesor TEXT,
  tema TEXT, archivo TEXT, decision TEXT
);
CREATE TABLE IF NOT EXISTS corridas (
  id INTEGER PRIMARY KEY, tarea_id INTEGER, inicio TEXT, fin TEXT, comando TEXT,
  estado TEXT DEFAULT 'corriendo', codigo INTEGER, segundos REAL, salida TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS artefactos (
  id INTEGER PRIMARY KEY, tarea_id INTEGER, corrida_id INTEGER, tipo TEXT, nombre TEXT,
  ruta TEXT, base TEXT, sha256 TEXT, tamano INTEGER, creado TEXT, actualizado TEXT,
  estado TEXT DEFAULT 'listo', origen TEXT, notas TEXT,
  UNIQUE (tarea_id, base, ruta)
);
"""
# Columnas que llegaron después: se agregan a las bases que ya existen.
NUEVAS = {"tareas": {"diff": "TEXT", "archivos": "TEXT", "repo": "TEXT", "rama": "TEXT",
                      "base": "TEXT",      # commit del que partió el worktree (para ver dependencias nuevas)
                      "origen": "TEXT",    # quién la pidió: claude | dueno
                      "modo": "TEXT",      # desarrollo | informacion
                      "llevar": "INTEGER",  # al quedar revisada, traerla sola al proyecto (casilla de «Pedir»)
                      "commit_proyecto": "TEXT"},  # el commit con que llegó al proyecto (para «Publicado»)
          # Lo que Neutron ejecuta si el dueño aprueba con la primera opción, p. ej.
          # {"tipo": "publicar", "proyecto": "mi-app"}: «Por aprobar» con un clic (2026-10-26).
          "aprobaciones": {"accion": "TEXT"}}


def ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _migrar(con) -> None:
    """Cambios de datos que ya no se hacen con columnas nuevas.

    Versión 1 (2026-10-26): antes, el origen del dueño se guardaba con otro nombre.
    Las tareas viejas pasan a «dueno» y de ahí en adelante ese es el único valor.
    Se ejecuta una sola vez por base (PRAGMA user_version), no en cada arranque.
    """
    if con.execute("PRAGMA user_version").fetchone()[0] >= 1:
        return
    con.execute("UPDATE tareas SET origen = 'dueno' WHERE origen IS NOT NULL "
                "AND origen NOT IN ('claude', 'opencode', 'dueno')")
    con.execute("PRAGMA user_version = 1")
    con.commit()


def conectar(ruta=None) -> sqlite3.Connection:
    con = sqlite3.connect(ruta or DATOS / "tareas.db", timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(ESQUEMA)
    for tabla, columnas in NUEVAS.items():
        existentes = {f["name"] for f in con.execute(f"PRAGMA table_info({tabla})")}
        for col, tipo in columnas.items():
            if col not in existentes:
                con.execute(f"ALTER TABLE {tabla} ADD COLUMN {col} {tipo}")
    _migrar(con)
    return con


def _filas(cur) -> list[dict]:
    return [dict(f) for f in cur.fetchall()]


def nueva_tarea(con, *, proyecto, tipo, titulo, ejecutor, modelo="", especificacion="",
                directorio="", estado="en_curso") -> int:
    cur = con.execute(
        "INSERT INTO tareas (proyecto, creada, tipo, titulo, ejecutor, modelo, especificacion,"
        " directorio, estado) VALUES (?,?,?,?,?,?,?,?,?)",
        (proyecto, ahora(), tipo, titulo, ejecutor, modelo, especificacion, directorio, estado))
    con.commit()
    return cur.lastrowid


def actualizar_tarea(con, tarea_id: int, **campos) -> None:
    if not campos:
        return
    if campos.get("estado") and campos["estado"] != "en_curso":
        campos.setdefault("terminada", ahora())
    columnas = ", ".join(f"{k} = ?" for k in campos)
    con.execute(f"UPDATE tareas SET {columnas} WHERE id = ?", (*campos.values(), tarea_id))
    con.commit()


def evento(con, tarea_id: int, texto: str) -> None:
    con.execute("INSERT INTO eventos (tarea_id, hora, texto) VALUES (?,?,?)",
                (tarea_id, datetime.now().strftime("%H:%M:%S"), texto))
    con.commit()


def tarea(con, tarea_id: int) -> dict | None:
    f = con.execute("SELECT * FROM tareas WHERE id = ?", (tarea_id,)).fetchone()
    return dict(f) if f else None


def eventos(con, tarea_id: int) -> list[dict]:
    return _filas(con.execute("SELECT hora, texto FROM eventos WHERE tarea_id = ? ORDER BY id", (tarea_id,)))


def tareas(con, limite=50, estado=None) -> list[dict]:
    if estado:
        return _filas(con.execute("SELECT * FROM tareas WHERE estado = ? ORDER BY id DESC LIMIT ?", (estado, limite)))
    return _filas(con.execute("SELECT * FROM tareas ORDER BY id DESC LIMIT ?", (limite,)))


def nueva_corrida(con, tarea_id: int, comando: str) -> int:
    cur = con.execute("INSERT INTO corridas (tarea_id, inicio, comando) VALUES (?,?,?)", (tarea_id, ahora(), comando))
    con.commit()
    return cur.lastrowid


def actualizar_corrida(con, corrida_id: int, **campos) -> None:
    columnas = ", ".join(f"{k} = ?" for k in campos)
    con.execute(f"UPDATE corridas SET {columnas} WHERE id = ?", (*campos.values(), corrida_id))
    con.commit()


def corridas(con, tarea_id: int) -> list[dict]:
    """De la más reciente a la más vieja."""
    return _filas(con.execute("SELECT * FROM corridas WHERE tarea_id = ? ORDER BY id DESC", (tarea_id,)))


def guardar_artefacto(con, *, tarea_id, tipo, nombre, ruta, base, sha256, tamano, origen,
                      corrida_id=None, notas=None) -> int:
    """Uno por (tarea, base, ruta): registrarlo otra vez actualiza su hash y lo deja «listo».
    Las versiones anteriores quedan en las tareas anteriores (cada reintento es otra tarea)."""
    previo = con.execute("SELECT id FROM artefactos WHERE tarea_id = ? AND base = ? AND ruta = ?",
                         (tarea_id, base, ruta)).fetchone()
    if previo:
        con.execute("UPDATE artefactos SET tipo = ?, sha256 = ?, tamano = ?, actualizado = ?, estado = 'listo',"
                    " corrida_id = COALESCE(?, corrida_id), notas = COALESCE(?, notas) WHERE id = ?",
                    (tipo, sha256, tamano, ahora(), corrida_id, notas, previo["id"]))
        con.commit()
        return previo["id"]
    cur = con.execute(
        "INSERT INTO artefactos (tarea_id, corrida_id, tipo, nombre, ruta, base, sha256, tamano, creado, actualizado,"
        " origen, notas) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (tarea_id, corrida_id, tipo, nombre, ruta, base, sha256, tamano, ahora(), ahora(), origen, notas))
    con.commit()
    return cur.lastrowid


def actualizar_artefacto(con, artefacto_id: int, **campos) -> None:
    campos.setdefault("actualizado", ahora())
    columnas = ", ".join(f"{k} = ?" for k in campos)
    con.execute(f"UPDATE artefactos SET {columnas} WHERE id = ?", (*campos.values(), artefacto_id))
    con.commit()


def artefacto(con, artefacto_id: int) -> dict | None:
    f = con.execute("SELECT * FROM artefactos WHERE id = ?", (artefacto_id,)).fetchone()
    return dict(f) if f else None


def artefactos(con, tarea_id: int) -> list[dict]:
    return _filas(con.execute("SELECT * FROM artefactos WHERE tarea_id = ? ORDER BY id", (tarea_id,)))


def pedir_aprobacion(con, *, titulo, detalle, opciones, proyecto="", tarea_id=None, accion=None) -> int:
    cur = con.execute(
        "INSERT INTO aprobaciones (creada, tarea_id, proyecto, titulo, detalle, opciones, accion) VALUES (?,?,?,?,?,?,?)",
        (ahora(), tarea_id, proyecto, titulo, detalle, json.dumps(opciones, ensure_ascii=False),
         json.dumps(accion, ensure_ascii=False) if accion else None))
    con.commit()
    return cur.lastrowid


def resolver_aprobacion(con, aprobacion_id: int, decision: str) -> bool:
    f = con.execute("SELECT opciones, estado FROM aprobaciones WHERE id = ?", (aprobacion_id,)).fetchone()
    if not f or f["estado"] != "pendiente" or decision not in json.loads(f["opciones"]):
        return False
    con.execute("UPDATE aprobaciones SET estado = 'resuelta', decision = ?, resuelta = ? WHERE id = ?",
                (decision, ahora(), aprobacion_id))
    con.commit()
    return True


def aprobacion(con, aprobacion_id: int) -> dict | None:
    f = con.execute("SELECT * FROM aprobaciones WHERE id = ?", (aprobacion_id,)).fetchone()
    if not f:
        return None
    a = dict(f)
    a["opciones"] = json.loads(a["opciones"])
    a["accion"] = json.loads(a["accion"]) if a.get("accion") else None
    return a


def aprobaciones(con, solo_pendientes=False) -> list[dict]:
    sql = "SELECT * FROM aprobaciones" + (" WHERE estado = 'pendiente'" if solo_pendientes else "") + " ORDER BY id DESC LIMIT 50"
    filas = _filas(con.execute(sql))
    for f in filas:
        f["opciones"] = json.loads(f["opciones"])
    return filas


def registrar_consulta(con, *, proyecto, asesor, tema, archivo, decision) -> int:
    cur = con.execute("INSERT INTO consultas (proyecto, fecha, asesor, tema, archivo, decision) VALUES (?,?,?,?,?,?)",
                      (proyecto, ahora(), asesor, tema, archivo, decision))
    con.commit()
    return cur.lastrowid


def consultas(con) -> list[dict]:
    return _filas(con.execute("SELECT * FROM consultas ORDER BY id DESC LIMIT 50"))


def costos(con) -> dict:
    por_ejecutor = _filas(con.execute(
        "SELECT ejecutor, COUNT(*) AS tareas, SUM(estado = 'correcta') AS correctas,"
        " SUM(costo_usd) AS costo, SUM(tokens_ahorrados) AS ahorrados FROM tareas"
        " WHERE creada >= date('now', '-30 day') AND tipo NOT IN ('consulta', 'auditoria')"  # no aciertan ni fallan
        " GROUP BY ejecutor ORDER BY tareas DESC"))
    por_proyecto = _filas(con.execute(
        "SELECT proyecto, COUNT(*) AS tareas, SUM(costo_usd) AS costo FROM tareas"
        " WHERE creada >= date('now', 'start of month') GROUP BY proyecto ORDER BY tareas DESC"))
    total = con.execute("SELECT COALESCE(SUM(tokens_ahorrados),0) FROM tareas").fetchone()[0]
    return {"por_ejecutor": por_ejecutor, "por_proyecto": por_proyecto, "tokens_ahorrados": total}
