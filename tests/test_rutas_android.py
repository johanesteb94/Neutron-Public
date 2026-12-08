"""Rutas de la pestaña Android (puente/rutas/android.py) y resumen del entorno.

App propia con el router incluido, RAIZ en una carpeta temporal y android.* reemplazado:
nunca se corre adb, la Android CLI ni Java de verdad.
"""

import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from puente import android, registro
from puente.config import CONFIG
from puente.rutas import android as rutas_android


@pytest.fixture(autouse=True)
def sin_equipo_real(monkeypatch):
    """Ninguna prueba debe mirar el Android real de este equipo."""
    monkeypatch.setattr(android, "_unidades", lambda: [])


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setattr(rutas_android, "RAIZ", tmp_path)
    app = FastAPI()
    app.include_router(rutas_android.router)
    c = TestClient(app)
    c.capturas = tmp_path / "datos" / "android" / "capturas"
    c.tmp = tmp_path
    return c


def _base(tmp_path, piezas=("cli", "java", "adb")):
    base = tmp_path / "Neutron-paquetes" / "android"
    base.mkdir(parents=True, exist_ok=True)
    if "cli" in piezas:
        (base / "cli").mkdir(exist_ok=True)
        (base / "cli" / "android.exe").write_bytes(b"MZ")
    if "java" in piezas:
        (base / "jdk" / "bin").mkdir(parents=True, exist_ok=True)
        (base / "jdk" / "bin" / "java.exe").write_bytes(b"MZ")
    if "adb" in piezas:
        (base / "sdk" / "platform-tools").mkdir(parents=True, exist_ok=True)
        (base / "sdk" / "platform-tools" / "adb.exe").write_bytes(b"MZ")
    return base


def _apuntar(monkeypatch, base):
    monkeypatch.setitem(CONFIG.setdefault("android", {}), "base", str(base))


# --- Página y resumen -------------------------------------------------------------------------

def test_pagina_android(cliente):
    r = cliente.get("/android")
    assert r.status_code == 200
    assert "Android" in r.text
    assert "Tomar captura" in r.text
    assert r.headers["cache-control"] == "no-store"


def test_api_android_exige_x_orq(cliente):
    assert cliente.get("/api/android").status_code == 403


def test_api_android_devuelve_el_resumen(cliente, monkeypatch):
    resumen = {
        "listo": True,
        "faltantes": [],
        "base": "E:\\Neutron-paquetes\\android",
        "cli_version": "Android CLI 1.2.3",
        "java": 'openjdk version "21"',
        "sdk_paquetes": ["platform-tools", "platforms/android-35"],
        "telefonos": [{"serial": "R58", "estado": "device", "modelo": "Pixel"}],
    }
    monkeypatch.setattr(android, "resumen", lambda: resumen)
    r = cliente.get("/api/android", headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == resumen


# --- Capturas ---------------------------------------------------------------------------------

def test_captura_sin_x_orq_se_rechaza(cliente, monkeypatch):
    monkeypatch.setattr(android, "captura", lambda salida: {"ok": True, "detalle": "no"})
    assert cliente.post("/api/android/captura").status_code == 403


def test_captura_guarda_y_devuelve_el_nombre(cliente, monkeypatch):
    def falso(salida):
        Path(salida).write_bytes(b"\x89PNG\r\n\x1a\n")
        return {"ok": True, "salida": str(salida), "detalle": "Guardada"}

    monkeypatch.setattr(android, "captura", falso)
    r = cliente.post("/api/android/captura", headers={"X-Orq": "1"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["ok"] is True
    assert re.fullmatch(r"\d{8}-\d{6}\.png", cuerpo["nombre"])
    assert cuerpo["detalle"] == "Guardada"
    assert (cliente.capturas / cuerpo["nombre"]).is_file()


def test_servir_captura_exige_x_orq_y_devuelve_png(cliente):
    cliente.capturas.mkdir(parents=True, exist_ok=True)
    (cliente.capturas / "20261208-101010.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    assert cliente.get("/api/android/captura/20261208-101010.png").status_code == 403
    r = cliente.get("/api/android/captura/20261208-101010.png", headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content.startswith(b"\x89PNG")


def test_captura_nombre_invalido_o_fuera_da_404(cliente):
    for nombre in ("../x.png", "malo.png", "20261208-101010.png", "20261208-101010.jpg"):
        r = cliente.get(f"/api/android/captura/{nombre}", headers={"X-Orq": "1"})
        assert r.status_code == 404


# --- Instalar el APK de una tarea --------------------------------------------------------------

def test_instalar_sin_x_orq_se_rechaza(cliente):
    assert cliente.post("/api/android/instalar", json={"tarea": 7}).status_code == 403


def test_instalar_tarea_sin_apk_pide_compilar(cliente, monkeypatch):
    monkeypatch.setattr(registro, "conectar", lambda: object())
    monkeypatch.setattr(registro, "tarea", lambda con, tid: {"directorio": str(cliente.tmp)})
    r = cliente.post("/api/android/instalar", json={"tarea": 7}, headers={"X-Orq": "1"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["ok"] is False
    assert "Compila primero" in cuerpo["detalle"]
    assert cuerpo["apk"] == ""


def test_instalar_tarea_con_apk(cliente, monkeypatch):
    apk = cliente.tmp / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b"PK")
    monkeypatch.setattr(registro, "conectar", lambda: object())
    monkeypatch.setattr(registro, "tarea", lambda con, tid: {"directorio": str(cliente.tmp / "app")})
    monkeypatch.setattr(android, "instalar", lambda ruta: {"ok": True, "detalle": "Success"})
    r = cliente.post("/api/android/instalar", json={"tarea": 7}, headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "detalle": "Success", "apk": str(apk)}


def test_instalar_numero_que_no_sirve_da_400(cliente):
    r = cliente.post("/api/android/instalar", json={"tarea": "no"}, headers={"X-Orq": "1"})
    assert r.status_code == 400


# --- android.resumen --------------------------------------------------------------------------

def test_resumen_toma_la_ultima_linea_de_la_cli_y_la_primera_de_java(tmp_path, monkeypatch):
    base = _base(tmp_path)
    (base / "sdk" / "platforms" / "android-35").mkdir(parents=True)
    (base / "sdk" / "build-tools" / "35.0.0").mkdir(parents=True)
    _apuntar(monkeypatch, base)

    def correr(argv, **kw):
        if argv[0].endswith("android.exe"):
            assert "--no-metrics" in argv and "-V" in argv
            return SimpleNamespace(returncode=0, stdout="aviso de términos\nOtra advertencia\nAndroid CLI 1.2.3\n", stderr="")
        if argv[0].endswith("java.exe"):
            return SimpleNamespace(returncode=0, stdout="", stderr='openjdk version "21.0.1"\nsegunda línea\n')
        return SimpleNamespace(returncode=0, stdout="List of devices attached\nR58 device model:Pixel\n", stderr="")

    d = android.resumen(correr=correr)
    assert d["listo"] is True
    assert d["cli_version"] == "Android CLI 1.2.3"
    assert d["java"] == 'openjdk version "21.0.1"'
    assert d["base"] == str(base)
    assert d["sdk_paquetes"] == ["platform-tools", "platforms/android-35", "build-tools/35.0.0"]
    assert d["telefonos"] == [{"serial": "R58", "estado": "device", "modelo": "Pixel"}]


def test_resumen_si_una_herramienta_se_cuelga_no_falla(tmp_path, monkeypatch):
    base = _base(tmp_path)
    _apuntar(monkeypatch, base)

    def revienta(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 30)

    d = android.resumen(correr=revienta)
    assert d["cli_version"] == ""
    assert d["java"] == ""
    assert d["telefonos"] == []
    assert d["sdk_paquetes"] == ["platform-tools"]


def test_resumen_sin_entorno(tmp_path, monkeypatch):
    _apuntar(monkeypatch, tmp_path / "no-existe")
    d = android.resumen(correr=lambda *a, **k: pytest.fail("no debe correr nada"))
    assert d["listo"] is False
    assert d["faltantes"]
    assert d["base"] == ""
    assert d["cli_version"] == "" and d["java"] == ""
    assert d["sdk_paquetes"] == [] and d["telefonos"] == []
