"""Ningún agente lee llaves: reglas en cada sesión de OpenCode 2 y rechazo al pedir permiso.
La prueba con un modelo real y archivos canario se hizo a mano el 2026-11-01 (PROGRESO)."""

import pytest

from puente import opencode


@pytest.mark.parametrize("ruta", [".env", "a/.env", "C:/x/.env", r"proyecto\.env", ".env.local", "prod.env", ".ENV"])
def test_reconoce_archivos_de_llaves(ruta):
    assert opencode.es_secreto(ruta)


@pytest.mark.parametrize("ruta", [".env.ejemplo", ".venv/Scripts/python.exe", "entorno.py", "env.py", "*"])
def test_no_confunde_lo_demas(ruta):
    assert not opencode.es_secreto(ruta)


def test_un_env_dentro_de_la_carpeta_tambien_se_rechaza(tmp_path):
    pedido = {"action": "read", "resources": [str(tmp_path / ".env")]}
    assert opencode._permiso_v2(pedido, str(tmp_path)) == "reject"
    assert opencode._permiso_v2({"action": "read", "resources": [".env"]}, str(tmp_path)) == "reject"


def test_lo_normal_dentro_de_la_carpeta_se_concede(tmp_path):
    assert opencode._permiso_v2({"action": "read", "resources": [str(tmp_path / "a.py")]}, str(tmp_path)) == "once"


def test_las_reglas_niegan_consola_lectura_y_salir_de_la_carpeta():
    reglas = {(r["action"], r["resource"]) for r in opencode.REGLAS_SECRETOS}
    assert all(r["effect"] == "deny" for r in opencode.REGLAS_SECRETOS)
    assert ("read", "*.env") in reglas and ("shell", "*.env*") in reglas
    assert ("external_directory", "*") in reglas
