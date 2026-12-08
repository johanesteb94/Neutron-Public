"""Rutas de la voz local (puente/rutas/voz.py).

App propia con el router incluido. Se cambia RAIZ a una carpeta temporal y se reemplaza _voz:
nada de red, nada de piper y no se toca el paquetes.json del dueño.
"""

import threading
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from puente.rutas import voz


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setattr(voz, "RAIZ", tmp_path)
    app = FastAPI()
    app.include_router(voz.router)
    return TestClient(app)


def test_voz_exige_x_orq(cliente):
    assert cliente.get("/api/estudio/voz").status_code == 403


def test_voz_trae_estado_voces_instalacion_y_sugerencia(cliente, monkeypatch):
    class Falso:
        def estado(self):
            return {"instalado": False, "carpeta": None, "piper": None, "voces": []}

    monkeypatch.setattr(voz, "_voz", lambda: Falso())
    r = cliente.get("/api/estudio/voz", headers={"X-Orq": "1"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["estado"] == {"instalado": False, "carpeta": None, "piper": None, "voces": []}
    assert cuerpo["instalacion"]["corriendo"] is False
    assert cuerpo["instalacion"]["inicio"] is None
    assert isinstance(cuerpo["sugerencia"], str)
    assert cuerpo["sugerencia"].endswith("Neutron-paquetes\\voz")
    ids = [v["id"] for v in cuerpo["voces"]]
    assert "claude" in ids and "ald" in ids
    assert all(set(v) == {"id", "nombre", "licencia"} for v in cuerpo["voces"])


def test_revisar_devuelve_la_info_del_destino(cliente, monkeypatch):
    class Falso:
        def revisar_destino(self, destino):
            return {"destino": destino, "unidad": "D:", "libre_gb": 100.0,
                    "alcanza": True, "aviso": ""}

    monkeypatch.setattr(voz, "_voz", lambda: Falso())
    r = cliente.post("/api/estudio/voz/revisar", json={"destino": "D:\\voz"},
                     headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json()["unidad"] == "D:"


def test_instalar_sin_confirmo_da_400(cliente, monkeypatch):
    class Falso:
        def instalar(self, *a, **kw):
            raise AssertionError("no debe instalarse")

    monkeypatch.setattr(voz, "_voz", lambda: Falso())
    r = cliente.post("/api/estudio/voz/instalar", json={"destino": "D:\\voz"},
                     headers={"X-Orq": "1"})
    assert r.status_code == 400
    assert "Confirma la instalación" in r.json()["detail"]


def test_instalar_con_confirmo_llama_al_falso_en_un_hilo(cliente, monkeypatch):
    empezado = threading.Event()
    liberar = threading.Event()
    llamadas = []

    class Falso:
        def instalar(self, destino, avance=None):
            llamadas.append((destino, avance))
            empezado.set()
            liberar.wait(10)
            return {"ok": True, "carpeta": destino, "segundos": 0.1}

    monkeypatch.setattr(voz, "_voz", lambda: Falso())
    with voz._BLOQUEO:
        voz._INSTALACION.update(corriendo=False, paso="", inicio=None, resultado=None)

    r = cliente.post("/api/estudio/voz/instalar",
                     json={"destino": "D:\\voz", "confirmo": True},
                     headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "empezo": True}

    assert empezado.wait(5), "el hilo no arrancó"
    assert len(llamadas) == 1
    destino, avance = llamadas[0]
    assert destino == "D:\\voz"
    assert callable(avance)
    avance("descargar piper")
    with voz._BLOQUEO:
        assert voz._INSTALACION["paso"] == "descargar piper"

    r2 = cliente.post("/api/estudio/voz/instalar",
                      json={"destino": "D:\\voz", "confirmo": True},
                      headers={"X-Orq": "1"})
    assert r2.status_code == 409
    assert "Ya se está instalando" in r2.json()["detail"]

    liberar.set()
    tope = time.time() + 5
    while time.time() < tope:
        with voz._BLOQUEO:
            if not voz._INSTALACION["corriendo"]:
                break
        time.sleep(0.05)
    with voz._BLOQUEO:
        assert voz._INSTALACION["corriendo"] is False
        assert voz._INSTALACION["resultado"]["ok"] is True


def test_probar_llama_a_hablar_y_devuelve_el_nombre(cliente, monkeypatch):
    llamadas = []

    class Falso:
        def hablar(self, texto, salida, voz="claude", **kw):
            llamadas.append((texto, salida, voz))
            return {"ok": True, "error": ""}

    monkeypatch.setattr(voz, "_voz", lambda: Falso())
    r = cliente.post("/api/estudio/voz/probar",
                     json={"voz": "claude", "texto": "Hola, soy Neutron."},
                     headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "nombre": "prueba-voz-claude.wav", "aviso": ""}
    assert len(llamadas) == 1
    texto, salida, voz_usada = llamadas[0]
    assert voz_usada == "claude"
    assert texto == "Hola, soy Neutron."
    assert salida == Path(voz.RAIZ) / "datos" / "estudio" / "prueba-voz-claude.wav"


def test_probar_voz_desconocida_da_400(cliente):
    r = cliente.post("/api/estudio/voz/probar",
                     json={"voz": "zzz", "texto": "hola"},
                     headers={"X-Orq": "1"})
    assert r.status_code == 400


def test_instalar_lola_exige_confirmar_y_corre_en_un_hilo(cliente, monkeypatch):
    """Lola (Qwen3, ~6 GB y tarjeta de video) se instala aparte y solo si se confirma."""
    hecho = threading.Event()

    class Falso:
        def instalar_qwen(self, avisar=None):
            avisar("Lola: modelo (~2,4 GB)")
            hecho.set()
            return {"ok": True, "carpeta": r"E:\voz\qwen3"}

    monkeypatch.setattr(voz, "_voz", lambda: Falso())
    with voz._BLOQUEO:
        voz._INSTALACION.update(corriendo=False, paso="", inicio=None, resultado=None)
    sin = cliente.post("/api/estudio/voz/instalar_natural", json={}, headers={"X-Orq": "1"})
    assert sin.status_code == 400
    assert cliente.post("/api/estudio/voz/instalar_natural", json={"confirmo": True}).status_code == 403
    r = cliente.post("/api/estudio/voz/instalar_natural", json={"confirmo": True}, headers={"X-Orq": "1"})
    assert r.json() == {"ok": True, "empezo": True} and hecho.wait(5)
    tope = time.time() + 5
    while time.time() < tope:
        with voz._BLOQUEO:
            if not voz._INSTALACION["corriendo"]:
                break
        time.sleep(0.05)
    with voz._BLOQUEO:
        assert voz._INSTALACION["resultado"]["ok"] and voz._INSTALACION["paso"] == "Lola: modelo (~2,4 GB)"
