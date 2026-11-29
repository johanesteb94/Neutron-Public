"""Datos abiertos (puente/datos_abiertos.py, 2026-11-20): catálogo, SoQL y guardado con procedencia, sin red."""

import csv
import json

import pytest

from puente import datos_abiertos as da


class _Respuesta:
    def __init__(self, datos, status=200):
        self._datos = datos
        self.status_code = status
        self.text = json.dumps(datos) if status >= 400 else ""

    def json(self):
        return self._datos


class _Falso:
    """Cliente mínimo: el mismo .get que usa el módulo, sin salir a internet."""

    def __init__(self, datos, status=200):
        self.datos = datos
        self.status = status
        self.pedidos = []

    def get(self, url, params=None):
        self.pedidos.append({"url": url, "params": params or {}})
        return _Respuesta(self.datos, self.status)


CATALOGO = {
    "resultSetSize": 3,
    "results": [
        {
            "resource": {
                "id": "5wck-szir",
                "name": "MEN_MATRICULA_ESTADISTICA_ES",
                "description": "Matrícula de educación superior por institución.",
                "data_updated_at": "2025-10-28T20:52:30.000Z",
                "columns_field_name": ["instituci_n_de_educaci_n_superior_ies", "matriculados_2015"],
            },
            "metadata": {"domain": "www.datos.gov.co"},
            "permalink": "https://www.datos.gov.co/d/5wck-szir",
        },
        {
            "resource": {
                "id": "abcd-1234",
                "name": "OTRO_CONJUNTO",
                "description": "Otra cosa.",
                "data_updated_at": "2025-01-02T00:00:00.000Z",
                "columns_field_name": ["departamento"],
            },
            "metadata": {"domain": "www.datos.gov.co"},
            "permalink": "https://www.datos.gov.co/d/abcd-1234",
        },
        {
            "resource": {
                "id": "zzzz-9999",
                "name": "DE_OTRO_PORTAL",
                "description": "No es de este portal.",
                "data_updated_at": "2025-01-02T00:00:00.000Z",
                "columns_field_name": ["x"],
            },
            "metadata": {"domain": "otro.gov.co"},
            "permalink": "https://otro.gov.co/d/zzzz-9999",
        },
    ],
}


def test_buscar_conjuntos_filtra_el_dominio_y_devuelve_lo_util():
    falso = _Falso(CATALOGO)
    encontrados = da.buscar_conjuntos("matricula", n=5, cliente=falso)

    assert [c["id"] for c in encontrados] == ["5wck-szir", "abcd-1234"]
    primero = encontrados[0]
    assert primero["nombre"] == "MEN_MATRICULA_ESTADISTICA_ES"
    assert primero["columnas"] == ["instituci_n_de_educaci_n_superior_ies", "matriculados_2015"]
    assert primero["enlace"] == "https://www.datos.gov.co/d/5wck-szir"
    assert falso.pedidos[0]["params"]["domains"] == "www.datos.gov.co"
    with pytest.raises(ValueError):
        da.buscar_conjuntos("x", cliente=falso)


def test_consultar_arma_la_url_y_los_parametros_soql():
    falso = _Falso([{"a": "1"}, {"a": "2"}])
    resultado = da.consultar("5wck-szir", select="a", where="a > 1", limite=2, cliente=falso)

    pedido = falso.pedidos[0]
    assert pedido["url"] == "https://www.datos.gov.co/resource/5wck-szir.json"
    assert pedido["params"]["$select"] == "a"
    assert pedido["params"]["$where"] == "a > 1"
    assert pedido["params"]["$limit"] == "2"
    assert resultado["url"].startswith("https://www.datos.gov.co/resource/5wck-szir.json?")
    assert "%24select=a" in resultado["url"]
    assert resultado["n"] == 2
    assert resultado["truncado"] is True
    assert resultado["consultado"]

    with pytest.raises(ValueError):
        da.consultar("5wck-szir", where="a = 1; drop", cliente=falso)
    with pytest.raises(ValueError):
        da.consultar("../x", cliente=falso)


def test_contar_devuelve_entero():
    falso = _Falso([{"count": "390903"}])
    assert da.contar("5wck-szir", cliente=falso) == 390903
    assert falso.pedidos[0]["params"]["$select"] == "count(*)"


def test_guardar_csv_y_procedencia_sin_sobrescribir(tmp_path, monkeypatch):
    monkeypatch.setattr(da, "RAIZ", tmp_path)
    resultado = {
        "id": "5wck-szir",
        "url": "https://www.datos.gov.co/resource/5wck-szir.json?$select=a",
        "parametros": {"$select": "a"},
        "consultado": "2026-11-20T12:00:00Z",
        "n": 1,
        "truncado": False,
        "filas": [{"b": "2", "a": "1"}],
    }
    primero = da.guardar(resultado, "matricula")
    segundo = da.guardar(resultado, "matricula")

    assert primero["csv"].endswith("2026-11-20-matricula.csv")
    assert segundo["csv"].endswith("2026-11-20-matricula-2.csv")
    with open(primero["csv"], encoding="utf-8-sig", newline="") as archivo:
        filas = list(csv.DictReader(archivo))
    assert filas == [{"a": "1", "b": "2"}]

    with open(primero["procedencia"], encoding="utf-8") as archivo:
        procedencia = json.load(archivo)
    assert procedencia["fuente"] == "datos.gov.co"
    assert procedencia["url"] == resultado["url"]
    assert procedencia["id"] == "5wck-szir"

    with pytest.raises(ValueError):
        da.guardar(resultado, "con espacio")


def test_ranking_pide_group_y_order_y_calcula_participacion():
    falso = _Falso([{"ies": "A", "total": "30"}, {"ies": "B", "total": "70"}])
    resultado = da.ranking("5wck-szir", "ies", "matriculados", top=15, cliente=falso)

    params = falso.pedidos[0]["params"]
    assert params["$group"] == "ies"
    assert params["$order"] == "total DESC"
    assert params["$select"] == "ies, sum(matriculados) as total"
    assert resultado["total_general"] == 100.0
    assert sum(fila["participacion"] for fila in resultado["filas"]) == pytest.approx(100.0)
    assert resultado["filas"][0]["participacion"] == 30.0

    with pytest.raises(ValueError):
        da.ranking("5wck-szir", "nombre campo", "matriculados", cliente=falso)


def test_error_http_se_informa_con_el_codigo():
    falso = _Falso({"error": "boom"}, status=500)
    with pytest.raises(RuntimeError) as error:
        da.consultar("5wck-szir", cliente=falso)
    assert "500" in str(error.value)


def test_tabla_texto_recorta_y_cuenta_el_total():
    filas = [{"nombre": "Institución con un nombre larguísimo que no cabe", "n": str(i)} for i in range(25)]
    tabla = da.tabla_texto(filas, max_filas=5, max_ancho=20)

    assert "…" in tabla
    assert "(25 filas en total)" in tabla
    assert tabla.count("\n") >= 6
