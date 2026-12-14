"""Pruebas de la ingesta: CSV, Excel, procedencia y diccionario (segmento «ingesta»)."""

import zipfile
from pathlib import Path

import pytest

from puente.analitica import conectar
from puente.analitica.ingesta import cargar, inferir

EJEMPLO = Path(__file__).resolve().parents[1] / "plantillas" / "analitica" / "ejemplo" / "encuesta_servicio.csv"


def _diccionario(resultado):
    return {fila["columna"]: (fila["tipo"], fila["rol"]) for fila in resultado["diccionario"]}


def _contar_celdas(con, fuente):
    return con.execute("SELECT count(*) FROM celdas WHERE fuente_id = ?", [fuente]).fetchone()[0]


def _valor(con, fuente, fila, columna):
    return con.execute(
        "SELECT valor FROM celdas WHERE fuente_id = ? AND fila = ? AND columna = ?",
        [fuente, fila, columna],
    ).fetchone()[0]


def test_encuesta_de_ejemplo_tipos_y_roles():
    con = conectar(":memory:")
    resultado = cargar(con, EJEMPLO)

    assert resultado["estado"] == "cargada"
    assert resultado["filas"] == 603
    assert resultado["columnas"] == 9
    assert resultado["fuente_id"] == "encuesta_servicio"

    tipos = _diccionario(resultado)
    assert tipos["correo"] == ("identificador", "identificador")
    assert tipos["p1_claridad"] == ("likert", "pregunta_cerrada")
    assert tipos["p2_tiempo_respuesta"] == ("likert", "pregunta_cerrada")
    assert tipos["p3_recomendaria_0a10"] == ("numero", "medida")
    assert tipos["p4_que_mejorar"] == ("texto_abierto", "pregunta_abierta")
    assert tipos["unidad"] == ("categoria", "dimension")
    assert tipos["sede"] == ("categoria", "dimension")
    assert tipos["jornada"] == ("categoria", "dimension")
    assert tipos["marca_temporal"] == ("fecha", "dimension")

    assert _contar_celdas(con, resultado["fuente_id"]) == 603 * 9
    assert _valor(con, resultado["fuente_id"], 1, "correo") == "usuario3077@correo-ejemplo.co"
    assert _valor(con, resultado["fuente_id"], 1, "marca_temporal") == "2026-05-26 21:05"
    # El identificador no muestra valores de ejemplo.
    ejemplos = {fila["columna"]: fila["ejemplos"] for fila in resultado["diccionario"]}
    assert ejemplos["correo"] == "—"


def test_dos_cargas_y_reemplazo(tmp_path):
    con = conectar(":memory:")
    primero = cargar(con, EJEMPLO)
    celdas = _contar_celdas(con, primero["fuente_id"])

    segundo = cargar(con, EJEMPLO)
    assert segundo["estado"] == "ya_cargada"
    assert segundo["filas"] == 603
    assert len(segundo["diccionario"]) == 9
    assert _contar_celdas(con, primero["fuente_id"]) == celdas

    original = EJEMPLO.read_text(encoding="utf-8-sig")
    copia = tmp_path / "encuesta_servicio.csv"
    copia.write_text(
        original.replace("usuario3077@correo-ejemplo.co", "otro3077@correo-ejemplo.co", 1),
        encoding="utf-8-sig",
    )
    with pytest.raises(ValueError, match="reemplazar"):
        cargar(con, copia, fuente=primero["fuente_id"])

    tercero = cargar(con, copia, fuente=primero["fuente_id"], reemplazar=True)
    assert tercero["estado"] == "cargada"
    assert tercero["filas"] == 603
    assert _contar_celdas(con, primero["fuente_id"]) == celdas  # no duplica
    assert _valor(con, primero["fuente_id"], 1, "correo") == "otro3077@correo-ejemplo.co"


def _escribir_xlsx(ruta, hoja="Respuestas"):
    """Un .xlsx mínimo pero válido: libro, relaciones, textos compartidos y una hoja."""
    with zipfile.ZipFile(ruta, "w") as libro:
        libro.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{hoja}" sheetId="1" r:id="rId1"/></sheets></workbook>',
        )
        libro.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>',
        )
        libro.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="4">'
            "<si><t>nombre</t></si><si><t>nota</t></si>"
            "<si><t>Ana</t></si><si><t>Beto</t></si></sst>",
        )
        libro.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>7</v></c></row>'
            '<row r="3"><c r="A3" t="s"><v>3</v></c><c r="B3"><v>9</v></c></row>'
            "</sheetData></worksheet>",
        )


def test_xlsx_con_textos_compartidos(tmp_path):
    ruta = tmp_path / "respuestas.xlsx"
    _escribir_xlsx(ruta)

    con = conectar(":memory:")
    resultado = cargar(con, ruta, hoja="Respuestas")

    assert resultado["estado"] == "cargada"
    assert resultado["filas"] == 2
    assert resultado["columnas"] == 2
    assert _diccionario(resultado)["nota"] == ("numero", "medida")
    assert _valor(con, resultado["fuente_id"], 1, "nombre") == "Ana"
    assert _valor(con, resultado["fuente_id"], 1, "nota") == "7"
    assert _valor(con, resultado["fuente_id"], 2, "nombre") == "Beto"
    hoja = con.execute(
        "SELECT hoja FROM fuentes WHERE fuente_id = ?", [resultado["fuente_id"]]
    ).fetchone()[0]
    assert hoja == "Respuestas"

    with pytest.raises(ValueError, match="No existe la hoja"):
        cargar(con, ruta, fuente="otra", hoja="Otra")


def test_csv_cp1252_con_punto_y_coma(tmp_path):
    ruta = tmp_path / "respuestas.csv"
    ruta.write_bytes("nombre;comentario\nMaría;Niño año\nJosé;Señal".encode("cp1252"))

    con = conectar(":memory:")
    resultado = cargar(con, ruta)

    assert resultado["filas"] == 2
    assert resultado["columnas"] == 2
    assert _valor(con, resultado["fuente_id"], 1, "nombre") == "María"
    assert _valor(con, resultado["fuente_id"], 1, "comentario") == "Niño año"


def test_inferir_casos_basicos():
    assert inferir("cualquiera", ["", "  "]) == ("vacio", "ignorar")
    assert inferir("contacto", ["a@b.co", "c@d.co"]) == ("identificador", "identificador")
    assert inferir("documento", ["123", "456"]) == ("identificador", "identificador")
    assert inferir("valor", ["1,5", "2", "10"]) == ("numero", "medida")
    assert inferir("cuando", ["01/02/2026", "3/4/2026"]) == ("fecha", "dimension")
    assert inferir("p1", ["De acuerdo", "No aplica", "Muy de acuerdo"]) == ("likert", "pregunta_cerrada")
    assert inferir("ciudad", ["Norte", "Sur", "Norte"]) == ("categoria", "dimension")
    assert inferir("comentario", ["x" * 25, "y" * 30] + [f"respuesta {n} " + "z" * 20 for n in range(40)]) == (
        "texto_abierto",
        "pregunta_abierta",
    )
