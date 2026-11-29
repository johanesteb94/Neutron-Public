"""Rutas del mapa de un proyecto (puente/rutas/mapa.py).

No corren Graphify: monkeypatch de catalogo.listar y de grafo.escribir_mapa. La app es propia, con el
router incluido, para no depender del panel entero.
"""

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from puente import catalogo, grafo
from puente.rutas import mapa


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    """App propia con el router y un proyecto «p» cuya carpeta existe."""
    carpeta = tmp_path / "proy"
    carpeta.mkdir()
    datos = {"p": {"ruta": str(carpeta), "existe": True, "privacidad": "solo_local"}}
    monkeypatch.setattr(catalogo, "listar", lambda: datos)
    app = FastAPI()
    app.include_router(mapa.router)
    c = TestClient(app)
    c.carpeta = carpeta
    return c


def test_sin_mapa_da_404(cliente):
    r = cliente.get("/mapa/p")
    assert r.status_code == 404
    assert "Todavía no hay mapa" in r.json()["detail"]


def test_con_mapa_sirve_el_html(cliente):
    arbol = cliente.carpeta / ".neutron" / "mapa" / "ARBOL.html"
    arbol.parent.mkdir(parents=True)
    arbol.write_text("<html>el mapa</html>", encoding="utf-8")

    r = cliente.get("/mapa/p")
    assert r.status_code == 200
    assert "el mapa" in r.text
    assert r.headers["cache-control"] == "no-store"


def test_armar_exige_x_orq(cliente):
    r = cliente.post("/api/proyectos/p/mapa")
    assert r.status_code == 403


def test_armar_llama_a_escribir_mapa(cliente, monkeypatch):
    llamadas = []

    def falso(ruta):
        llamadas.append(Path(ruta))
        arbol = Path(ruta) / ".neutron" / "mapa" / "ARBOL.html"
        arbol.parent.mkdir(parents=True, exist_ok=True)
        arbol.write_text("<html>recién hecho</html>", encoding="utf-8")
        return {"md": "x.md", "html": str(arbol)}

    monkeypatch.setattr(grafo, "escribir_mapa", falso)

    r = cliente.post("/api/proyectos/p/mapa", headers={"X-Orq": "1"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["ok"] is True
    assert cuerpo["url"] == "/mapa/p"
    assert isinstance(cuerpo["segundos"], float)
    assert llamadas == [cliente.carpeta]
    assert "recién hecho" in cliente.get("/mapa/p").text


def test_armar_si_escribir_mapa_falla(cliente, monkeypatch):
    monkeypatch.setattr(grafo, "escribir_mapa", lambda ruta: None)

    r = cliente.post("/api/proyectos/p/mapa", headers={"X-Orq": "1"})
    assert r.status_code == 500
    assert r.json() == {"ok": False, "error": "No se pudo armar el mapa"}


def test_proyecto_desconocido_da_404(cliente):
    r = cliente.get("/mapa/no-existe")
    assert r.status_code == 404
    assert "No conozco" in r.json()["detail"]


def test_carpeta_que_no_existe_da_404(cliente, monkeypatch):
    monkeypatch.setattr(catalogo, "listar", lambda: {"p": {"ruta": "Z:\\no\\esta", "existe": False}})
    r = cliente.get("/mapa/p")
    assert r.status_code == 404
    assert "La carpeta del proyecto no existe" in r.json()["detail"]


def test_estado_sin_mapa(cliente):
    r = cliente.get("/api/proyectos/p/mapa", headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == {"hay": False, "url": "/mapa/p", "fecha": None}


def test_estado_con_mapa_trae_la_fecha(cliente):
    arbol = cliente.carpeta / ".neutron" / "mapa" / "ARBOL.html"
    arbol.parent.mkdir(parents=True)
    arbol.write_text("<html></html>", encoding="utf-8")

    r = cliente.get("/api/proyectos/p/mapa", headers={"X-Orq": "1"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["hay"] is True
    assert cuerpo["url"] == "/mapa/p"
    assert isinstance(cuerpo["fecha"], str) and cuerpo["fecha"]


def test_estado_exige_x_orq(cliente):
    assert cliente.get("/api/proyectos/p/mapa").status_code == 403
