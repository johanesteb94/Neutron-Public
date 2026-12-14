"""Anonimización determinista de una fuente (segmento B de la obra «analitica-piloto», #175).

Reemplaza los datos personales que quedan en las celdas de la base analítica por seudónimos estables
(el mismo valor da siempre el mismo seudónimo, en cualquier fuente y en cualquier corrida). La tabla que
une «valor original → seudónimo» NO se guarda aquí: vive en un SQLite aparte, en la bóveda de Neutron,
cuya ruta pasa quien llama y que debe quedar FUERA del proyecto de analítica.

Reglas del piloto que se respetan aquí:

- Determinista: nada de modelos ni de azar; dos corridas dan exactamente lo mismo.
- Volver a correrlo no cambia nada: solo se tocan las celdas que aún no estaban anonimizadas.
- La base analítica no guarda ningún valor original después de anonimizar (`anonimizacion` guarda
  dónde y cuántos, nunca el valor).
- Sin red: solo biblioteca estándar (re, sqlite3) y la conexión DuckDB que ya trae quien llama.

Un número cualquiera (10, 2026, 3,5) NO es dato personal. Se detectan: correos, celulares de Colombia
(3 + 9 dígitos, con espacios o guiones opcionales y +57 opcional), cédulas (con puntos o, sin puntos,
solo si antes se dice cédula, cc, c.c., documento o identificación), los códigos propios que la
organización declare (regex) y los nombres de una lista local más los que siguen a «soy», «me llamo»
o «mi nombre es» con 2 o 3 palabras en mayúscula inicial.
"""

from __future__ import annotations

import random
import re
import sqlite3
from datetime import datetime
from pathlib import Path

# Los tipos de dato personal que se reconocen (en minúsculas, sin tildes: se usan en los seudónimos).
TIPOS_DATO = ("correo", "celular", "cedula", "codigo", "nombre")

# Un correo electrónico corriente.
_CORREO = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
# Celular de Colombia: 3 + 9 dígitos, con espacios o guiones opcionales entre grupos y +57 opcional.
_CELULAR = re.compile(r"(?<![\d+])(?:\+?57[\s\-]?)?3\d{2}[\s\-]?\d{3}[\s\-]?\d{4}(?!\d)")
# Cédula con puntos de miles: 1.234.567, 12.345.678 (se exige luego entre 6 y 10 dígitos).
_CEDULA_PUNTOS = re.compile(r"(?<!\d)\d{1,3}(?:\.\d{3})+(?!\d)")
# Cédula sin puntos: 6 a 10 dígitos seguidos (solo vale si el contexto la nombra).
_CEDULA_LLANA = re.compile(r"(?<!\d)\d{6,10}(?!\d)")
# Palabras que, a menos de 25 caracteres antes del número, lo delatan como cédula. Se acepta una letra
# perdida en la codificación (U+FFFD): si no, una cédula nombrada con la tilde rota se escaparía.
_CONTEXTO_CEDULA = re.compile(
    r"(?i)(?:\bc(?:[eé]|\ufffd)dula\b|\bc\.?\s?c\.?|\bdocumento\b|\bidentificaci(?:[oó]|\ufffd)n\b)")
# «Soy Laura Gómez», «Me llamo Ana María» (2 o 3 palabras con mayúscula inicial).
_INTRO_NOMBRE = re.compile(
    r"(?i:soy|me llamo|mi nombre es)\s+"
    r"(?P<nombre>[A-ZÁÉÍÓÚÑÜ](?:[^\W\d_]|\ufffd)+"
    r"(?:\s+[A-ZÁÉÍÓÚÑÜ](?:[^\W\d_]|\ufffd)+){1,2})"
)
# Para la muestra de lo que se pudo escapar: 6+ dígitos seguidos o dos palabras con mayúscula.
_DIGITOS_LARGOS = re.compile(r"(?<!\d)\d{6,}(?!\d)")
_DOS_MAYUSCULAS = re.compile(r"(?<!\w)[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]+[ \t]+[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]+")

_ESQUEMA_ALMACEN = """
CREATE TABLE IF NOT EXISTS seudonimos (
    tipo       TEXT NOT NULL,   -- correo, celular, cedula, codigo o nombre
    valor      TEXT NOT NULL,   -- el valor original NORMALIZADO (así se reconoce el mismo en otra fuente)
    seudonimo  TEXT NOT NULL,   -- p. ej. «CORREO-12»
    creado     TEXT NOT NULL,
    PRIMARY KEY (tipo, valor)
);
"""


def detectar(texto, codigos=(), nombres=()) -> list[tuple[str, int, int]]:
    """Los datos personales que hay en `texto`, como lista de (tipo, inicio, fin) sin solaparse y en orden.

    `codigos` son expresiones regulares propias de la organización (tipo «codigo»); `nombres` es la lista
    de nombres locales, que se buscan como palabras completas sin importar mayúsculas.
    """
    texto = "" if texto is None else str(texto)
    candidatos = []  # (prioridad, inicio, fin, tipo): a igual inicio gana la prioridad y el tramo más largo

    for m in _CORREO.finditer(texto):
        candidatos.append((0, m.start(), m.end(), "correo"))
    for m in _CELULAR.finditer(texto):
        candidatos.append((1, m.start(), m.end(), "celular"))
    for m in _CEDULA_PUNTOS.finditer(texto):
        if 6 <= len(_digitos(m.group())) <= 10:
            candidatos.append((2, m.start(), m.end(), "cedula"))
    for m in _CEDULA_LLANA.finditer(texto):
        antes = texto[max(0, m.start() - 25):m.start()]
        if _CONTEXTO_CEDULA.search(antes):
            candidatos.append((2, m.start(), m.end(), "cedula"))
    for patron in codigos:
        regex = re.compile(patron) if isinstance(patron, str) else patron
        for m in regex.finditer(texto):
            if m.end() > m.start():
                candidatos.append((3, m.start(), m.end(), "codigo"))
    for nombre in nombres:
        regex = _patron_nombre(nombre)
        if regex is None:
            continue
        for m in regex.finditer(texto):
            candidatos.append((4, m.start(), m.end(), "nombre"))
    for m in _INTRO_NOMBRE.finditer(texto):
        candidatos.append((4, m.start("nombre"), m.end("nombre"), "nombre"))

    candidatos.sort(key=lambda c: (c[1], -(c[2] - c[1]), c[0]))
    elegidos = []
    fin_previo = -1
    for _, inicio, fin, tipo in candidatos:
        if inicio >= fin_previo:  # sin solaparse con el anterior aceptado
            elegidos.append((tipo, inicio, fin))
            fin_previo = fin
    return elegidos


def anonimizar(con, fuente_id: str, almacen, codigos=(), nombres=()) -> dict[str, int]:
    """Anonimiza en la base analítica (`con`, DuckDB) las celdas de `fuente_id` y devuelve cuántos se
    reemplazaron por tipo, p. ej. {"correo": 603, "celular": 41, "cedula": 28, "nombre": 22}.

    - Columna con rol «identificador»: el valor entero se cambia por su seudónimo (p. ej. «CORREO-7»).
    - Columna «texto_abierto» (o rol «pregunta_abierta»): cada tramo detectado se cambia por [TIPO-n].
    - `almacen` es la ruta del SQLite donde viven los seudónimos; debe estar FUERA del proyecto de
      analítica (en la bóveda de Neutron). Se rechaza una ruta dentro de la carpeta `.analitica`.
    - Marca las celdas tocadas con anonimizado = TRUE, anota en `anonimizacion` (sin el valor original)
      y actualiza los ejemplos del diccionario.

    Volver a correrlo no cambia nada: la segunda vez devuelve {}.
    """
    if not fuente_id:
        raise ValueError("Falta el identificador de la fuente.")
    bd = _abrir_almacen(almacen)
    try:
        columnas = {
            columna: (tipo, rol)
            for columna, tipo, rol in con.execute(
                "SELECT columna, tipo, rol FROM diccionario WHERE fuente_id = ?", [fuente_id]
            ).fetchall()
        }
        celdas = con.execute(
            "SELECT fila, columna, valor FROM celdas "
            "WHERE fuente_id = ? AND NOT COALESCE(anonimizado, FALSE) ORDER BY fila, columna",
            [fuente_id],
        ).fetchall()

        cuentas: dict[str, int] = {}
        cambios = []    # (valor nuevo, fila, columna)
        registros = []  # (fila, columna, tipo, cantidad)
        tocadas = set()

        for fila, columna, valor in celdas:
            tipo_col, rol_col = columnas.get(columna, (None, None))
            texto = "" if valor is None else str(valor)
            if not texto.strip():
                continue

            if rol_col == "identificador":
                crudo = texto.strip()
                tipo_dato = _tipo_identificador(crudo, columna)
                seudo = _seudonimo(bd, tipo_dato, _normalizar(tipo_dato, crudo))
                cambios.append((seudo, fila, columna))
                registros.append((fila, columna, tipo_dato, 1))
                cuentas[tipo_dato] = cuentas.get(tipo_dato, 0) + 1
                tocadas.add(columna)
            elif tipo_col == "texto_abierto" or rol_col == "pregunta_abierta":
                detecciones = detectar(texto, codigos, nombres)
                if not detecciones:
                    continue
                partes, posicion, por_tipo = [], 0, {}
                for tipo_dato, inicio, fin in detecciones:
                    partes.append(texto[posicion:inicio])
                    seudo = _seudonimo(bd, tipo_dato, _normalizar(tipo_dato, texto[inicio:fin]))
                    partes.append(f"[{seudo}]")
                    posicion = fin
                    por_tipo[tipo_dato] = por_tipo.get(tipo_dato, 0) + 1
                partes.append(texto[posicion:])
                cambios.append(("".join(partes), fila, columna))
                for tipo_dato, cantidad in por_tipo.items():
                    registros.append((fila, columna, tipo_dato, cantidad))
                    cuentas[tipo_dato] = cuentas.get(tipo_dato, 0) + cantidad
                tocadas.add(columna)

        con.execute("BEGIN TRANSACTION")
        try:
            if cambios:
                con.executemany(
                    "UPDATE celdas SET valor = ?, anonimizado = TRUE "
                    "WHERE fuente_id = ? AND fila = ? AND columna = ?",
                    [(nuevo, fuente_id, fila, columna) for nuevo, fila, columna in cambios],
                )
            if registros:
                con.executemany(
                    "INSERT INTO anonimizacion (fuente_id, fila, columna, tipo_dato, cantidad) "
                    "VALUES (?, ?, ?, ?, ?)",
                    [(fuente_id, fila, columna, tipo_dato, cantidad)
                     for fila, columna, tipo_dato, cantidad in registros],
                )
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise

        _actualizar_ejemplos(con, fuente_id, tocadas)
        bd.commit()
        return cuentas
    except Exception:
        bd.rollback()
        raise
    finally:
        bd.close()


def muestra_escapes(con, fuente_id: str, n: int = 30, semilla: int = 1) -> list[dict]:
    """Hasta `n` celdas de texto abierto SIN detecciones que, aun así, parecen esconder algo: tienen 6 o
    más dígitos seguidos o dos palabras seguidas con mayúscula. Es la muestra corta que revisa una
    persona para ver qué se pudo escapar. La selección es determinista con la misma `semilla`.
    """
    if n <= 0:
        return []
    filas = con.execute(
        "SELECT c.fila, c.columna, c.valor FROM celdas c "
        "JOIN diccionario d ON d.fuente_id = c.fuente_id AND d.columna = c.columna "
        "WHERE c.fuente_id = ? AND (d.tipo = 'texto_abierto' OR d.rol = 'pregunta_abierta') "
        "ORDER BY c.fila, c.columna",
        [fuente_id],
    ).fetchall()

    sospechosas = []
    for fila, columna, valor in filas:
        texto = "" if valor is None else str(valor)
        if not texto.strip() or detectar(texto):
            continue
        motivos = []
        if _DIGITOS_LARGOS.search(texto):
            motivos.append("digitos")
        if _DOS_MAYUSCULAS.search(texto):
            motivos.append("mayusculas")
        if motivos:
            sospechosas.append({"fuente_id": fuente_id, "fila": fila, "columna": columna,
                                "valor": texto, "motivo": "+".join(motivos)})

    sospechosas.sort(key=lambda r: (r["columna"], r["fila"]))
    elegidas = random.Random(semilla).sample(sospechosas, min(n, len(sospechosas)))
    elegidas.sort(key=lambda r: (r["fila"], r["columna"]))
    return elegidas


# --- Piezas internas -------------------------------------------------------------------------------


def _digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto)


def _patron_nombre(nombre):
    """El nombre como palabras completas, sin importar mayúsculas (None si viene vacío). Cada letra
    acepta también el carácter perdido de una codificación rota, para que un nombre no se escape por
    una tilde que el archivo perdió."""
    partes = str(nombre or "").split()
    if not partes:
        return None
    palabras = [
        "".join(f"(?:{re.escape(letra)}|\ufffd)" for letra in parte) for parte in partes
    ]
    return re.compile(r"(?<!\w)" + r"\s+".join(palabras) + r"(?!\w)", re.IGNORECASE)


def _normalizar(tipo: str, valor: str) -> str:
    """La forma con la que se reconoce «el mismo valor» en otra fuente (correo en minúsculas, teléfonos
    y cédulas solo con dígitos, nombres en minúsculas con espacios simples)."""
    texto = " ".join(str(valor).split())
    if tipo in ("correo", "nombre"):
        return texto.lower()
    if tipo in ("celular", "cedula"):
        digitos = _digitos(texto)
        if tipo == "celular" and len(digitos) > 10 and digitos.startswith("57"):
            digitos = digitos[2:]
        return digitos
    return texto


def _tipo_identificador(valor: str, columna: str) -> str:
    """Qué tipo de dato es el valor de una columna identificadora: primero manda el nombre de la columna
    (más fiable), después el patrón del propio valor y, si nada, se trata como código propio."""
    nombre = str(columna or "").lower()
    pistas = {
        "correo": ("correo", "email", "mail"),
        "cedula": ("cedula", "cédula", "documento", "identificacion", "identificación"),
        "celular": ("celular", "telefono", "teléfono", "movil", "móvil"),
        "nombre": ("nombre", "apellido"),
    }
    for tipo, palabras in pistas.items():
        if any(palabra in nombre for palabra in palabras):
            return tipo
    detecciones = detectar(valor)
    return detecciones[0][0] if detecciones else "codigo"


def _abrir_almacen(almacen) -> sqlite3.Connection:
    """Abre (y crea si hace falta) el SQLite de seudónimos. Se niega a vivir dentro del proyecto."""
    ruta = Path(almacen)
    if ".analitica" in ruta.resolve().parts:
        raise ValueError("El almacén de seudónimos no puede estar dentro de la carpeta .analitica del "
                         "proyecto: pásame una ruta fuera (la bóveda de Neutron).")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    bd = sqlite3.connect(str(ruta))
    bd.execute(_ESQUEMA_ALMACEN)
    bd.commit()
    return bd


def _seudonimo(bd: sqlite3.Connection, tipo: str, valor: str) -> str:
    """El seudónimo estable de (tipo, valor); si es la primera vez, lo crea y lo anota en el almacén."""
    cur = bd.cursor()
    cur.execute("SELECT seudonimo FROM seudonimos WHERE tipo = ? AND valor = ?", (tipo, valor))
    fila = cur.fetchone()
    if fila:
        return fila[0]
    prefijo = tipo.upper() + "-"
    # El número siguiente: el mayor que ya exista para ese tipo + 1 (nunca se reutiliza).
    cur.execute(
        "SELECT COALESCE(MAX(CAST(substr(seudonimo, ?) AS INTEGER)), 0) FROM seudonimos WHERE tipo = ?",
        (len(prefijo) + 1, tipo),
    )
    numero = int(cur.fetchone()[0]) + 1
    seudo = f"{prefijo}{numero}"
    cur.execute(
        "INSERT INTO seudonimos (tipo, valor, seudonimo, creado) VALUES (?, ?, ?, ?)",
        (tipo, valor, seudo, datetime.now().isoformat(timespec="seconds")),
    )
    return seudo


def _actualizar_ejemplos(con, fuente_id: str, columnas) -> None:
    """Los ejemplos del diccionario pasan a ser los ya anonimizados (hasta 3, en el orden del archivo)."""
    for columna in sorted(columnas):
        valores = []
        for (valor,) in con.execute(
            "SELECT valor FROM celdas WHERE fuente_id = ? AND columna = ? ORDER BY fila",
            [fuente_id, columna],
        ).fetchall():
            texto = "" if valor is None else str(valor)
            if texto and texto not in valores:
                valores.append(texto)
            if len(valores) == 3:
                break
        con.execute(
            "UPDATE diccionario SET ejemplos = ? WHERE fuente_id = ? AND columna = ?",
            [" | ".join(valores), fuente_id, columna],
        )
