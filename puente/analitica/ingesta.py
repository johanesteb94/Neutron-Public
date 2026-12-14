"""Ingesta de encuestas al centro de analítica: CSV y Excel, con procedencia y diccionario.

Lee un archivo de respuestas (CSV o XLSX), guarda cada celda en la tabla larga `celdas` con
su fila y columna de origen, y describe cada columna en `diccionario` (tipo y rol). Nada sale
de la máquina y no se usan dependencias nuevas: el Excel se abre con `zipfile` y `xml.etree`.

La fila 1 de datos es la primera después de los encabezados, tal como se ve en el archivo.
Los valores se guardan sin espacios sobrantes; una celda vacía queda como cadena vacía.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from . import ESCALAS, NO_APLICA, fuente_id

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}

# Tablas de las que hay que borrar una fuente cuando se reemplaza.
TABLAS = ("celdas", "diccionario", "anonimizacion", "codificacion", "revision", "pesos", "fuentes")

_NUMERO = re.compile(r"^[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)$")
_FECHA = re.compile(r"^(?:\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?|\d{1,2}/\d{1,2}/\d{4})$")
_CORREO = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_IDENTIFICADOR = re.compile(r"correo|email|cedula|documento|telefono|celular|identificacion")

_DESCRIPCION = {
    "identificador": "Identifica a la persona o el registro; no se usa en los promedios.",
    "numero": "Un número que se puede promediar.",
    "fecha": "Una fecha; sirve para ordenar y comparar periodos.",
    "likert": "Una respuesta de acuerdo, satisfacción o frecuencia en una escala.",
    "texto_abierto": "Una respuesta escrita libre; se analiza con un libro de códigos.",
    "categoria": "Una categoría o grupo al que pertenece la respuesta.",
    "vacio": "No trae datos.",
}


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


def _encabezados(fila) -> list[str]:
    """Nombres limpios, sin columnas vacías al final y sin repetidos."""
    crudos = [_texto(v) for v in fila]
    while crudos and crudos[-1] == "":
        crudos.pop()
    nombres: list[str] = []
    for i, nombre in enumerate(crudos):
        nombre = nombre or f"columna_{i + 1}"
        base, n = nombre, 2
        while nombre in nombres:
            nombre = f"{base}_{n}"
            n += 1
        nombres.append(nombre)
    return nombres


def _leer_csv(ruta: Path) -> tuple[list[str], list[list[str]]]:
    datos = ruta.read_bytes()
    try:
        texto = datos.decode("utf-8-sig")
    except UnicodeDecodeError:
        texto = datos.decode("cp1252")

    delimitador = ","
    try:
        delimitador = csv.Sniffer().sniff(texto[:8192], delimiters=",;\t").delimiter
    except csv.Error:
        # Sin pista clara, se usa la coma (el caso más común).
        pass

    filas = list(csv.reader(io.StringIO(texto), delimiter=delimitador))
    if not filas:
        raise ValueError("El archivo está vacío: no tiene encabezados.")
    encabezados = _encabezados(filas[0])
    datos_filas = _limpiar_filas(filas[1:], len(encabezados))
    return encabezados, datos_filas


def _columna(ref: str) -> int:
    """Índice de columna (0 = A) a partir de una referencia de Excel como «B12»."""
    letras = re.match(r"([A-Z]+)", ref or "")
    if not letras:
        return 0
    indice = 0
    for letra in letras.group(1):
        indice = indice * 26 + (ord(letra) - ord("A") + 1)
    return indice - 1


def _textos(elemento) -> str:
    return "".join(t.text or "" for t in elemento.iter(f"{{{NS['m']}}}t")).strip()


def _ruta_hoja(objetivo: str) -> str:
    objetivo = objetivo.lstrip("/")
    return objetivo if objetivo.startswith("xl/") else f"xl/{objetivo}"


def _leer_xlsx(ruta: Path, hoja=None) -> tuple[list[str], list[list[str]], str]:
    with zipfile.ZipFile(ruta) as paquete:
        nombres = set(paquete.namelist())
        libro = ET.fromstring(paquete.read("xl/workbook.xml"))
        hojas = libro.findall("m:sheets/m:sheet", NS)
        if not hojas:
            raise ValueError("El libro de Excel no tiene hojas.")

        elegida = None
        if hoja is not None:
            for candidata in hojas:
                if candidata.get("name") == hoja:
                    elegida = candidata
                    break
            if elegida is None:
                disponibles = ", ".join(h.get("name", "") for h in hojas)
                raise ValueError(f"No existe la hoja «{hoja}». Hay estas: {disponibles}.")
        else:
            elegida = hojas[0]

        rid = elegida.get(f"{{{NS['r']}}}id")
        relaciones = ET.fromstring(paquete.read("xl/_rels/workbook.xml.rels"))
        destino = None
        for relacion in relaciones.findall("pr:Relationship", NS):
            if relacion.get("Id") == rid:
                destino = _ruta_hoja(relacion.get("Target", ""))
                break
        if destino is None or destino not in nombres:
            raise ValueError("No se encontró el contenido de la hoja pedida en el libro.")

        compartidos: list[str] = []
        if "xl/sharedStrings.xml" in nombres:
            cadenas = ET.fromstring(paquete.read("xl/sharedStrings.xml"))
            compartidos = [_textos(si) for si in cadenas.findall("m:si", NS)]

        hoja_xml = ET.fromstring(paquete.read(destino))
        filas_crudas: list[list[str]] = []
        for fila in hoja_xml.findall(".//m:sheetData/m:row", NS):
            valores: dict[int, str] = {}
            siguiente = 0
            for celda in fila.findall("m:c", NS):
                referencia = celda.get("r")
                indice = _columna(referencia) if referencia else siguiente
                siguiente = indice + 1

                tipo = celda.get("t")
                valor = celda.find("m:v", NS)
                if tipo == "inlineStr":
                    en_linea = celda.find("m:is", NS)
                    datos = _textos(en_linea) if en_linea is not None else ""
                elif tipo == "s" and valor is not None and valor.text is not None:
                    try:
                        datos = compartidos[int(valor.text)]
                    except (ValueError, IndexError):
                        datos = ""
                elif valor is not None:
                    datos = _texto(valor.text)
                else:
                    datos = ""
                valores[indice] = datos
            filas_crudas.append([valores.get(i, "") for i in range(max(valores, default=-1) + 1)])

    if not filas_crudas:
        raise ValueError("La hoja está vacía: no tiene encabezados.")
    encabezados = _encabezados(filas_crudas[0])
    datos_filas = _limpiar_filas(filas_crudas[1:], len(encabezados))
    return encabezados, datos_filas, elegida.get("name", "")


def _limpiar_filas(filas, ancho: int) -> list[list[str]]:
    """Recorta o rellena cada fila al ancho de los encabezados y descarta filas en blanco."""
    limpias: list[list[str]] = []
    for fila in filas:
        valores = [_texto(v) for v in fila[:ancho]]
        valores += [""] * (ancho - len(valores))
        if any(valores):
            limpias.append(valores)
    return limpias


def inferir(columna: str, valores) -> tuple[str, str]:
    """Adivina (tipo, rol) de una columna a partir de su nombre y de hasta todas sus respuestas.

    Es una propuesta: la persona puede corregirla después en el diccionario.
    """
    valores = [_texto(v) for v in valores]
    llenos = [v for v in valores if v]
    if not llenos:
        return "vacio", "ignorar"

    nombre = columna.lower()
    distintos = list(dict.fromkeys(llenos))

    if _IDENTIFICADOR.search(nombre):
        return "identificador", "identificador"
    if sum(1 for v in llenos if _CORREO.match(v)) * 2 >= len(llenos):
        return "identificador", "identificador"
    if all(_NUMERO.match(v) for v in llenos):
        return "numero", "medida"
    if all(_FECHA.match(v) for v in llenos):
        return "fecha", "dimension"

    escala = {v.lower() for valores_escala in ESCALAS.values() for v in valores_escala}
    escala.update(NO_APLICA)
    if sum(1 for v in llenos if " ".join(v.lower().split()) in escala) * 2 > len(llenos):
        return "likert", "pregunta_cerrada"

    promedio = sum(len(v) for v in llenos) / len(llenos)
    if promedio >= 20 and len(distintos) > 30:
        return "texto_abierto", "pregunta_abierta"

    return "categoria", "dimension"


def _ejemplos(tipo: str, valores) -> str:
    if tipo == "identificador":
        return "—"
    distintos = []
    for valor in valores:
        valor = _texto(valor)
        if valor and valor not in distintos:
            distintos.append(valor)
        if len(distintos) == 3:
            break
    return " | ".join(distintos)


def _filas_diccionario(fuente: str, encabezados, filas) -> list[tuple]:
    registros = []
    for i, columna in enumerate(encabezados):
        valores = [fila[i] for fila in filas]
        tipo, rol = inferir(columna, valores)
        llenos = [v for v in valores if v]
        registros.append((
            fuente,
            columna,
            tipo,
            rol,
            len(valores) - len(llenos),
            len(set(llenos)),
            _ejemplos(tipo, valores),
            f"«{columna}»: {_DESCRIPCION[tipo]}",
        ))
    return registros


def _diccionario_guardado(con, fuente: str) -> list[dict]:
    filas = con.execute(
        "SELECT columna, tipo, rol, n_vacios, n_distintos, ejemplos, descripcion "
        "FROM diccionario WHERE fuente_id = ? ORDER BY columna",
        [fuente],
    ).fetchall()
    claves = ("columna", "tipo", "rol", "n_vacios", "n_distintos", "ejemplos", "descripcion")
    return [dict(zip(claves, fila)) for fila in filas]


def _borrar(con, fuente: str) -> None:
    for tabla in TABLAS:
        con.execute(f"DELETE FROM {tabla} WHERE fuente_id = ?", [fuente])


def _insertar_celdas(con, celdas) -> None:
    """Inserta en lotes de 1000 filas (una sola sentencia por lote, nunca fila por fila)."""
    for inicio in range(0, len(celdas), 1000):
        lote = celdas[inicio:inicio + 1000]
        huecos = ", ".join(["(?, ?, ?, ?)"] * len(lote))
        con.execute(
            f"INSERT INTO celdas (fuente_id, fila, columna, valor) VALUES {huecos}",
            [valor for fila in lote for valor in fila],
        )


def cargar(con, archivo, fuente=None, periodo="", hoja=None, reemplazar=False) -> dict:
    """Carga un CSV o XLSX en la base analítica y devuelve qué quedó.

    Si la fuente ya existe con el mismo contenido no se toca nada (estado «ya_cargada»).
    Si el archivo cambió, lanza ValueError salvo que `reemplazar=True`, que borra esa
    fuente de todas las tablas y la vuelve a cargar.
    """
    ruta = Path(archivo)
    if not ruta.exists():
        raise ValueError(f"No existe el archivo: {ruta}.")
    sha256 = hashlib.sha256(ruta.read_bytes()).hexdigest()
    identificador = fuente_id(fuente) if fuente else fuente_id(ruta.stem)

    previa = con.execute(
        "SELECT sha256, filas FROM fuentes WHERE fuente_id = ?", [identificador]
    ).fetchone()
    if previa is not None:
        if previa[0] == sha256:
            return {
                "fuente_id": identificador,
                "filas": previa[1],
                "columnas": con.execute(
                    "SELECT count(*) FROM diccionario WHERE fuente_id = ?", [identificador]
                ).fetchone()[0],
                "estado": "ya_cargada",
                "diccionario": _diccionario_guardado(con, identificador),
            }
        if not reemplazar:
            raise ValueError(
                f"La fuente «{identificador}» ya está cargada con otro contenido (sha256 distinto). "
                "Para reemplazarla, usa reemplazar=True."
            )

    sufijo = ruta.suffix.lower()
    if sufijo == ".csv":
        encabezados, filas = _leer_csv(ruta)
        hoja_usada = None
    elif sufijo == ".xlsx":
        encabezados, filas, hoja_usada = _leer_xlsx(ruta, hoja)
    else:
        raise ValueError(f"Solo se leen archivos .csv o .xlsx; llegó «{ruta.name}».")

    diccionario = _filas_diccionario(identificador, encabezados, filas)

    con.execute("BEGIN TRANSACTION")
    try:
        if previa is not None:
            _borrar(con, identificador)
        con.execute(
            "INSERT INTO fuentes (fuente_id, archivo, hoja, sha256, filas, periodo, cargado) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [identificador, str(ruta), hoja_usada, sha256, len(filas), periodo, datetime.now()],
        )
        celdas = [
            (identificador, numero, columna, valor)
            for numero, fila in enumerate(filas, start=1)
            for columna, valor in zip(encabezados, fila)
        ]
        _insertar_celdas(con, celdas)
        con.executemany(
            "INSERT INTO diccionario (fuente_id, columna, tipo, rol, n_vacios, n_distintos, "
            "ejemplos, descripcion) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            diccionario,
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise

    claves = ("fuente_id", "columna", "tipo", "rol", "n_vacios", "n_distintos", "ejemplos", "descripcion")
    return {
        "fuente_id": identificador,
        "filas": len(filas),
        "columnas": len(encabezados),
        "estado": "cargada",
        "diccionario": [dict(zip(claves, registro)) for registro in diccionario],
    }
