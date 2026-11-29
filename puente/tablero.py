"""Tablero de trabajo compartido (datos/tareas.db, tablas tablero y tablero_notas).

Lo comparten Claude, OpenCode (por el MCP de Neutron), la API de Claude y el dueño sobre el
mismo Neutron. Cada pendiente dice quién lo tomó, qué se hizo y qué falta, en notas, para
que cualquiera pueda partir de lo que hay. Además queda escrito en TABLERO.md, que se lee
sin Neutron: se regenera después de cada cambio.
"""

import hashlib
import re
import sqlite3
from pathlib import Path

from . import privacidad, registro
from .config import RAIZ

ESTADOS = ("pendiente", "tomada", "hecha", "bloqueada", "descartada")

ESQUEMA = """
CREATE TABLE IF NOT EXISTS tablero (
  id INTEGER PRIMARY KEY,
  titulo TEXT NOT NULL,
  detalle TEXT DEFAULT '',
  etiqueta TEXT DEFAULT '',
  prioridad INTEGER DEFAULT 2,
  estado TEXT DEFAULT 'pendiente',
  quien TEXT DEFAULT '',
  depende_de TEXT DEFAULT '',
  tarea_id INTEGER,
  creada TEXT,
  actualizada TEXT
);
CREATE TABLE IF NOT EXISTS tablero_notas (
  id INTEGER PRIMARY KEY,
  item_id INTEGER,
  autor TEXT,
  texto TEXT,
  fecha TEXT
);
"""

# Lo primero que dice TABLERO.md, para que un agente sin Neutron sepa de dónde sale.
CABECERA = ("Se genera solo desde Neutron (puente/tablero.py): no lo edites a mano; "
            "usa el panel o las herramientas tablero_* del MCP")


def conectar():
    """La conexión de registro con las tablas del tablero (se crean si no existen)."""
    con = registro.conectar()
    con.executescript(ESQUEMA)
    _con_uid(con)
    con.commit()
    return con


def _huella(*partes) -> str:
    return hashlib.sha1("|".join(str(p or "") for p in partes).encode("utf-8")).hexdigest()[:16]


def _con_uid(con) -> None:
    """Cada pendiente y cada nota con una identidad que no depende del número de este equipo: con ella se
    fusiona el tablero con el del otro equipo (encuentro.py), donde el mismo pendiente puede tener otro
    número. Sale de lo que no cambia (creación y título; en las notas, su pendiente, fecha, autor y texto),
    así que dos copias del mismo tablero dan las mismas."""
    for tabla in ("tablero", "tablero_notas"):
        if "uid" not in {f["name"] for f in con.execute(f"PRAGMA table_info({tabla})")}:
            con.execute(f"ALTER TABLE {tabla} ADD COLUMN uid TEXT")
    for f in con.execute("SELECT id, creada, titulo FROM tablero WHERE uid IS NULL").fetchall():
        con.execute("UPDATE tablero SET uid = ? WHERE id = ?", (_huella(f["creada"], f["titulo"]), f["id"]))
    for f in con.execute("SELECT n.id, t.uid AS item, n.fecha, n.autor, n.texto FROM tablero_notas n "
                         "JOIN tablero t ON t.id = n.item_id WHERE n.uid IS NULL").fetchall():
        con.execute("UPDATE tablero_notas SET uid = ? WHERE id = ?",
                    (_huella(f["item"], f["fecha"], f["autor"], f["texto"]), f["id"]))


CAMPOS_VIAJAN = ("titulo", "detalle", "etiqueta", "prioridad", "estado", "quien")


def a_json() -> dict:
    """Todo el tablero para llevarlo al otro equipo: dependencias por uid, no por número."""
    con = conectar()
    uid_de = {f["id"]: f["uid"] for f in con.execute("SELECT id, uid FROM tablero")}
    items = []
    for f in con.execute("SELECT * FROM tablero ORDER BY id").fetchall():
        notas = [dict(n) for n in con.execute("SELECT uid, autor, texto, fecha FROM tablero_notas "
                                              "WHERE item_id = ? ORDER BY id", (f["id"],))]
        items.append({k: f[k] for k in CAMPOS_VIAJAN + ("uid", "creada", "actualizada")} |
                     {"depende_de": [uid_de[i] for i in _ids(f["depende_de"]) if i in uid_de], "notas": notas})
    return {"version": 1, "items": items}


def fusionar(datos: dict) -> list[str]:
    """Trae el tablero del otro equipo sin pisar lo de aquí: lo que no existe se agrega (con un número de
    este equipo), de un pendiente que existe gana la versión con `actualizada` más reciente, y las notas se
    suman (nunca se borra nada). Devuelve una línea por cambio."""
    con = conectar()
    locales = {f["uid"]: dict(f) for f in con.execute("SELECT * FROM tablero").fetchall()}
    cambios, notas_nuevas, tocados = [], 0, []
    for it in datos.get("items", []):
        local = locales.get(it["uid"])
        if local is None:
            item_id = con.execute(
                "INSERT INTO tablero (titulo, detalle, etiqueta, prioridad, estado, quien, depende_de, creada,"
                " actualizada, uid) VALUES (?,?,?,?,?,?,'',?,?,?)",
                (*(it.get(k) for k in CAMPOS_VIAJAN), it.get("creada"), it.get("actualizada"), it["uid"])).lastrowid
            cambios.append(f"#{item_id} nuevo: {it['titulo']}")
            tocados.append((item_id, it))
        else:
            item_id = local["id"]
            if ((it.get("actualizada") or "") > (local["actualizada"] or "")
                    and any(it.get(k) != local[k] for k in CAMPOS_VIAJAN)):
                con.execute(f"UPDATE tablero SET {', '.join(f'{k} = ?' for k in CAMPOS_VIAJAN)}, actualizada = ? "
                            "WHERE id = ?", (*(it.get(k) for k in CAMPOS_VIAJAN), it["actualizada"], item_id))
                cambios.append(f"#{item_id} al día: {it['titulo']} ({it.get('estado')})")
                tocados.append((item_id, it))
        conocidas = {n["uid"] for n in con.execute("SELECT uid FROM tablero_notas WHERE item_id = ?", (item_id,))}
        for n in it.get("notas", []):
            if n["uid"] not in conocidas:
                con.execute("INSERT INTO tablero_notas (item_id, autor, texto, fecha, uid) VALUES (?,?,?,?,?)",
                            (item_id, n.get("autor"), n.get("texto"), n.get("fecha"), n["uid"]))
                notas_nuevas += 1
    numero = {f["uid"]: f["id"] for f in con.execute("SELECT id, uid FROM tablero")}
    for item_id, it in tocados:  # sus dependencias, con los números de aquí
        deps = ",".join(str(numero[u]) for u in it.get("depende_de", []) if u in numero)
        con.execute("UPDATE tablero SET depende_de = ? WHERE id = ?", (deps, item_id))
    con.commit()
    if notas_nuevas:
        cambios.append(f"{notas_nuevas} nota(s) nueva(s)")
    if cambios:
        exportar_md()
    return cambios


def _notas(con, item_id) -> list[dict]:
    filas = con.execute("SELECT id, autor, texto, fecha FROM tablero_notas "
                        "WHERE item_id = ? ORDER BY id", (item_id,)).fetchall()
    return [dict(f) for f in filas]


def _uno(con, item_id) -> dict | None:
    f = con.execute("SELECT * FROM tablero WHERE id = ?", (item_id,)).fetchone()
    if not f:
        return None
    item = dict(f)
    item["notas"] = _notas(con, item_id)
    return item


def _ids(depende_de) -> list[int]:
    """Los ids de los que depende un pendiente, en orden y sin huecos."""
    if not depende_de:
        return []
    return [int(x) for x in str(depende_de).split(",") if str(x).strip()]


def _faltantes(con, item) -> list[int]:
    """Las dependencias que aún no están hechas (o que no existen)."""
    faltan = []
    for dep in _ids(item["depende_de"]):
        d = con.execute("SELECT estado FROM tablero WHERE id = ?", (dep,)).fetchone()
        if not d or d["estado"] != "hecha":
            faltan.append(dep)
    return faltan


def _nota_en(con, item_id, autor, texto) -> None:
    con.execute("INSERT INTO tablero_notas (item_id, autor, texto, fecha) VALUES (?,?,?,?)",
                (item_id, autor, texto, registro.ahora()))
    con.commit()


def _poner(con, item_id, **campos) -> None:
    """Actualiza columnas y deja constancia de la hora (quien lo exporta, escribe TABLERO.md)."""
    campos.setdefault("actualizada", registro.ahora())
    columnas = ", ".join(f"{k} = ?" for k in campos)
    con.execute(f"UPDATE tablero SET {columnas} WHERE id = ?", (*campos.values(), item_id))
    con.commit()


def agregar(titulo, detalle="", etiqueta="", prioridad=2, depende_de="", autor="claude") -> int:
    """Da de alta un pendiente y deja una nota «creada por …». Devuelve su id."""
    if not titulo or not str(titulo).strip():
        raise ValueError("Falta el título")
    prioridad = int(prioridad)
    if prioridad not in (1, 2, 3):
        raise ValueError("prioridad: 1 (alta), 2 (media) o 3 (baja)")
    con = conectar()
    cur = con.execute(
        "INSERT INTO tablero (titulo, detalle, etiqueta, prioridad, estado, depende_de, creada, actualizada)"
        " VALUES (?,?,?,?, 'pendiente', ?, ?, ?)",
        (titulo, detalle, etiqueta, prioridad, str(depende_de), registro.ahora(), registro.ahora()))
    con.commit()
    item_id = cur.lastrowid
    _nota_en(con, item_id, autor, f"creada por {autor}")
    exportar_md()
    return item_id


def listar(estado=None) -> list[dict]:
    """Los pendientes con sus notas en orden. Sin estado, todos; de mayor a menor prioridad."""
    con = conectar()
    if estado:
        filas = con.execute("SELECT * FROM tablero WHERE estado = ? ORDER BY prioridad, id",
                            (estado,)).fetchall()
    else:
        filas = con.execute("SELECT * FROM tablero ORDER BY prioridad, id").fetchall()
    items = [dict(f) for f in filas]
    for item in items:
        item["notas"] = _notas(con, item["id"])
    return items


def tomar(id, quien) -> dict:
    """Marca un pendiente como tomado. Solo si sigue pendiente y sus dependencias están hechas."""
    con = conectar()
    item = _uno(con, id)
    if item is None:
        raise ValueError(f"No existe #{id} en el tablero")
    if item["estado"] != "pendiente":
        if item["estado"] == "tomada":
            raise ValueError(f"#{id} ya está tomada: la toma {item['quien'] or 'alguien'} "
                             f"desde {item['actualizada']}")
        raise ValueError(f"#{id} está {item['estado']}: no se puede tomar")
    faltan = _faltantes(con, item)
    if faltan:
        raise ValueError("espera a " + ", ".join(f"#{d}" for d in faltan))
    _poner(con, id, estado="tomada", quien=quien)
    exportar_md()
    return _uno(con, id)


def nota(id, autor, texto) -> None:
    """Deja una nota (qué se hizo, qué falta) en un pendiente."""
    if not str(texto).strip():
        raise ValueError("La nota no puede estar vacía")
    con = conectar()
    if not _uno(con, id):
        raise ValueError(f"No existe #{id} en el tablero")
    _nota_en(con, id, autor, texto)
    exportar_md()


def cerrar(id, autor, resumen, estado="hecha") -> None:
    """Cierra un pendiente como hecha, bloqueada o descartada; el resumen queda como nota."""
    if estado not in ("hecha", "bloqueada", "descartada"):
        raise ValueError(f"estado: hecha, bloqueada o descartada (no «{estado}»)")
    con = conectar()
    if not _uno(con, id):
        raise ValueError(f"No existe #{id} en el tablero")
    _poner(con, id, estado=estado)
    _nota_en(con, id, autor, resumen)
    exportar_md()


def liberar(id, autor) -> None:
    """Vuelve a pendiente un pendiente tomado (o cerrado), con una nota que lo explica."""
    con = conectar()
    if not _uno(con, id):
        raise ValueError(f"No existe #{id} en el tablero")
    _poner(con, id, estado="pendiente", quien="")
    _nota_en(con, id, autor, f"liberada por {autor}")
    exportar_md()


def siguiente(quien=None) -> dict | None:
    """El pendiente listo para tomar: el de prioridad más alta cuyas dependencias están hechas."""
    con = conectar()
    filas = con.execute("SELECT * FROM tablero WHERE estado = 'pendiente' "
                        "ORDER BY prioridad, id").fetchall()
    for f in filas:
        item = dict(f)
        if not _faltantes(con, item):
            item["notas"] = _notas(con, item["id"])
            return item
    return None


def _documentos(con, estado: str, proyecto: str = "") -> list[tuple]:
    """Lo que se puede buscar: (clave, estado, título, cuerpo). Con un estado, solo pendientes de ese estado; con un
    proyecto, solo sus tareas, sin descartadas ni el tablero, que mezcla proyectos."""
    if proyecto:
        return [(f"tarea {t['id']}", t["estado"], t["titulo"] or "", f"{t['especificacion'] or ''} {t['resumen'] or ''}")
                for t in con.execute("SELECT id, titulo, especificacion, resumen, estado FROM tareas "
                                     "WHERE proyecto = ? AND estado != 'descartada'", (proyecto,)).fetchall()]
    docs = []
    for i in con.execute("SELECT id, titulo, detalle, estado FROM tablero").fetchall():
        if not estado or i["estado"] == estado:
            notas = " ".join(n["texto"] for n in _notas(con, i["id"]))
            docs.append((f"#{i['id']}", i["estado"], i["titulo"], f"{i['detalle'] or ''} {notas}"))
    if estado:
        return docs
    ocultos = set()
    if privacidad.cliente_nube():  # lo de un proyecto solo_local no llega a un cliente de nube
        ocultos = {n for n, c in privacidad.proyectos().items() if c.get("privacidad") == "solo_local"}
    for t in con.execute("SELECT id, titulo, especificacion, resumen, estado, proyecto FROM tareas").fetchall():
        if t["proyecto"] not in ocultos:
            docs.append((f"tarea {t['id']}", t["estado"], t["titulo"] or "", f"{t['especificacion'] or ''} {t['resumen'] or ''}"))
    return docs


def buscar(texto: str, estado: str = "", limite: int = 12, proyecto: str = "") -> list[dict]:
    """Busca por palabras, sin importar tildes, en pendientes con sus notas y en tareas (tablero #55). El índice se
    arma en memoria en cada búsqueda: son pocos cientos de filas, no se desincroniza y no viaja en la USB."""
    palabras = re.findall(r"\w+", texto)
    if not palabras:
        return []
    mem = sqlite3.connect(":memory:")
    # unicode61 con remove_diacritics: «busqueda» halla «búsqueda». porter es para inglés.
    mem.execute("CREATE VIRTUAL TABLE d USING fts5(clave UNINDEXED, estado UNINDEXED, titulo, cuerpo, "
                "tokenize='unicode61 remove_diacritics 2')")
    mem.executemany("INSERT INTO d VALUES (?, ?, ?, ?)", _documentos(conectar(), estado, proyecto))
    filas = []
    # Primero las que tienen todas las palabras; si no hay ninguna, las que tienen alguna.
    for union in (" ", " OR "):
        consulta = union.join(f'"{p}"*' for p in palabras)
        filas = mem.execute("SELECT clave, estado, titulo, snippet(d, 3, '«', '»', '…', 16) FROM d WHERE d MATCH ? "
                            "ORDER BY bm25(d, 0, 0, 5, 1) LIMIT ?", (consulta, limite)).fetchall()
        if filas:
            break
    mem.close()
    return [{"clave": c, "estado": e, "titulo": t, "fragmento": " ".join(f.split())} for c, e, t, f in filas]


def exportar_md(ruta=None) -> Path:
    """Escribe TABLERO.md agrupado por estado, con notas (fecha y autor) de cada pendiente."""
    ruta = Path(ruta) if ruta else RAIZ / "TABLERO.md"
    items = listar()
    lineas = [CABECERA, "", "# Tablero de trabajo", ""]
    for estado in ESTADOS:
        grupo = [i for i in items if i["estado"] == estado]
        lineas.append(f"## {estado.capitalize()} ({len(grupo)})")
        lineas.append("")
        if not grupo:
            lineas.append("_nada_")
            lineas.append("")
            continue
        for i in grupo:
            etq = f"[{i['etiqueta']}] " if i["etiqueta"] else ""
            deps = _ids(i["depende_de"])
            espera = f" · espera a {', '.join('#' + str(d) for d in deps)}" if deps else ""
            lineas.append(f"- **#{i['id']}** {etq}{i['titulo']} — "
                          f"{i['quien'] or 'sin asignar'}{espera}")
            if i["detalle"]:
                lineas.append(f"  {i['detalle']}")
            for n in i["notas"]:
                lineas.append(f"  - [{n['fecha']}] {n['autor']}: {n['texto']}")
            lineas.append("")
    ruta.write_text("\n".join(lineas), encoding="utf-8")
    return ruta
