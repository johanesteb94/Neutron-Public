"""estrella.py — exporta la base analítica a un modelo estrella para Power BI.

Lee las tablas del contrato (`puente/analitica/__init__.py`) y escribe:

- `dim_pregunta`: una fila por pregunta (cerrada, abierta o medida).
- `dim_<columna>`: una fila por valor de cada columna con rol «dimension».
- `dim_categoria`: las categorías del libro de códigos.
- `hechos_respuesta`: una fila por respuesta a una pregunta cerrada o medida.
- `hechos_mencion`: una fila por mención codificada de una respuesta abierta.

Además deja `diccionario.md` (cada tabla y columna en palabras) y `calidad.md`
(los porcentajes calculados y los límites de lo que se puede concluir).

Las cifras las calcula este código, nunca un modelo. No usa la red.
"""

from __future__ import annotations

import datetime as _dt
import sqlite3
from decimal import Decimal
from pathlib import Path

from puente.analitica import (
    NO_APLICA,
    NO_RESPONDE,
    fuente_id as _id_fuente,
    likert_a_numero,
)

# Roles del diccionario que se convierten en preguntas del modelo estrella.
ROLES_PREGUNTA = ("pregunta_cerrada", "pregunta_abierta", "medida")
# Los que generan una fila en hechos_respuesta (la abierta va a hechos_mencion).
ROLES_RESPUESTA = ("pregunta_cerrada", "medida")
FORMATOS = ("parquet", "csv", "sqlite")

# Nombres que no puede usar una dimensión (chocarían con tablas del modelo).
_RESERVADAS = {"pregunta", "categoria", "respuesta", "mencion"}

# Qué significa cada columna generada, en palabras sencillas.
_DESC_COLUMNA = {
    "fuente_id": "Identificador corto de la fuente de donde sale la fila.",
    "fila": "Número de fila en el archivo de origen (1 es la primera fila de datos).",
    "pregunta_id": "Identificador corto de la pregunta.",
    "columna": "Nombre de la columna en el archivo de origen.",
    "tipo": "Tipo de dato de la columna (número, fecha, categoría, Likert, texto abierto…).",
    "rol": "Para qué sirve la columna en el análisis.",
    "descripcion": "Qué significa la columna, en palabras.",
    "valor_texto": "La respuesta tal como llegó, sin cambiarla.",
    "valor_num": ("Número de la respuesta (Likert o medida). Vacío si no aplica, no responde "
                  "o no se entiende."),
    "estado": ("Si la respuesta es un valor, no aplica, no responde o es desconocida "
               "(no está en la escala)."),
    "peso": "Cuánto representa esta fila en el total (1.0 cuando no hay pesos).",
    "categoria": "Categoría del libro de códigos (también «otro» o «ambiguo»).",
    "comprobada": "Si la cita de la respuesta existe en el texto original.",
    "origen": "Quién puso la categoría: «modelo» o «humano».",
    "libro": "Nombre del libro de códigos.",
    "libro_version": "Versión del libro de códigos (si cambia, se mide la deriva).",
    "valor": "El texto de la dimensión, tal como llegó.",
}

_DESC_TABLA = {
    "dim_pregunta": "Una fila por pregunta del formulario (su tipo, su rol y qué significa).",
    "dim_categoria": "Una fila por categoría del libro de códigos, con su libro y versión.",
    "hechos_respuesta": ("Una fila por respuesta de una pregunta cerrada o medida. Las respuestas "
                         "«no aplica» y «no responde» se conservan con su estado y sin número."),
    "hechos_mencion": ("Una fila por tema codificado en una respuesta abierta, con la categoría, "
                       "la cita comprobada y quién la puso."),
}


def _q(nombre: str) -> str:
    """Un nombre de tabla o columna entre comillas, para que SQL no lo confunda."""
    return '"' + str(nombre).replace('"', '""') + '"'


def _clave(valor) -> str:
    """El texto de una respuesta, en minúsculas y con espacios simples (igual que el contrato)."""
    return " ".join(str(valor or "").strip().lower().split())


def _numero(valor) -> tuple[float | None, str]:
    """(número, estado) de una columna «medida». No adivina: lo que no entiende es «desconocido»."""
    texto = _clave(valor)
    if texto in NO_APLICA:
        return None, "no_aplica"
    if texto in NO_RESPONDE:
        return None, "no_responde"
    limpio = texto.replace(" ", "")
    if "," in limpio and "." in limpio:      # 1.234,5 → 1234.5
        limpio = limpio.replace(".", "").replace(",", ".")
    else:
        limpio = limpio.replace(",", ".")
    try:
        return float(limpio), "valor"
    except ValueError:
        return None, "desconocido"


def _estado_texto(valor) -> str:
    """Estado de una respuesta cerrada que no es número (categoría): valor, no aplica o no responde."""
    texto = _clave(valor)
    if texto in NO_APLICA:
        return "no_aplica"
    if texto in NO_RESPONDE:
        return "no_responde"
    return "valor"


def _nombre_dim(columna: str, usados: set[str]) -> tuple[str, str]:
    """(tabla, columna_id) de una dimensión, sin chocar con otras ni con las reservadas."""
    base = _id_fuente(columna)
    if base in _RESERVADAS or base in usados:
        base = f"dim_{base}"
    usados.add(base)
    return f"dim_{base}", f"{base}_id"


def _porcentaje(parte, total) -> float:
    """Un porcentaje entre 0 y 100; 0.0 si no hay nada que contar."""
    return 0.0 if not total else 100.0 * parte / total


def _md(valor) -> str:
    """Un valor listo para una tabla Markdown (sin saltos de línea ni barras sueltas)."""
    return str(valor if valor is not None else "").replace("|", "\\|").replace("\n", " ")


def _ruta_sql(ruta: Path) -> str:
    """Una ruta para SQL de DuckDB (barras normales y comillas escapadas)."""
    return str(ruta).replace("\\", "/").replace("'", "''")


def _tipo_sqlite(tipo: str) -> str:
    """El tipo de una columna DuckDB traducido a SQLite."""
    tipo = (tipo or "").upper()
    if "INT" in tipo or tipo.startswith("BOOL"):
        return "INTEGER"
    if any(p in tipo for p in ("DOUBLE", "REAL", "DECIMAL", "FLOAT")):
        return "REAL"
    return "TEXT"


def _valor_sqlite(valor):
    """Un valor de Python que sqlite3 puede guardar sin sorpresas."""
    if isinstance(valor, bool):
        return int(valor)
    if isinstance(valor, Decimal):
        return float(valor)
    if isinstance(valor, (_dt.datetime, _dt.date)):
        return valor.isoformat()
    return valor


def _contar(con, tabla: str) -> int:
    """Cuántas filas tiene una tabla temporal."""
    return con.execute(f"SELECT count(*) FROM {_q(tabla)}").fetchone()[0]


def _construir(con, fid: str) -> tuple[list[tuple[str, str, str]], list[str], dict]:
    """Crea las tablas temporales del modelo y devuelve (dimensiones, avisos, datos de calidad)."""
    avisos: list[str] = []
    con.execute(
        "CREATE OR REPLACE TEMP TABLE _dic AS "
        "SELECT columna, tipo, rol, descripcion, n_vacios, n_distintos, ejemplos "
        "FROM diccionario WHERE fuente_id = ?",
        [fid],
    )
    dic = con.execute(
        "SELECT columna, tipo, rol, descripcion, n_vacios, n_distintos, ejemplos "
        "FROM _dic ORDER BY columna"
    ).fetchall()
    if not dic:
        avisos.append(f"La fuente «{fid}» no tiene diccionario: las tablas salen sin descripciones.")

    # Identificador corto de cada pregunta (y de cada columna codificada).
    pregunta_de: dict[str, str] = {}
    for columna, _tipo, rol, *_ in dic:
        if rol in ROLES_PREGUNTA:
            pregunta_de[columna] = _id_fuente(columna)
    for (columna,) in con.execute(
        "SELECT DISTINCT columna FROM codificacion WHERE fuente_id = ? ORDER BY columna", [fid]
    ).fetchall():
        pregunta_de.setdefault(columna, _id_fuente(columna))

    con.execute("CREATE OR REPLACE TEMP TABLE _pn (columna VARCHAR, pregunta_id VARCHAR)")
    if pregunta_de:
        con.executemany(
            "INSERT INTO _pn VALUES (?, ?)",
            sorted((c, p) for c, p in pregunta_de.items()),
        )

    # dim_pregunta: las tres clases de pregunta del diccionario.
    con.execute(
        "CREATE OR REPLACE TEMP TABLE dim_pregunta AS "
        "SELECT p.pregunta_id, d.columna, d.tipo, d.rol, COALESCE(d.descripcion, '') AS descripcion "
        "FROM _dic d JOIN _pn p USING (columna) "
        "WHERE d.rol IN (?, ?, ?) ORDER BY d.columna",
        list(ROLES_PREGUNTA),
    )

    # dim_<columna> de cada dimensión: id estable por orden alfabético del valor.
    dims: list[tuple[str, str, str, str]] = []
    usados: set[str] = set()
    # Una fecha con hora como dimensión daría casi una fila por respuesta: para Power BI, la dimensión es el DÍA
    # (los primeros 10 caracteres: AAAA-MM-DD o DD/MM/AAAA). La hora exacta sigue en celdas, con su procedencia.
    for columna, tipo in con.execute(
        "SELECT columna, tipo FROM _dic WHERE rol = 'dimension' ORDER BY columna"
    ).fetchall():
        tabla, id_col = _nombre_dim(columna, usados)
        expr = "left(valor, 10)" if tipo == "fecha" else "valor"
        con.execute(
            f"CREATE OR REPLACE TEMP TABLE {_q(tabla)} AS "
            f"SELECT row_number() OVER (ORDER BY valor) AS {_q(id_col)}, valor "
            f"FROM (SELECT DISTINCT {expr} AS valor FROM celdas "
            "      WHERE fuente_id = ? AND columna = ? AND valor IS NOT NULL) "
            f"ORDER BY {_q(id_col)}",
            [fid, columna],
        )
        dims.append((columna, tabla, id_col, tipo))

    # dim_categoria del libro de códigos.
    con.execute(
        "CREATE OR REPLACE TEMP TABLE dim_categoria AS "
        "SELECT categoria, libro, libro_version FROM codificacion "
        "WHERE fuente_id = ? GROUP BY categoria, libro, libro_version "
        "ORDER BY libro, libro_version, categoria",
        [fid],
    )

    # _resp: una fila por celda de pregunta cerrada o medida, ya clasificada.
    preguntas_resp = [(c, t) for c, t, r, *_ in dic if r in ROLES_RESPUESTA]
    con.execute(
        "CREATE OR REPLACE TEMP TABLE _resp (fuente_id VARCHAR, fila BIGINT, columna VARCHAR, "
        "valor_texto VARCHAR, valor_num DOUBLE, estado VARCHAR)"
    )
    desconocidos: dict[str, int] = {}
    if preguntas_resp:
        columnas = [c for c, _t in preguntas_resp]
        tipos = dict(preguntas_resp)
        marcas = ", ".join("?" for _ in columnas)
        filas = con.execute(
            "SELECT fuente_id, fila, columna, valor FROM celdas "
            f"WHERE fuente_id = ? AND columna IN ({marcas}) ORDER BY fila, columna",
            [fid, *columnas],
        ).fetchall()
        registros = []
        for origen, fila, columna, valor in filas:
            if tipos[columna] == "likert":
                numero, estado = likert_a_numero(valor)
            elif tipos[columna] == "numero":
                numero, estado = _numero(valor)
            else:
                numero, estado = None, _estado_texto(valor)
            if estado == "desconocido":
                desconocidos[columna] = desconocidos.get(columna, 0) + 1
            registros.append((origen, fila, columna, valor, numero, estado))
        con.executemany("INSERT INTO _resp VALUES (?, ?, ?, ?, ?, ?)", registros)
    for columna, cuantas in sorted(desconocidos.items()):
        avisos.append(
            f"{cuantas} respuesta(s) de «{columna}» no están en la escala: se marcan «desconocido»."
        )

    # hechos_respuesta con las dimensiones y el peso de cada fila.
    campos = ["r.fuente_id", "r.fila", "p.pregunta_id", "r.valor_texto", "r.valor_num",
              "r.estado", "COALESCE(pe.peso, 1.0) AS peso"]
    uniones = ["JOIN _pn p USING (columna)",
               "LEFT JOIN pesos pe ON pe.fuente_id = r.fuente_id AND pe.fila = r.fila"]
    parametros: list = []
    for i, (columna, tabla, id_col, tipo) in enumerate(dims):
        uniones.append(
            f"LEFT JOIN celdas d{i} ON d{i}.fuente_id = r.fuente_id AND d{i}.fila = r.fila "
            f"AND d{i}.columna = ?"
        )
        uniones.append(f"LEFT JOIN {_q(tabla)} x{i} ON x{i}.valor = "
                       + ("left(" if tipo == "fecha" else "(") + f"d{i}.valor" + (", 10)" if tipo == "fecha" else ")"))
        campos.append(f"x{i}.{_q(id_col)} AS {_q(id_col)}")
        parametros.append(columna)
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE hechos_respuesta AS "
        f"SELECT {', '.join(campos)} FROM _resp r {' '.join(uniones)} "
        "WHERE r.fuente_id = ? ORDER BY r.fila, p.pregunta_id",
        [*parametros, fid],
    )

    # hechos_mencion: cada categoría puesta a una respuesta abierta.
    campos = ["c.fuente_id", "c.fila", "p.pregunta_id", "c.categoria", "c.comprobada", "c.origen",
              "COALESCE(pe.peso, 1.0) AS peso"]
    uniones = ["JOIN _pn p USING (columna)",
               "LEFT JOIN pesos pe ON pe.fuente_id = c.fuente_id AND pe.fila = c.fila"]
    parametros = []
    for i, (columna, tabla, id_col, tipo) in enumerate(dims):
        uniones.append(
            f"LEFT JOIN celdas d{i} ON d{i}.fuente_id = c.fuente_id AND d{i}.fila = c.fila "
            f"AND d{i}.columna = ?"
        )
        uniones.append(f"LEFT JOIN {_q(tabla)} x{i} ON x{i}.valor = "
                       + ("left(" if tipo == "fecha" else "(") + f"d{i}.valor" + (", 10)" if tipo == "fecha" else ")"))
        campos.append(f"x{i}.{_q(id_col)} AS {_q(id_col)}")
        parametros.append(columna)
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE hechos_mencion AS "
        f"SELECT {', '.join(campos)} FROM codificacion c {' '.join(uniones)} "
        "WHERE c.fuente_id = ? ORDER BY c.fila, p.pregunta_id, c.categoria",
        [*parametros, fid],
    )

    # Avisos y datos de calidad.
    pesos = con.execute("SELECT count(*) FROM pesos WHERE fuente_id = ?", [fid]).fetchone()[0]
    if not pesos:
        avisos.append("No hay pesos para esta fuente: se usó peso 1.0 en todas las filas.")
    codificadas = con.execute(
        "SELECT count(*) FROM codificacion WHERE fuente_id = ?", [fid]
    ).fetchone()[0]
    if not codificadas:
        avisos.append("No hay respuestas abiertas codificadas: hechos_mencion sale vacía.")

    calidad = {
        "filas": con.execute(
            "SELECT filas FROM fuentes WHERE fuente_id = ?", [fid]
        ).fetchone(),
        "filas_celdas": con.execute(
            "SELECT count(DISTINCT fila) FROM celdas WHERE fuente_id = ?", [fid]
        ).fetchone()[0],
        "celdas": con.execute(
            "SELECT count(*) FROM celdas WHERE fuente_id = ?", [fid]
        ).fetchone()[0],
        "anonimizadas": con.execute(
            "SELECT count(*) FROM celdas WHERE fuente_id = ? AND anonimizado", [fid]
        ).fetchone()[0],
        "codificadas": codificadas,
        "celdas_codificadas": con.execute(
            "SELECT count(*) FROM (SELECT DISTINCT fila, columna FROM codificacion "
            "WHERE fuente_id = ?)", [fid]
        ).fetchone()[0],
        "abiertas": con.execute(
            "SELECT count(*) FROM celdas WHERE fuente_id = ? AND columna IN "
            "(SELECT columna FROM _dic WHERE rol = 'pregunta_abierta') "
            "AND valor IS NOT NULL AND trim(valor) <> ''",
            [fid],
        ).fetchone()[0],
        "comprobadas": con.execute(
            "SELECT count(*) FROM codificacion WHERE fuente_id = ? AND comprobada", [fid]
        ).fetchone()[0],
        "revisadas": con.execute(
            "SELECT count(DISTINCT fila) FROM revision WHERE fuente_id = ?", [fid]
        ).fetchone()[0],
        "pesos": pesos,
        "pesos_filas": con.execute(
            "SELECT count(*) FROM pesos WHERE fuente_id = ?", [fid]
        ).fetchone()[0],
        "menciones": _contar(con, "hechos_mencion"),
        "respuestas": _contar(con, "hechos_respuesta"),
        "estados": con.execute(
            "SELECT estado, count(*) FROM _resp WHERE fuente_id = ? GROUP BY estado ORDER BY estado",
            [fid],
        ).fetchall(),
    }
    return dims, avisos, calidad


def _escribir_parquet(con, destino: Path, tablas) -> list[str]:
    """Una carpeta `parquet/` con un archivo por tabla."""
    carpeta = destino / "parquet"
    carpeta.mkdir(parents=True, exist_ok=True)
    archivos = []
    for tabla in tablas:
        ruta = carpeta / f"{tabla}.parquet"
        con.execute(
            f"COPY (SELECT * FROM {_q(tabla)}) TO '{_ruta_sql(ruta)}' (FORMAT PARQUET)"
        )
        archivos.append(str(ruta))
    return archivos


def _escribir_csv(con, destino: Path, tablas) -> list[str]:
    """Una carpeta `csv/` con un archivo por tabla, con encabezado."""
    carpeta = destino / "csv"
    carpeta.mkdir(parents=True, exist_ok=True)
    archivos = []
    for tabla in tablas:
        ruta = carpeta / f"{tabla}.csv"
        con.execute(
            f"COPY (SELECT * FROM {_q(tabla)}) TO '{_ruta_sql(ruta)}' (FORMAT CSV, HEADER)"
        )
        archivos.append(str(ruta))
    return archivos


def _escribir_sqlite(con, destino: Path, tablas) -> str:
    """`analitica.sqlite` con las mismas tablas y columnas, para Power BI o cualquier herramienta."""
    ruta = destino / "analitica.sqlite"
    if ruta.exists():
        ruta.unlink()
    db = sqlite3.connect(str(ruta))
    try:
        for tabla in tablas:
            columnas = con.execute(f"DESCRIBE {_q(tabla)}").fetchall()
            definicion = ", ".join(f"{_q(c[0])} {_tipo_sqlite(c[1])}" for c in columnas)
            db.execute(f"CREATE TABLE {_q(tabla)} ({definicion})")
            filas = con.execute(f"SELECT * FROM {_q(tabla)}").fetchall()
            if filas:
                marcas = ", ".join("?" for _ in columnas)
                db.executemany(
                    f"INSERT INTO {_q(tabla)} VALUES ({marcas})",
                    [[_valor_sqlite(v) for v in fila] for fila in filas],
                )
        db.commit()
    finally:
        db.close()
    return str(ruta)


def _relaciones_md(con, dims, tablas) -> list[str]:
    """Las relaciones del modelo para Power BI, en palabras: qué columna de cada tabla de hechos apunta a qué
    dimensión, y el aviso del abanico (uno-a-varios) que haría que una medida se cuente de más. Determinista: sale
    de las columnas reales de cada tabla, no de un modelo. Evita el error clásico de una cifra mal sumada en Power
    BI (idea tomada de Auto Ontology: las uniones y la medida, revisadas antes de dar el número)."""
    # id de cada dimensión → su tabla (las fijas, más una por cada columna con rol dimensión).
    a_dim = {"pregunta_id": "dim_pregunta", "categoria": "dim_categoria"}
    a_dim.update({id_col: tabla for _col, tabla, id_col, _tp in dims})
    hechos = [t for t in tablas if not t.startswith("dim_") and t != "dim_pregunta"]
    lineas = ["## Relaciones para Power BI", "",
              "Al importar, Power BI suele detectar estas uniones por el nombre de la columna; revisa que queden "
              "así (todas **uno a varios**, de la dimensión a la tabla de hechos, en una sola dirección):", ""]
    hubo = False
    for tabla in hechos:
        cols = [c for c, *_ in con.execute(f"DESCRIBE {_q(tabla)}").fetchall()]
        enlaces = [(c, a_dim[c]) for c in cols if c in a_dim]
        for col, dim in enlaces:
            hubo = True
            clave = col  # en el modelo, la dimensión y la tabla de hechos comparten el nombre de la columna
            lineas.append(f"- `{dim}[{clave}]` 1 → N `{tabla}[{col}]`")
    if not hubo:
        lineas.append("- (Este modelo no tiene dimensiones para enlazar todavía.)")
    lineas += ["", "**Las medidas, sobre la tabla de hechos que corresponde:**",
               "- Preguntas cerradas y medidas → `hechos_respuesta` (una fila por respuesta de una persona).", ""]
    if "hechos_mencion" in tablas:
        lineas += [
            "⚠ **Cuidado con el abanico.** `hechos_mencion` tiene **varias filas por respuesta** (una por cada tema "
            "que se le codificó). No mezcles en una misma medida `hechos_respuesta` y `hechos_mencion`: contar o "
            "promediar a través de las dos infla el número. Cuenta las menciones por su lado (`hechos_mencion`) y "
            "las respuestas por el suyo (`hechos_respuesta`); un filtro por una dimensión vale para las dos.", ""]
    resp_cols = [c for c, *_ in con.execute("DESCRIBE hechos_respuesta").fetchall()] \
        if "hechos_respuesta" in tablas else []
    if "peso" in resp_cols:
        lineas += ["Si vas a promediar, usa la columna `peso` de `hechos_respuesta` (promedio ponderado): sin ella "
                   "cada persona pesa igual, y la muestra puede no representar a la población.", ""]
    return lineas


def _diccionario_md(con, fid: str, dims, tablas) -> str:
    """Markdown con cada tabla y columna del modelo, y el diccionario de la fuente."""
    fuente = con.execute(
        "SELECT archivo, hoja, filas, periodo FROM fuentes WHERE fuente_id = ?", [fid]
    ).fetchone()
    lineas = ["# Diccionario del modelo estrella", ""]
    if fuente:
        archivo, hoja, filas, periodo = fuente
        lineas.append(f"Fuente `{fid}`: archivo `{archivo}`"
                      + (f", hoja `{hoja}`" if hoja else "")
                      + f", {filas} filas"
                      + (f", periodo {periodo}" if periodo else "") + ".")
    else:
        lineas.append(f"Fuente `{fid}` (sin registro en la tabla de fuentes).")
    lineas += ["", "Lo genera `puente/analitica/estrella.py`; no se edita a mano.", "",
               "## Tablas", ""]

    for tabla in tablas:
        if tabla == "dim_pregunta":
            descripcion = _DESC_TABLA["dim_pregunta"]
        elif tabla.startswith("dim_"):
            if tabla == "dim_categoria":
                descripcion = _DESC_TABLA["dim_categoria"]
            else:
                columna = next((c for c, t, _i, _tp in dims if t == tabla), tabla[4:])
                descripcion = f"Una fila por valor distinto de la columna «{columna}»."
        else:
            descripcion = _DESC_TABLA.get(tabla, "Tabla de hechos.")
        lineas += [f"### `{tabla}`", "", descripcion, "",
                   "| Columna | Qué significa |", "|---|---|"]
        for columna, tipo, *_ in con.execute(f"DESCRIBE {_q(tabla)}").fetchall():
            significado = _DESC_COLUMNA.get(columna)
            if not significado:
                if columna.endswith("_id") and any(columna == i for _c, _t, i, _tp in dims):
                    significado = "Número que identifica un valor de la dimensión (ver su tabla)."
                else:
                    significado = "Columna del modelo."
            lineas.append(f"| `{columna}` | {_md(significado)} |")
        lineas.append("")

    lineas += _relaciones_md(con, dims, tablas)

    lineas += ["## Diccionario de la fuente", "",
               "Lo que se sabe de cada columna del archivo de origen.", ""]
    dic = con.execute(
        "SELECT columna, tipo, rol, descripcion, n_vacios, n_distintos, ejemplos "
        "FROM diccionario WHERE fuente_id = ? ORDER BY columna", [fid]
    ).fetchall()
    if not dic:
        lineas += ["La fuente no tiene diccionario todavía.", ""]
    else:
        lineas += ["| Columna | Tipo | Rol | Descripción | Vacíos | Distintos | Ejemplos |",
                   "|---|---|---|---|---|---|---|"]
        for columna, tipo, rol, descripcion, vacios, distintos, ejemplos in dic:
            lineas.append(
                f"| `{columna}` | {_md(tipo)} | {_md(rol)} | {_md(descripcion)} | "
                f"{_md(vacios)} | {_md(distintos)} | {_md(ejemplos)} |"
            )
        lineas.append("")
    return "\n".join(lineas)


def _calidad_md(con, fid: str, calidad: dict) -> str:
    """Markdown con los porcentajes calculados y la sección «Límites»."""
    filas = calidad["filas"][0] if calidad["filas"] else calidad["filas_celdas"]
    pct_anon = _porcentaje(calidad["anonimizadas"], calidad["celdas"])
    pct_cod = _porcentaje(calidad["celdas_codificadas"], calidad["abiertas"])
    pct_cita = _porcentaje(calidad["comprobadas"], calidad["codificadas"])
    pesos = ("Sí, " + str(calidad["pesos_filas"]) + " fila(s) con peso"
             if calidad["pesos"] else "No; se usó peso 1.0 en todas las filas")
    lineas = [
        "# Calidad de los datos", "",
        f"Fuente `{fid}`: {filas} fila(s) en el archivo de origen.", "",
        "## Indicadores", "",
        "| Indicador | Valor |", "|---|---|",
        f"| Filas en la fuente | {filas} |",
        f"| Celdas leídas | {calidad['celdas']} |",
        f"| % anonimizado | {pct_anon:.1f} % ({calidad['anonimizadas']} de "
        f"{calidad['celdas']} celdas) |",
        f"| % codificado | {pct_cod:.1f} % ({calidad['celdas_codificadas']} de "
        f"{calidad['abiertas']} respuesta(s) abierta(s) con texto) |",
        f"| % de citas comprobadas | {pct_cita:.1f} % ({calidad['comprobadas']} de "
        f"{calidad['codificadas']} codificación(es)) |",
        f"| Filas revisadas por personas | {calidad['revisadas']} |",
        f"| Pesos | {pesos} |",
        f"| Respuestas en hechos_respuesta | {calidad['respuestas']} |",
        f"| Menciones en hechos_mencion | {calidad['menciones']} |",
        "",
        "## Respuestas por estado", "",
        "| Estado | Respuestas |", "|---|---|",
    ]
    if calidad["estados"]:
        for estado, cuantas in calidad["estados"]:
            lineas.append(f"| {_md(estado)} | {cuantas} |")
    else:
        lineas.append("| (sin respuestas cerradas o medidas) | 0 |")
    lineas += [
        "",
        "## Límites", "",
        "Lo que estos datos NO permiten concluir:",
        "",
        "- **Correlación no es causa.** Que dos cosas suban o bajen juntas no prueba que una cause "
        "la otra; para eso haría falta un diseño de estudio distinto.",
        "- **Categorías con pocas respuestas.** Un porcentaje sacado de pocas menciones es frágil: "
        "no se debe presentar como tendencia ni comparar contra categorías con muchas respuestas.",
        "- **Lo leído por OCR o desde un PDF no se usa para cifras.** Las tablas de un PDF se "
        "aplanan y el OCR confunde números; las cifras salen solo del archivo de origen (CSV o "
        "Excel).",
        "- **La cita no valida la etiqueta.** Que una mención tenga cita comprobada no asegura que "
        "la categoría sea correcta; eso lo mide la revisión de personas (kappa y F1).",
        "- **Anonimizar no es seudonimizar.** Un dato seudonimizado sigue siendo personal: no sale "
        "de la máquina ni se publica.",
        "",
    ]
    return "\n".join(lineas)


def exportar(con, fuente_id: str, destino, formatos=FORMATOS) -> dict:
    """Exporta una fuente de la base analítica como modelo estrella.

    `con` es una conexión DuckDB con el esquema del contrato; `fuente_id`, la fuente a
    exportar; `destino`, la carpeta donde escribir. `formatos` elige entre «parquet»,
    «csv» y «sqlite» (por defecto, los tres).

    Devuelve `{tablas: {nombre: filas}, archivos: [...], avisos: [...]}`. También deja
    `diccionario.md` y `calidad.md` en la carpeta de destino.
    """
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    formatos = tuple(str(f).lower() for f in formatos)
    desconocidos = [f for f in formatos if f not in FORMATOS]
    if desconocidos:
        raise ValueError(f"Formato desconocido: {desconocidos}; use {list(FORMATOS)}.")

    dims, avisos, calidad = _construir(con, fuente_id)

    tablas = ["dim_pregunta"] + [tabla for _c, tabla, _i, _tp in dims] + \
             ["dim_categoria", "hechos_respuesta", "hechos_mencion"]
    conteo = {tabla: _contar(con, tabla) for tabla in tablas}

    archivos: list[str] = []
    if "parquet" in formatos:
        archivos += _escribir_parquet(con, destino, tablas)
    if "csv" in formatos:
        archivos += _escribir_csv(con, destino, tablas)
    if "sqlite" in formatos:
        archivos.append(_escribir_sqlite(con, destino, tablas))

    diccionario = destino / "diccionario.md"
    diccionario.write_text(_diccionario_md(con, fuente_id, dims, tablas), encoding="utf-8",
                           newline="\n")
    calidad_md = destino / "calidad.md"
    calidad_md.write_text(_calidad_md(con, fuente_id, calidad), encoding="utf-8", newline="\n")
    archivos += [str(diccionario), str(calidad_md)]

    return {"tablas": conteo, "archivos": archivos, "avisos": avisos}
