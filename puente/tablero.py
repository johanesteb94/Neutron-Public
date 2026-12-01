"""Tablero de trabajo compartido (datos/tareas.db, tablas tablero y tablero_notas).

Lo comparten Claude, OpenCode (por el MCP de Neutron), la API de Claude y el dueño sobre el
mismo Neutron. Cada pendiente dice quién lo tomó, qué se hizo y qué falta, en notas, para
que cualquiera pueda partir de lo que hay. Además queda escrito en TABLERO.md, que se lee
sin Neutron: se regenera después de cada cambio.

Cajones (2026-11-30, ideas de dsh-superagent de DeepSeek y de los sprints de Flowplan): un pendiente abierto está en
«Esta semana» (máximo LIMITE_SEMANA: el límite es lo que obliga a cerrar), en la lista normal o en «Ideas», que no
cuenta como deuda. Cada pendiente dice de qué proyecto es (Neutron por omisión). `quietos()` propone lo que lleva
DIAS_QUIETO sin moverse para pasarlo a Ideas o descartarlo; lo decide el dueño (`revisar`).
"""

import hashlib
import json
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from . import privacidad, registro
from .config import RAIZ

ESTADOS = ("pendiente", "tomada", "hecha", "bloqueada", "descartada")
ABIERTOS = ("pendiente", "tomada", "bloqueada")
CAJONES = ("semana", "", "ideas")  # «Esta semana», la lista normal, «Ideas»
LIMITE_SEMANA = 5
DIAS_QUIETO = 21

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
    _con_cajon(con)
    con.commit()
    return con


# Los nombres con los que Neutron se nombra a sí mismo en el catálogo: sus pendientes van a «Neutron» ("").
PROPIOS = {"orquestador", "neutron", "neutron-dev"}


def _nombres_proyectos() -> list[str]:
    """Los proyectos registrados en este equipo (proyectos.yaml), sin Neutron; el más largo primero."""
    try:
        nombres = {str(n).lower() for n in privacidad.proyectos()} - PROPIOS
    except Exception:
        return []
    return sorted(nombres, key=len, reverse=True)


def proyecto_de(etiqueta: str, titulo: str) -> str:
    """El proyecto de un pendiente por su etiqueta o su título («[mi-tienda] …»), entre los proyectos registrados;
    si no nombra ninguno, Neutron (""). Antes eran dos nombres fijos: un proyecto nuevo nunca tenía los suyos."""
    texto = f"{etiqueta} {titulo[:40]}".lower()
    for nombre in _nombres_proyectos():
        if re.search(rf"(?<![\w-]){re.escape(nombre)}(?![\w])", texto):
            return nombre
    return ""


def _con_cajon(con) -> None:
    """Columnas cajon y proyecto (2026-11-30). Al crearlas, cada pendiente toma su proyecto por la etiqueta."""
    columnas = {f["name"] for f in con.execute("PRAGMA table_info(tablero)")}
    if "cajon" not in columnas:
        con.execute("ALTER TABLE tablero ADD COLUMN cajon TEXT DEFAULT ''")
    if "proyecto" not in columnas:
        con.execute("ALTER TABLE tablero ADD COLUMN proyecto TEXT DEFAULT ''")
        for f in con.execute("SELECT id, etiqueta, titulo FROM tablero").fetchall():
            p = proyecto_de(f["etiqueta"] or "", f["titulo"] or "")
            if p:
                con.execute("UPDATE tablero SET proyecto = ? WHERE id = ?", (p, f["id"]))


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


CAMPOS_VIAJAN = ("titulo", "detalle", "etiqueta", "prioridad", "estado", "quien", "cajon", "proyecto")


def _campo(it: dict, k: str):
    """Un campo del tablero del otro equipo; uno que aún no tiene cajon ni proyecto los trae vacíos."""
    v = it.get(k)
    return ("" if v is None else v) if k in ("cajon", "proyecto") else v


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
                (*(_campo(it, k) for k in CAMPOS_VIAJAN[:6]), it.get("creada"), it.get("actualizada"),
                 it["uid"])).lastrowid
            con.execute("UPDATE tablero SET cajon = ?, proyecto = ? WHERE id = ?",
                        (_campo(it, "cajon"), _campo(it, "proyecto") or proyecto_de(it.get("etiqueta") or "",
                                                                                     it.get("titulo") or ""), item_id))
            cambios.append(f"#{item_id} nuevo: {it['titulo']}")
            tocados.append((item_id, it))
        else:
            item_id = local["id"]
            if ((it.get("actualizada") or "") > (local["actualizada"] or "")
                    and any(_campo(it, k) != local[k] for k in CAMPOS_VIAJAN if k in it)):
                campos = [k for k in CAMPOS_VIAJAN if k in it]
                con.execute(f"UPDATE tablero SET {', '.join(f'{k} = ?' for k in campos)}, actualizada = ? "
                            "WHERE id = ?", (*(_campo(it, k) for k in campos), it["actualizada"], item_id))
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


def agregar(titulo, detalle="", etiqueta="", prioridad=2, depende_de="", autor="claude", proyecto=None,
            cajon="") -> int:
    """Da de alta un pendiente y deja una nota «creada por …». Devuelve su id. Sin proyecto, sale de la etiqueta
    o el título (Neutron si no dice otro); cajon «ideas» lo deja fuera de la lista de deuda."""
    if not titulo or not str(titulo).strip():
        raise ValueError("Falta el título")
    prioridad = int(prioridad)
    if prioridad not in (1, 2, 3):
        raise ValueError("prioridad: 1 (alta), 2 (media) o 3 (baja)")
    if cajon not in ("", "ideas"):
        raise ValueError("Un pendiente nuevo va a la lista o a «ideas»; a «Esta semana» se pasa con mover()")
    proyecto = _nombre_proyecto(proyecto if proyecto is not None else proyecto_de(etiqueta, titulo))
    con = conectar()
    cur = con.execute(
        "INSERT INTO tablero (titulo, detalle, etiqueta, prioridad, estado, depende_de, creada, actualizada,"
        " cajon, proyecto) VALUES (?,?,?,?, 'pendiente', ?, ?, ?, ?, ?)",
        (titulo, detalle, etiqueta, prioridad, str(depende_de), registro.ahora(), registro.ahora(), cajon, proyecto))
    con.commit()
    item_id = cur.lastrowid
    _nota_en(con, item_id, autor, f"creada por {autor}")
    exportar_md()
    return item_id


def _nombre_proyecto(p) -> str:
    p = str(p or "").strip().lower()
    return "" if p in ("neutron", "neutron-dev") else p


def _orden_cajon(c) -> int:
    return {"semana": 0, "": 1, "ideas": 2}.get(c or "", 1)


def listar(estado=None, proyecto=None, cajon=None) -> list[dict]:
    """Los pendientes con sus notas: primero «Esta semana», luego la lista, al final «Ideas»; dentro, de mayor a
    menor prioridad. Sin estado, todos. Con proyecto («neutron» o vacío es Neutron) o cajon, solo esos."""
    con = conectar()
    if estado:
        filas = con.execute("SELECT * FROM tablero WHERE estado = ? ORDER BY prioridad, id",
                            (estado,)).fetchall()
    else:
        filas = con.execute("SELECT * FROM tablero ORDER BY prioridad, id").fetchall()
    items = [dict(f) for f in filas]
    if proyecto is not None:
        items = [i for i in items if (i.get("proyecto") or "") == _nombre_proyecto(proyecto)]
    if cajon is not None:
        items = [i for i in items if (i.get("cajon") or "") == cajon]
    items.sort(key=lambda i: _orden_cajon(i.get("cajon")))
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


def mover(id, cajon, autor) -> dict:
    """Pasa un pendiente abierto a «semana», a la lista ("") o a «ideas». A «Esta semana» caben LIMITE_SEMANA:
    para meter otro hay que cerrar o sacar uno (es lo que obliga a terminar)."""
    if cajon not in CAJONES:
        raise ValueError("cajón: semana, ideas o vacío (la lista)")
    con = conectar()
    item = _uno(con, id)
    if item is None:
        raise ValueError(f"No existe #{id} en el tablero")
    if item["estado"] not in ABIERTOS:
        raise ValueError(f"#{id} está {item['estado']}: solo se mueve lo abierto")
    if (item.get("cajon") or "") == cajon:
        return item
    if cajon == "semana":
        ya = [f["id"] for f in con.execute("SELECT id FROM tablero WHERE cajon = 'semana' AND estado IN "
                                           "('pendiente','tomada','bloqueada')")]
        if len(ya) >= LIMITE_SEMANA:
            raise ValueError(f"«Esta semana» ya tiene {LIMITE_SEMANA} ({', '.join('#' + str(i) for i in ya)}): "
                             "cierra o saca uno antes de meter otro")
    _poner(con, id, cajon=cajon)
    nombre = {"semana": "Esta semana", "": "la lista", "ideas": "Ideas"}[cajon]
    _nota_en(con, id, autor, f"pasada a {nombre} por {autor}")
    exportar_md()
    return _uno(con, id)


def _ultimo_movimiento(con, item) -> str:
    n = con.execute("SELECT MAX(fecha) FROM tablero_notas WHERE item_id = ?", (item["id"],)).fetchone()[0]
    return max(n or "", item.get("actualizada") or "", item.get("creada") or "")


def quietos(dias: int = DIAS_QUIETO, ahora: datetime | None = None) -> list[dict]:
    """Lo pendiente que lleva `dias` sin notas ni cambios, fuera de «Esta semana» y de «Ideas»: lo que la revisión
    propone pasar a Ideas o descartar. Lo tomado y lo bloqueado no: alguien lo tiene."""
    limite = ((ahora or datetime.now()) - timedelta(days=dias)).isoformat(timespec="seconds")
    con = conectar()
    salida = []
    for f in con.execute("SELECT * FROM tablero WHERE estado = 'pendiente' AND IFNULL(cajon,'') = '' "
                         "ORDER BY id").fetchall():
        item = dict(f)
        ultimo = _ultimo_movimiento(con, item)
        if ultimo and ultimo < limite:
            item["ultimo"] = ultimo[:10]
            salida.append(item)
    return salida


def _archivo_revision() -> Path:
    from .config import DATOS
    return DATOS / "tablero_revision.json"


def toca_revision(ahora: datetime | None = None, dias: int = 7) -> bool:
    """¿Pasó una semana desde la última revisión y hay algo quieto? Para avisar en pendientes() y el panel."""
    try:
        ultima = datetime.fromisoformat(json.loads(_archivo_revision().read_text(encoding="utf-8"))["fecha"])
    except (OSError, ValueError, KeyError):
        ultima = None
    if ultima and (ahora or datetime.now()) - ultima < timedelta(days=dias):
        return False
    return bool(quietos(ahora=ahora))


def revisar(ids, accion: str, autor: str) -> list[str]:
    """La revisión semanal: pasa a Ideas («ideas»), descarta («descartar») o deja en la lista («seguir», que anota
    que se revisó y la saca de los quietos) los pendientes `ids`. Guarda la fecha. Una línea por pendiente."""
    if accion not in ("ideas", "descartar", "seguir"):
        raise ValueError("acción: ideas, descartar o seguir")
    hecho = []
    for i in [int(x) for x in ids]:
        try:
            if accion == "ideas":
                mover(i, "ideas", autor)
            elif accion == "descartar":
                cerrar(i, autor, "descartada en la revisión semanal: llevaba semanas quieta", "descartada")
            else:
                nota(i, autor, "revisada: sigue en la lista")
            hecho.append(f"#{i}: {accion}")
        except ValueError as e:
            hecho.append(f"#{i}: {e}")
    try:
        _archivo_revision().write_text(json.dumps({"fecha": datetime.now().isoformat(timespec="seconds")}),
                                       encoding="utf-8")
    except OSError:
        pass
    return hecho


def resumen() -> dict:
    """Los números que cambian lo que uno hace: cuántos hay en cada cajón, cuántos quietos y el ritmo de las
    últimas 4 semanas (creados contra cerrados): si entra más de lo que sale, la lista crece."""
    con = conectar()
    abiertos = [dict(f) for f in con.execute("SELECT id, cajon FROM tablero WHERE estado IN "
                                              "('pendiente','tomada','bloqueada')")]
    desde = (datetime.now() - timedelta(days=28)).isoformat(timespec="seconds")
    creados = con.execute("SELECT COUNT(*) FROM tablero WHERE creada >= ?", (desde,)).fetchone()[0]
    cerrados = con.execute("SELECT COUNT(*) FROM tablero WHERE estado IN ('hecha','descartada') AND actualizada >= ?",
                           (desde,)).fetchone()[0]
    return {"semana": sum((i["cajon"] or "") == "semana" for i in abiertos), "limite_semana": LIMITE_SEMANA,
            "lista": sum((i["cajon"] or "") == "" for i in abiertos),
            "ideas": sum((i["cajon"] or "") == "ideas" for i in abiertos),
            "quietos": len(quietos()), "creados_28_dias": creados, "cerrados_28_dias": cerrados,
            "toca_revision": toca_revision()}


def siguiente(quien=None) -> dict | None:
    """El pendiente listo para tomar: primero lo de «Esta semana», luego la lista (nunca Ideas); dentro, el de
    prioridad más alta cuyas dependencias están hechas."""
    con = conectar()
    filas = con.execute("SELECT * FROM tablero WHERE estado = 'pendiente' AND IFNULL(cajon,'') != 'ideas' "
                        "ORDER BY prioridad, id").fetchall()
    filas = sorted(filas, key=lambda f: _orden_cajon(f["cajon"]))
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
    grupos = [("Esta semana", [i for i in items if i["estado"] in ABIERTOS and i.get("cajon") == "semana"]),
              *((estado.capitalize(), [i for i in items if i["estado"] == estado and not
                                       (estado in ABIERTOS and i.get("cajon") in ("semana", "ideas"))])
                for estado in ESTADOS),
              ("Ideas", [i for i in items if i["estado"] in ABIERTOS and i.get("cajon") == "ideas"])]
    for nombre, grupo in grupos:
        lineas.append(f"## {nombre} ({len(grupo)})")
        lineas.append("")
        if not grupo:
            lineas.append("_nada_")
            lineas.append("")
            continue
        for i in grupo:
            etq = f"[{i['etiqueta']}] " if i["etiqueta"] else ""
            deps = _ids(i["depende_de"])
            espera = f" · espera a {', '.join('#' + str(d) for d in deps)}" if deps else ""
            proy = f" · {i['proyecto']}" if i.get("proyecto") else ""
            lineas.append(f"- **#{i['id']}** {etq}{i['titulo']} — "
                          f"{i['quien'] or 'sin asignar'}{proy}{espera}")
            if i["detalle"]:
                lineas.append(_sangrar(i["detalle"], "  "))
            for n in i["notas"]:
                lineas.append(_sangrar(f"- [{n['fecha']}] {n['autor']}: {n['texto']}", "  "))
            lineas.append("")
    ruta.write_text("\n".join(lineas), encoding="utf-8")
    return ruta


def _sangrar(texto: str, prefijo: str) -> str:
    """Cada renglón con sangría: una nota con «## …» ya no abre una sección falsa en TABLERO.md."""
    return "\n".join(prefijo + r if r.strip() else r for r in str(texto).splitlines())
