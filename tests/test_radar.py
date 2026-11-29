"""Pruebas de puente.radar, sin red."""

import pytest

from puente.radar import (
    atraso,
    leer_proyecto,
    revisar,
    ultima_version,
    version_tupla,
)


class RespuestaFalsa:
    """Respuesta mínima que imita a httpx.Response."""

    def __init__(self, datos=None, status_code=200):
        self._datos = datos if datos is not None else {}
        self.status_code = status_code

    def json(self):
        return self._datos


class ClienteFalso:
    """Cliente guionado por URL: registra las peticiones y devuelve lo pedido."""

    def __init__(self, respuestas=None, errores=None):
        self.respuestas = respuestas or {}
        self.errores = errores or {}
        self.llamadas = []

    def get(self, url, timeout=None, headers=None):
        self.llamadas.append({"url": url, "timeout": timeout, "headers": headers})
        if url in self.errores:
            raise self.errores[url]
        return self.respuestas.get(url, RespuestaFalsa(status_code=404))


@pytest.mark.parametrize(
    ("version", "esperado"),
    [
        ("v3.18.4", (3, 18, 4)),
        ("2.32.3rc1", (2, 32, 3)),
        ("", ()),
        ("sin numeros", ()),
    ],
)
def test_version_tupla(version, esperado):
    assert version_tupla(version) == esperado


@pytest.mark.parametrize(
    ("actual", "ultima", "esperado"),
    [
        ("3.1.0", "3.18.4", "menor"),
        ("1.9", "2.0", "mayor"),
        ("2.0.1", "2.0.3", "parche"),
        ("2.0", "2.0", "al_dia"),
        ("3.0", "2.9", "al_dia"),
        ("", "1", "desconocido"),
    ],
)
def test_atraso(actual, ultima, esperado):
    assert atraso(actual, ultima) == esperado


def test_ultima_version_github():
    url = "https://api.github.com/repos/ngrok/ngrok/releases/latest"
    cliente = ClienteFalso(
        {
            url: RespuestaFalsa(
                {
                    "tag_name": "v3.18.4",
                    "html_url": "https://github.com/ngrok/ngrok/releases/tag/v3.18.4",
                    "published_at": "2026-10-01T00:00:00Z",
                }
            )
        }
    )
    assert ultima_version("github", "ngrok/ngrok", cliente) == "3.18.4"
    assert cliente.llamadas[0]["url"] == url
    assert cliente.llamadas[0]["timeout"] == 15


def test_ultima_version_404_devuelve_vacio():
    cliente = ClienteFalso()
    assert ultima_version("pypi", "no-existe", cliente) == ""
    assert ultima_version("npm", "no-existe", cliente) == ""
    assert ultima_version("github", "dueno/no-existe", cliente) == ""


def test_ultima_version_pypi_y_npm():
    url_pypi = "https://pypi.org/pypi/requests/json"
    url_npm = "https://registry.npmjs.org/express/latest"
    cliente = ClienteFalso(
        {
            url_pypi: RespuestaFalsa({"info": {"version": "2.32.3"}}),
            url_npm: RespuestaFalsa({"version": "4.19.2"}),
        }
    )
    assert ultima_version("pypi", "requests", cliente) == "2.32.3"
    assert ultima_version("npm", "express", cliente) == "4.19.2"


def test_ultima_version_error_de_red():
    url = "https://pypi.org/pypi/requests/json"
    cliente = ClienteFalso(errores={url: OSError("sin red")})
    with pytest.raises(RuntimeError, match="no se pudo consultar requests"):
        ultima_version("pypi", "requests", cliente)


def _proyecto(tmp_path):
    (tmp_path / "requirements.txt").write_text("requests==2.19.0\n", encoding="utf-8")
    (tmp_path / "package.json").write_text(
        '{"dependencies": {"express": "^4.17.1"}}', encoding="utf-8"
    )
    (tmp_path / "neutron-radar.yaml").write_text(
        "herramientas:\n"
        "  - nombre: ngrok\n"
        "    fuente: github\n"
        "    repo: ngrok/ngrok\n"
        "    version: 3.1.0\n",
        encoding="utf-8",
    )
    return tmp_path


def test_leer_proyecto(tmp_path):
    elementos = leer_proyecto(_proyecto(tmp_path))
    assert {e["nombre"]: e for e in elementos} == {
        "requests": {
            "nombre": "requests",
            "fuente": "pypi",
            "version": "2.19.0",
            "repo": "",
        },
        "express": {
            "nombre": "express",
            "fuente": "npm",
            "version": "4.17.1",
            "repo": "",
        },
        "ngrok": {
            "nombre": "ngrok",
            "fuente": "github",
            "version": "3.1.0",
            "repo": "ngrok/ngrok",
        },
    }


def test_leer_proyecto_pyproject(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        "[project]\n"
        "dependencies = [\n"
        '  "requests==2.19.0",\n'
        '  "httpx>=0.27",\n'
        "]\n",
        encoding="utf-8",
    )
    elementos = leer_proyecto(tmp_path)
    assert [(e["nombre"], e["version"]) for e in elementos] == [
        ("requests", "2.19.0"),
        ("httpx", ""),
    ]


def test_revisar(tmp_path):
    cliente = ClienteFalso(
        {
            "https://pypi.org/pypi/requests/json": RespuestaFalsa(
                {"info": {"version": "2.32.3"}}
            ),
            "https://registry.npmjs.org/express/latest": RespuestaFalsa(
                {"version": "5.0.0"}
            ),
            "https://api.github.com/repos/ngrok/ngrok/releases/latest": RespuestaFalsa(
                {"tag_name": "v3.18.4"}
            ),
        }
    )
    resultado = revisar(_proyecto(tmp_path), cliente)

    assert resultado["errores"] == []
    por_nombre = {e["nombre"]: e for e in resultado["elementos"]}
    assert por_nombre["requests"]["ultima"] == "2.32.3"
    assert por_nombre["requests"]["atraso"] == "menor"
    assert por_nombre["express"]["atraso"] == "mayor"
    assert por_nombre["ngrok"]["atraso"] == "menor"

    avisos = resultado["avisos"]
    assert len(avisos) == 3
    assert "express" in avisos[0] and "mayor" in avisos[0]
    assert "requests 2.19.0" in avisos[1] and "menor" in avisos[1]
    assert "ngrok" in avisos[2] and "3.18.4" in avisos[2]


def test_revisar_sin_version_fija(tmp_path):
    (tmp_path / "package.json").write_text(
        '{"dependencies": {"express": "latest"}}', encoding="utf-8"
    )
    cliente = ClienteFalso(
        {
            "https://registry.npmjs.org/express/latest": RespuestaFalsa(
                {"version": "5.0.0"}
            )
        }
    )
    resultado = revisar(tmp_path, cliente)
    assert resultado["elementos"][0]["atraso"] == "desconocido"
    assert any("no tiene versión fija" in aviso for aviso in resultado["avisos"])


def test_revisar_un_error_no_detiene_los_demas(tmp_path):
    (tmp_path / "requirements.txt").write_text(
        "requests==2.19.0\nhttpx==0.27.0\n", encoding="utf-8"
    )
    cliente = ClienteFalso(
        {
            "https://pypi.org/pypi/httpx/json": RespuestaFalsa(
                {"info": {"version": "0.28.1"}}
            )
        },
        errores={"https://pypi.org/pypi/requests/json": OSError("sin red")},
    )
    resultado = revisar(tmp_path, cliente)

    assert len(resultado["errores"]) == 1
    assert "requests" in resultado["errores"][0]
    por_nombre = {e["nombre"]: e for e in resultado["elementos"]}
    assert por_nombre["httpx"]["ultima"] == "0.28.1"
    assert por_nombre["httpx"]["atraso"] == "menor"
    assert any("httpx" in aviso for aviso in resultado["avisos"])
