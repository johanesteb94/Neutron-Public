"""Pruebas de la ruta y la interfaz para agregar/quitar IAs web propias del dueño.

Sin red ni navegador real: datos/asesores.json se apunta a tmp_path y se limpia en
PLATAFORMAS lo que cada prueba agregue.
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from puente import asesores_web, panel


@pytest.fixture
def base(tmp_path, monkeypatch):
    """asesores.json en tmp_path y limpieza de lo que la prueba agregue a PLATAFORMAS."""
    monkeypatch.setattr(asesores_web, "DATOS", tmp_path)
    antes = set(asesores_web.PLATAFORMAS)
    yield tmp_path
    for clave in set(asesores_web.PLATAFORMAS) - antes:
        asesores_web.PLATAFORMAS.pop(clave, None)


# ---- agregar ------------------------------------------------------------------

def test_agregar_sin_x_orq_da_403(base):
    c = TestClient(panel.app)
    r = c.post("/api/asesores_web/agregar",
               json={"nombre": "Mi IA", "url": "https://chat.ejemplo.com/"})
    assert r.status_code == 403


def test_agregar_queda_en_plataformas(base):
    c = TestClient(panel.app)
    r = c.post("/api/asesores_web/agregar",
               json={"nombre": "Mi IA", "url": "https://chat.ejemplo.com/"},
               headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    clave = r.json()["clave"]
    assert clave in asesores_web.PLATAFORMAS


def test_agregar_url_sin_https_da_400(base):
    c = TestClient(panel.app)
    r = c.post("/api/asesores_web/agregar",
               json={"nombre": "Mi IA", "url": "http://x.com"},
               headers={"X-Orq": "1"})
    assert r.status_code == 400
    assert "https" in r.json()["detail"]


# ---- quitar -------------------------------------------------------------------

def test_quitar_del_codigo_da_400(base):
    c = TestClient(panel.app)
    r = c.post("/api/asesores_web/quitar", json={"clave": "chatgpt"}, headers={"X-Orq": "1"})
    assert r.status_code == 400


def test_quitar_la_agregada_la_saca_de_plataformas(base):
    c = TestClient(panel.app)
    r = c.post("/api/asesores_web/agregar",
               json={"nombre": "Mi IA", "url": "https://chat.ejemplo.com/"},
               headers={"X-Orq": "1"})
    clave = r.json()["clave"]
    r = c.post("/api/asesores_web/quitar", json={"clave": clave}, headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    assert clave not in asesores_web.PLATAFORMAS


# ---- plantilla ----------------------------------------------------------------

def test_plantilla_contiene_el_formulario():
    raiz = Path(__file__).resolve().parent.parent
    html = (raiz / "puente" / "panel" / "plantilla.html").read_text(encoding="utf-8")
    assert 'id="asesorNuevo"' in html
    assert "Agregar mi IA" in html
    assert "/api/asesores_web/agregar" in html
    assert "data-quitar" in html

    # Un <label> visible para cada uno de los dos campos.
    inicio = html.index('id="asesorNuevo"')
    fin = html.index("</form>", inicio)
    formulario = html[inicio:fin]
    assert formulario.count("<label") >= 2
