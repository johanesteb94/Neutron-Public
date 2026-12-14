"""ponderar.py: pesos por estrato (N_h / n_h) y resúmenes Likert, con DuckDB en memoria."""

import csv
from datetime import datetime
from pathlib import Path

import pytest

from puente.analitica import conectar
from puente.analitica.ponderar import ponderar, resumen

EJEMPLO = Path(__file__).resolve().parents[1] / "plantillas" / "analitica" / "ejemplo"
FUENTE = "encuesta_servicio"


def _cargar(con, fuente, archivo):
    """Carga un CSV de ejemplo en `fuentes` y `celdas`, como lo haría la ingesta (formato largo)."""
    with archivo.open(encoding="utf-8-sig", newline="") as abierto:
        filas = list(csv.DictReader(abierto))
    con.execute(
        "INSERT INTO fuentes VALUES (?, ?, ?, ?, ?, ?, ?)",
        [fuente, str(archivo), None, "sha-de-prueba", len(filas), "2026-1", datetime(2026, 1, 1)],
    )
    con.executemany(
        "INSERT INTO celdas (fuente_id, fila, columna, valor) VALUES (?, ?, ?, ?)",
        [(fuente, numero, columna, valor)
         for numero, fila in enumerate(filas, 1) for columna, valor in fila.items()],
    )


def _base_cargada():
    con = conectar(":memory:")
    _cargar(con, FUENTE, EJEMPLO / "encuesta_servicio.csv")
    return con


def test_ponderar_da_18_estratos_y_expande_a_la_poblacion():
    con = _base_cargada()
    resultado = ponderar(con, FUENTE, ["unidad", "sede", "jornada"], EJEMPLO / "poblacion.csv")

    assert len(resultado["estratos"]) == 18
    assert resultado["sin_poblacion"] == []
    assert resultado["sin_muestra"] == []
    assert sum(e["muestra"] for e in resultado["estratos"]) == 603

    def peso_medio(jornada):
        pesos = [e["peso"] for e in resultado["estratos"] if e["clave"].endswith(f"jornada={jornada}")]
        return sum(pesos) / len(pesos)

    assert peso_medio("Nocturna") > peso_medio("Diurna")

    total = con.execute("SELECT SUM(peso) FROM pesos WHERE fuente_id = ?", [FUENTE]).fetchone()[0]
    assert total == pytest.approx(2977, abs=1e-6)
    assert resultado["tasa_respuesta"] == pytest.approx(603 / 2977, abs=1e-4)


def test_resumen_likert_separa_estados_y_pesa():
    con = _base_cargada()
    ponderar(con, FUENTE, ["unidad", "sede", "jornada"], EJEMPLO / "poblacion.csv")
    resultado = resumen(con, FUENTE, "p1_claridad")

    assert resultado["n"] == 603
    assert resultado["n_no_aplica"] == 30
    assert resultado["n_no_responde"] == 25
    assert resultado["n_desconocido"] == 0
    assert resultado["n_valores"] == 548
    assert 1 <= resultado["media_simple"] <= 5
    assert resultado["media_simple"] != resultado["media_ponderada"]
    assert resultado["aviso"] is None

    assert sum(o["pct_simple"] for o in resultado["distribucion"].values()) == pytest.approx(100)
    assert sum(o["pct_ponderado"] for o in resultado["distribucion"].values()) == pytest.approx(100)


def test_resumen_numero_usa_el_numero():
    con = _base_cargada()
    ponderar(con, FUENTE, ["unidad", "sede", "jornada"], EJEMPLO / "poblacion.csv")
    resultado = resumen(con, FUENTE, "p3_recomendaria_0a10")

    assert resultado["n"] == 603
    assert resultado["n_valores"] == 603
    assert resultado["n_no_aplica"] == 0
    assert 0 <= resultado["media_simple"] <= 10
    assert set(resultado["distribucion"]) == {str(n) for n in range(11)}
    assert sum(o["pct_simple"] for o in resultado["distribucion"].values()) == pytest.approx(100)


def test_estrato_sin_poblacion_aparece_y_no_recibe_peso(tmp_path):
    con = _base_cargada()
    with (EJEMPLO / "poblacion.csv").open(encoding="utf-8-sig", newline="") as abierto:
        lector = csv.DictReader(abierto)
        campos = lector.fieldnames
        filas = [
            fila for fila in lector
            if not (fila["unidad"] == "Soporte técnico" and fila["sede"] == "Sur"
                    and fila["jornada"] == "Diurna")
        ]
    poblacion = tmp_path / "poblacion.csv"
    with poblacion.open("w", encoding="utf-8-sig", newline="") as abierto:
        escritor = csv.DictWriter(abierto, fieldnames=campos)
        escritor.writeheader()
        escritor.writerows(filas)

    resultado = ponderar(con, FUENTE, ["unidad", "sede", "jornada"], poblacion)

    assert any("Soporte técnico" in aviso and "Sur" in aviso for aviso in resultado["sin_poblacion"])
    huerfano = next(
        e for e in resultado["estratos"]
        if "Soporte técnico" in e["clave"] and "Sur" in e["clave"] and "Diurna" in e["clave"]
    )
    assert huerfano["muestra"] > 0
    assert huerfano["peso"] is None
    sin_peso = con.execute(
        "SELECT COUNT(*) FROM pesos WHERE fuente_id = ? AND estrato = ?", [FUENTE, huerfano["clave"]]
    ).fetchone()[0]
    assert sin_peso == 0
    total = con.execute("SELECT SUM(peso) FROM pesos WHERE fuente_id = ?", [FUENTE]).fetchone()[0]
    assert total == pytest.approx(2977 - 153, abs=1e-6)


def test_resumen_sin_pesos_avisa_y_no_inventa_media():
    con = _base_cargada()
    resultado = resumen(con, FUENTE, "p1_claridad")

    assert resultado["media_simple"] is not None
    assert resultado["media_ponderada"] is None
    assert resultado["aviso"]
    assert all(o["pct_ponderado"] is None for o in resultado["distribucion"].values())
