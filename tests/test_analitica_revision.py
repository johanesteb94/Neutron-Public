"""Pruebas de puente/analitica/revision.py: muestra a ciegas, kappa y F1."""

from __future__ import annotations

import csv
import datetime

import pytest

from puente.analitica import conectar
from puente.analitica.revision import (
    cargar_revision,
    informe_md,
    kappa_cohen,
    kappa_fleiss,
    metricas,
    preparar_muestra,
)

FUENTE = "encuesta_servicio_2026_1"
COLUMNA = "que_mejorar"
FECHA = datetime.datetime(2026, 1, 1, 9, 0, 0)


def _codificar(con, fila: int, categoria: str, texto: str = "texto") -> None:
    con.execute(
        "INSERT INTO codificacion (fuente_id, fila, columna, categoria, cita, comprobada, "
        "libro, libro_version, modelo, origen, fecha) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [FUENTE, fila, COLUMNA, categoria, texto, True, "libro_que_mejorar", "1", "qwen", "modelo", FECHA],
    )


def _base_con_codificacion() -> object:
    con = conectar(":memory:")
    filas = []
    codificaciones = []
    for fila in range(1, 41):
        texto = f"respuesta numero {fila}"
        filas.append([FUENTE, fila, COLUMNA, texto])
        if fila <= 30:
            categoria = "cat_alpha"
        elif fila <= 38:
            categoria = "cat_beta"
        else:
            categoria = "cat_gamma"
        codificaciones.append(
            [FUENTE, fila, COLUMNA, categoria, texto, True, "libro_que_mejorar", "1", "qwen", "modelo", FECHA]
        )
    con.executemany(
        "INSERT INTO celdas (fuente_id, fila, columna, valor) VALUES (?, ?, ?, ?)", filas
    )
    con.executemany(
        "INSERT INTO codificacion (fuente_id, fila, columna, categoria, cita, comprobada, libro, "
        "libro_version, modelo, origen, fecha) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        codificaciones,
    )
    return con


def test_kappa_cohen_ejemplo_de_libro():
    # Ejemplo clásico de Cohen: 50 casos, dos codificadores.
    # Matriz de acuerdo: [[20, 5], [10, 15]].
    # Acuerdo observado = (20 + 15) / 50 = 0,70.
    # Acuerdo esperado = (25·30 + 25·20) / 2500 = 0,50.
    # kappa = (0,70 − 0,50) / (1 − 0,50) = 0,40.
    a = ["si"] * 20 + ["si"] * 5 + ["no"] * 10 + ["no"] * 15
    b = ["si"] * 20 + ["no"] * 5 + ["si"] * 10 + ["no"] * 15
    assert kappa_cohen(a, b) == pytest.approx(0.4)

    identicos = ["a", "b", "c", "a", "b"]
    assert kappa_cohen(identicos, identicos) == pytest.approx(1.0)


def test_kappa_fleiss_tres_codificadores():
    # 10 filas y 3 codificadores. Calculado a mano:
    # P_medio = (4·1 + 5·(1/3) + 0) / 10 = 0,5667.
    # Totales por categoría: A=10, B=11, C=9 de 30; P_esperado = 0,1111+0,1344+0,0900 = 0,3356.
    # kappa = (0,5667 − 0,3356) / (1 − 0,3356) = 0,3478.
    persona_1 = ["A", "A", "A", "B", "B", "C", "A", "A", "B", "C"]
    persona_2 = ["A", "A", "B", "B", "C", "C", "B", "A", "B", "C"]
    persona_3 = ["A", "B", "B", "B", "C", "C", "C", "A", "C", "B"]
    esperado = 0.3478

    por_codificador = kappa_fleiss([persona_1, persona_2, persona_3])
    assert por_codificador == pytest.approx(esperado, abs=1e-4)

    # La misma información como matriz de sujetos × categorías (A, B, C).
    matriz = [
        [3, 0, 0],
        [2, 1, 0],
        [1, 2, 0],
        [0, 3, 0],
        [0, 1, 2],
        [0, 0, 3],
        [1, 1, 1],
        [3, 0, 0],
        [0, 2, 1],
        [0, 1, 2],
    ]
    assert kappa_fleiss(matriz) == pytest.approx(esperado, abs=1e-4)


def test_preparar_muestra_es_ciega_y_reproducible(tmp_path):
    con = _base_con_codificacion()
    primera = tmp_path / "muestra_1.csv"
    segunda = tmp_path / "muestra_2.csv"

    resultado = preparar_muestra(con, FUENTE, COLUMNA, primera, n=16, semilla=7)
    assert resultado["filas"] == 16
    assert resultado["muestra"]
    assert resultado["archivo"] == str(primera)

    with primera.open("r", encoding="utf-8-sig", newline="") as archivo:
        lector = list(csv.reader(archivo))
    encabezado, renglones = lector[0], lector[1:]
    assert encabezado == ["muestra", "fuente_id", "columna", "fila", "texto", "persona_1", "persona_2"]
    contenido = primera.read_text(encoding="utf-8-sig")
    for categoria in ("cat_alpha", "cat_beta", "cat_gamma"):
        assert categoria not in contenido  # NUNCA la categoría del modelo
    for renglon in renglones:
        assert renglon[5] == "" and renglon[6] == ""  # columnas vacías para las personas

    # Mínimo 5 por categoría cuando existe, y el resto proporcional (gamma solo tiene 2).
    filas = [int(renglon[3]) for renglon in renglones]
    assert sum(1 for f in filas if f <= 30) >= 5
    assert sum(1 for f in filas if 31 <= f <= 38) >= 5
    assert sum(1 for f in filas if f >= 39) == 2

    preparar_muestra(con, FUENTE, COLUMNA, segunda, n=16, semilla=7)
    with segunda.open("r", encoding="utf-8-sig", newline="") as archivo:
        otras = [int(fila[3]) for fila in list(csv.reader(archivo))[1:]]
    assert filas == otras  # misma semilla, misma muestra


def _csv_de_revision(destino, renglones) -> None:
    campos = ["muestra", "fuente_id", "columna", "fila", "texto", "persona_1", "persona_2"]
    with destino.open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.writer(archivo)
        escritor.writerow(campos)
        for fila, texto, primera, segunda in renglones:
            escritor.writerow(["muestra_1", FUENTE, COLUMNA, fila, texto, primera, segunda])


def test_cargar_revision_y_categoria_desconocida(tmp_path):
    con = _base_con_codificacion()
    buena = tmp_path / "revision.csv"
    _csv_de_revision(
        buena,
        [
            (1, "respuesta numero 1", "cat_alpha", "cat_alpha"),
            (2, "respuesta numero 2", "cat_alpha", "cat_beta"),
            (3, "respuesta numero 3", "", ""),
        ],
    )
    assert cargar_revision(con, "muestra_1", buena, ["cat_alpha", "cat_beta"]) == 4
    # Volver a cargar la misma muestra reemplaza, no duplica.
    assert cargar_revision(con, "muestra_1", buena, ["cat_alpha", "cat_beta"]) == 4
    total = con.execute("SELECT count(*) FROM revision").fetchone()[0]
    assert total == 4

    mala = tmp_path / "revision_mala.csv"
    _csv_de_revision(
        mala,
        [
            (1, "respuesta numero 1", "cat_alpha", "cat_alpha"),
            (2, "respuesta numero 2", "cat_alpha", "inventada"),
        ],
    )
    with pytest.raises(ValueError) as error:
        cargar_revision(con, "muestra_2", mala, ["cat_alpha", "cat_beta"])
    mensaje = str(error.value)
    assert "Fila 3" in mensaje  # la fila del CSV (la cabecera es la 1)
    assert "inventada" in mensaje


def _revision_dos_personas(con) -> None:
    filas = [
        # fila, persona_1, persona_2
        (1, "A", "A"),
        (2, "A", "A"),
        (3, "B", "B"),
        (4, "B", "B"),
        (5, "A", "A"),
        (6, "A", "B"),  # no hay consenso: no entra en las métricas del modelo
    ]
    for fila, primera, segunda in filas:
        con.execute(
            "INSERT INTO revision (muestra, fuente_id, fila, columna, codificador, categoria) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ["muestra_1", FUENTE, fila, COLUMNA, "persona_1", primera],
        )
        con.execute(
            "INSERT INTO revision (muestra, fuente_id, fila, columna, codificador, categoria) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ["muestra_1", FUENTE, fila, COLUMNA, "persona_2", segunda],
        )
    # Predicciones del modelo: acierta 1, 2 y 3; falla 4 y 5.
    for fila, categoria in [(1, "A"), (2, "A"), (3, "B"), (4, "A"), (5, "B")]:
        _codificar(con, fila, categoria)


def test_metricas_dan_precision_recall_y_f1():
    con = conectar(":memory:")
    _revision_dos_personas(con)

    resultado = metricas(con, "muestra_1", FUENTE, COLUMNA)

    assert resultado["n"] == 5  # fila 6 no tiene consenso
    assert resultado["tipo_kappa"] == "cohen"
    # 5 de 6 coinciden; P_esperado = (4·3 + 2·3) / 36 = 0,50.
    # kappa = (5/6 − 0,50) / (1 − 0,50) = 0,6667.
    assert resultado["kappa"] == pytest.approx(2 / 3)
    assert resultado["acuerdo_simple"] == pytest.approx(5 / 6)

    a = resultado["por_categoria"]["A"]
    assert a["precision"] == pytest.approx(2 / 3)
    assert a["recall"] == pytest.approx(2 / 3)
    assert a["f1"] == pytest.approx(2 / 3)
    assert a["soporte"] == 3

    b = resultado["por_categoria"]["B"]
    assert b["precision"] == pytest.approx(0.5)
    assert b["recall"] == pytest.approx(0.5)
    assert b["f1"] == pytest.approx(0.5)
    assert b["soporte"] == 2

    assert resultado["f1_macro"] == pytest.approx((2 / 3 + 0.5) / 2)
    assert "bueno" in resultado["lectura"]  # 0,70 cae en 0,60–0,75
    assert "frágil" in resultado["lectura"]  # B tiene soporte 2 < 10
    assert "«B» con 2" in resultado["lectura"]


def test_metricas_con_tres_personas_usan_fleiss():
    con = conectar(":memory:")
    renglones = [
        (1, "A", "A", "A"),
        (2, "A", "A", "A"),
        (3, "B", "B", "B"),
        (4, "A", "A", "B"),  # sin consenso
    ]
    for fila, uno, dos, tres in renglones:
        for codificador, categoria in (("p1", uno), ("p2", dos), ("p3", tres)):
            con.execute(
                "INSERT INTO revision (muestra, fuente_id, fila, columna, codificador, categoria) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                ["muestra_1", FUENTE, fila, COLUMNA, codificador, categoria],
            )
    _codificar(con, 1, "A")
    _codificar(con, 2, "A")
    _codificar(con, 3, "B")

    resultado = metricas(con, "muestra_1", FUENTE, COLUMNA)
    assert resultado["tipo_kappa"] == "fleiss"
    assert resultado["n"] == 3
    assert 0.0 <= resultado["kappa"] <= 1.0


def test_informe_md_para_el_comite():
    con = conectar(":memory:")
    _revision_dos_personas(con)
    resultado = metricas(con, "muestra_1", FUENTE, COLUMNA)

    texto = informe_md(resultado)
    assert "# Revisión de la codificación" in texto
    assert "kappa de cohen" in texto
    assert "| Categoría | Precisión | Recall | F1 | Soporte |" in texto
    assert "0,58" in texto  # F1 macro con coma decimal
    assert "## Lectura" in texto
