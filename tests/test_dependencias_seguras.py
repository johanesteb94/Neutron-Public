"""Pruebas de puente.dependencias_seguras, sin red."""

import httpx
import pytest

from puente.dependencias_seguras import (
    URL_OSV,
    parecido_a,
    parsear,
    revisar,
)


class RespuestaFalsa:
    """Respuesta mínima que imita a httpx.Response."""

    def __init__(self, datos):
        self._datos = datos

    def raise_for_status(self):
        return None

    def json(self):
        return self._datos


class ClienteFalso:
    """Cliente guionado: registra las peticiones y devuelve lo pedido."""

    def __init__(self, datos=None, error=None):
        self.datos = datos if datos is not None else {"results": []}
        self.error = error
        self.llamadas = []

    def post(self, url, json=None, timeout=None):
        self.llamadas.append({"url": url, "json": json, "timeout": timeout})
        if self.error is not None:
            raise self.error
        return RespuestaFalsa(self.datos)


@pytest.mark.parametrize(
    ("linea", "esperado"),
    [
        ("requests==2.19.0", ("requests", "2.19.0")),
        ('"httpx>=0.27",', ("httpx", "")),
        ("Pydantic[email]==2.5.0", ("pydantic", "2.5.0")),
        ("Py_Yaml.Lib==1", ("py-yaml-lib", "1")),
        ("  numpy  ", ("numpy", "")),
        ("# x", None),
        ("", None),
        ("[project]", None),
        ("dependencies = [", None),
    ],
)
def test_parsear(linea, esperado):
    assert parsear(linea) == esperado


def test_parecido_a():
    assert parecido_a("reqeusts") == "requests"
    assert parecido_a("requests") is None
    assert parecido_a("zzzz") is None


def test_revisar_vulnerabilidades():
    cliente = ClienteFalso(
        datos={
            "results": [
                {"vulns": [{"id": "GHSA-1"}, {"id": "PYSEC-2"}]},
                {},
            ]
        }
    )

    resultado = revisar(["requests==2.19.0", "httpx"], cliente=cliente)

    paquetes = {p["nombre"]: p for p in resultado["paquetes"]}
    assert paquetes["requests"]["vulnerabilidades"] == ["GHSA-1", "PYSEC-2"]
    assert paquetes["httpx"]["vulnerabilidades"] == []
    assert resultado["sin_red"] is False

    # Sin versión fija no se consulta (OSV daría las de todas las versiones): se pide fijarla.
    alertas = resultado["alertas"]
    assert len(alertas) == 2
    assert any("httpx" in a and "versión fija" in a for a in alertas)
    assert any("requests" in a and "2 vulnerabilidades" in a for a in alertas)

    assert len(cliente.llamadas) == 1
    llamada = cliente.llamadas[0]
    assert llamada["url"] == URL_OSV
    assert llamada["timeout"] == 15
    consultas = llamada["json"]["queries"]
    assert len(consultas) == 1
    assert consultas[0]["package"]["name"] == "requests"
    assert consultas[0]["package"]["ecosystem"] == "PyPI"
    assert consultas[0]["version"] == "2.19.0"


def test_revisar_nombre_sospechoso():
    cliente = ClienteFalso(datos={"results": [{}]})

    resultado = revisar(["reqeusts==1.0"], cliente=cliente)

    assert resultado["sin_red"] is False
    assert len(resultado["alertas"]) == 1
    assert "se parece a requests" in resultado["alertas"][0]
    assert resultado["paquetes"][0]["parecido_a"] == "requests"


def test_revisar_sin_red():
    cliente = ClienteFalso(error=httpx.ConnectError("sin conexión"))

    resultado = revisar(["reqeusts==1.0", "requests==2.19.0"], cliente=cliente)

    assert resultado["sin_red"] is True
    assert any("no se pudo consultar OSV" in a for a in resultado["alertas"])
    assert any("se parece a requests" in a for a in resultado["alertas"])
    assert resultado["paquetes"][0]["vulnerabilidades"] == []


def test_revisar_solo_local_no_sale_a_osv():
    """Tablero #94: de un proyecto solo_local ni los nombres de sus paquetes salen; el parecido sí se revisa."""
    cliente = ClienteFalso(error=AssertionError("no debía consultar OSV"))

    resultado = revisar(["reqeusts==1.0"], cliente=cliente, consultar_red=False)

    assert cliente.llamadas == []
    assert any("no se consultó OSV" in a for a in resultado["alertas"])
    assert any("se parece a requests" in a for a in resultado["alertas"])
