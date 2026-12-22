"""test_analitica_estrella.py — el modelo estrella se arma, se exporta y se puede abrir.

Base armada a mano (sin archivos ni red): una fuente con tres columnas (dimensión, Likert,
medida y abierta), diccionario, algo de codificación y pesos.
"""

import datetime
import sqlite3

import duckdb

from puente import analitica
from puente.analitica import estrella

FID = "encuesta_demo"
AHORA = datetime.datetime(2026, 12, 13, 10, 0, 0)


def _base(pesos=True):
    """Conexión en memoria con el esquema del contrato y una fuente pequeña de ejemplo."""
    con = analitica.conectar(":memory:")
    con.execute(
        "INSERT INTO fuentes VALUES (?, ?, ?, ?, ?, ?, ?)",
        [FID, "encuesta.csv", None, "sha-demo", 4, "2026-1", AHORA],
    )

    respuestas = {
        1: {"sede": "Norte", "p1": "De acuerdo", "p2": "10", "p3": "El wifi falla"},
        2: {"sede": "Sur", "p1": "No aplica", "p2": "No responde", "p3": ""},
        3: {"sede": "Norte", "p1": "Muy de acuerdo", "p2": "8,5", "p3": "La fila es larga"},
        4: {"sede": "Centro", "p1": "En desacuerdo", "p2": "abc", "p3": "El wifi y la fila"},
    }
    celdas = []
    for fila, valores in respuestas.items():
        for columna, valor in valores.items():
            celdas.append((FID, fila, columna, valor, columna == "p3" and fila == 3))
    con.executemany("INSERT INTO celdas VALUES (?, ?, ?, ?, ?)", celdas)

    diccionario = [
        ("sede", "categoria", "dimension", 0, 3, "Norte; Sur", "Sede donde se atendió"),
        ("p1", "likert", "pregunta_cerrada", 0, 4, "De acuerdo", "Claridad del servicio"),
        ("p2", "numero", "medida", 0, 4, "10", "Recomendación de 0 a 10"),
        ("p3", "texto_abierto", "pregunta_abierta", 1, 4, "El wifi falla", "Qué se debería mejorar"),
    ]
    con.executemany(
        "INSERT INTO diccionario VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [(FID, *fila) for fila in diccionario],
    )

    con.executemany(
        "INSERT INTO codificacion VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (FID, 1, "p3", "conexion", "wifi", True, "que_mejorar", "1.0", "modelo", "modelo", AHORA),
            (FID, 3, "p3", "tiempos", "fila", True, "que_mejorar", "1.0", "humano", "humano", AHORA),
            (FID, 4, "p3", "conexion", "wifi", False, "que_mejorar", "1.0", "modelo", "modelo", AHORA),
        ],
    )
    con.executemany(
        "INSERT INTO revision VALUES (?, ?, ?, ?, ?, ?)",
        [("muestra_1", FID, 1, "p3", "ana", "conexion"),
         ("muestra_1", FID, 3, "p3", "ana", "tiempos")],
    )

    if pesos:
        con.executemany(
            "INSERT INTO pesos VALUES (?, ?, ?, ?)",
            [(FID, 1, "alto", 2.0), (FID, 2, "bajo", 1.0),
             (FID, 3, "alto", 1.5), (FID, 4, "medio", 1.0)],
        )
    return con


def test_tablas_y_hechos(tmp_path):
    """a) Hay tablas, una fila por respuesta cerrada y los «no aplica» quedan sin número."""
    con = _base()
    resultado = estrella.exportar(con, FID, tmp_path)

    assert resultado["tablas"]["dim_pregunta"] == 3
    assert resultado["tablas"]["dim_sede"] == 3
    assert resultado["tablas"]["dim_categoria"] == 2
    assert resultado["tablas"]["hechos_respuesta"] == 8   # 4 filas × (p1, p2)
    assert resultado["tablas"]["hechos_mencion"] == 3

    pregunta = con.execute(
        "SELECT tipo, rol FROM dim_pregunta WHERE columna = 'p3'"
    ).fetchone()
    assert pregunta == ("texto_abierto", "pregunta_abierta")

    fila, pregunta_id, texto, numero, estado, peso, sede = con.execute(
        "SELECT fila, pregunta_id, valor_texto, valor_num, estado, peso, sede_id "
        "FROM hechos_respuesta WHERE fila = 2 AND pregunta_id = 'p1'"
    ).fetchone()
    assert (fila, pregunta_id, texto, numero, estado) == (2, "p1", "No aplica", None, "no_aplica")

    # «No responde» tampoco es un valor y la medida con coma se convierte en número.
    assert con.execute(
        "SELECT estado FROM hechos_respuesta WHERE fila = 2 AND pregunta_id = 'p2'"
    ).fetchone() == ("no_responde",)
    assert con.execute(
        "SELECT valor_num FROM hechos_respuesta WHERE fila = 3 AND pregunta_id = 'p2'"
    ).fetchone() == (8.5,)
    assert con.execute(
        "SELECT valor_num, estado FROM hechos_respuesta WHERE fila = 4 AND pregunta_id = 'p2'"
    ).fetchone() == (None, "desconocido")
    assert con.execute(
        "SELECT valor_num FROM hechos_respuesta WHERE fila = 1 AND pregunta_id = 'p1'"
    ).fetchone() == (4.0,)

    # El peso y la dimensión llegan a la fila de hechos.
    assert (peso, sede) == (1.0, 3)
    assert con.execute(
        "SELECT valor FROM dim_sede WHERE sede_id = 3"
    ).fetchone() == ("Sur",)
    assert con.execute(
        "SELECT valor FROM dim_sede WHERE sede_id = "
        "(SELECT sede_id FROM hechos_respuesta WHERE fila = 1 LIMIT 1)"
    ).fetchone() == ("Norte",)


def test_archivos_parquet_csv_y_sqlite(tmp_path):
    """b) Se crean .parquet, .csv y analitica.sqlite; SQLite lista las mismas tablas."""
    con = _base()
    resultado = estrella.exportar(con, FID, tmp_path)

    for tabla in resultado["tablas"]:
        assert (tmp_path / "parquet" / f"{tabla}.parquet").exists()
        assert (tmp_path / "csv" / f"{tabla}.csv").exists()

    db = sqlite3.connect(tmp_path / "analitica.sqlite")
    try:
        nombres = {nombre for (nombre,) in db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
        )}
        assert nombres == set(resultado["tablas"])
        for tabla, filas in resultado["tablas"].items():
            assert db.execute(f'SELECT count(*) FROM "{tabla}"').fetchone()[0] == filas
    finally:
        db.close()

    lector = duckdb.connect()
    try:
        leidos = lector.execute(
            "SELECT count(*) FROM read_parquet(?)",
            [str(tmp_path / "parquet" / "hechos_respuesta.parquet")],
        ).fetchone()[0]
    finally:
        lector.close()
    assert leidos == 8


def test_diccionario_y_calidad(tmp_path):
    """c) Los .md existen, calidad.md tiene «Límites» y porcentajes calculados."""
    con = _base()
    estrella.exportar(con, FID, tmp_path)

    diccionario = (tmp_path / "diccionario.md").read_text(encoding="utf-8")
    for esperado in ("dim_pregunta", "dim_sede", "dim_categoria", "hechos_respuesta",
                     "hechos_mencion", "Sede donde se atendió"):
        assert esperado in diccionario

    # La guía de Power BI: las relaciones uno-a-varios, el aviso del abanico y, si hay pesos, el del promedio.
    assert "Relaciones para Power BI" in diccionario
    assert "`dim_pregunta[pregunta_id]` 1 → N `hechos_respuesta[pregunta_id]`" in diccionario
    assert "`dim_sede[sede_id]` 1 → N `hechos_respuesta[sede_id]`" in diccionario
    assert "`dim_categoria[categoria]` 1 → N `hechos_mencion[categoria]`" in diccionario
    assert "Cuidado con el abanico" in diccionario and "infla el número" in diccionario
    assert "promedio ponderado" in diccionario

    calidad = (tmp_path / "calidad.md").read_text(encoding="utf-8")
    assert "Límites" in calidad
    assert "Correlación no es causa" in calidad
    assert "OCR" in calidad
    assert "6.2 %" in calidad        # 1 de 16 celdas anonimizada
    assert "100.0 %" in calidad     # las 3 respuestas abiertas con texto están codificadas
    assert "66.7 %" in calidad      # 2 de 3 citas comprobadas
    assert "2" in calidad            # filas revisadas por personas
    assert "Sí, 4 fila(s) con peso" in calidad


def test_sin_pesos_usa_uno_y_avisa(tmp_path):
    """d) Sin tabla de pesos, peso = 1.0 y la respuesta trae un aviso."""
    con = _base(pesos=False)
    resultado = estrella.exportar(con, FID, tmp_path)

    assert con.execute("SELECT DISTINCT peso FROM hechos_respuesta").fetchall() == [(1.0,)]
    assert any("peso 1.0" in aviso for aviso in resultado["avisos"])


def test_formatos_parciales(tmp_path):
    """Se puede pedir solo CSV: no aparecen las otras salidas."""
    con = _base()
    resultado = estrella.exportar(con, FID, tmp_path, formatos=("csv",))

    assert (tmp_path / "csv" / "hechos_respuesta.csv").exists()
    assert not (tmp_path / "parquet").exists()
    assert not (tmp_path / "analitica.sqlite").exists()
    assert any(ruta.endswith("hechos_respuesta.csv") for ruta in resultado["archivos"])
