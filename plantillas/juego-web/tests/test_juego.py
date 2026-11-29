"""Pruebas de la plantilla juego-web, sin node ni navegador.

Comprueban la estructura: que el HTML referencia el juego y tiene el canvas,
que juego.js expone window.Juego con las funciones puras, que no hay
dependencias externas y que checks.yaml y neutron.yaml cargan con sus campos.
"""

from pathlib import Path

import yaml

# Carpeta raíz de la plantilla: el directorio padre de esta carpeta tests/.
RAIZ = Path(__file__).resolve().parent.parent


def _leer(nombre):
    return (RAIZ / nombre).read_text(encoding="utf-8")


def test_index_html_referencia_el_juego_y_tiene_el_canvas():
    html = _leer("index.html")
    assert 'id="juego"' in html
    assert "juego.js" in html


def test_juego_js_expone_window_juego_con_las_funciones_puras():
    js = _leer("juego.js")
    assert "window.Juego" in js
    for funcion in ("crearEstado", "avanzar", "hayChoque"):
        assert funcion in js


def test_sin_dependencias_externas():
    for nombre in ("index.html", "juego.js"):
        texto = _leer(nombre)
        assert "http://" not in texto
        assert "https://" not in texto


def test_checks_yaml_tiene_los_checks_y_los_protegidos():
    checks = yaml.safe_load(_leer("checks.yaml"))
    nombres = [c["nombre"] for c in checks["checks"]]
    assert "Las pruebas pasan" in nombres
    assert "El juego carga sin errores" in nombres
    assert any(c["critico"] for c in checks["checks"])
    assert set(checks["protegidos"]) >= {"tests/", "checks.yaml", "neutron.yaml"}


def test_neutron_yaml_tiene_el_tipo_el_arranque_y_las_instrucciones():
    n = yaml.safe_load(_leer("neutron.yaml"))
    assert n["tipo"] == "juego-web"
    assert n["nombre"] == "Juego web"
    assert n["arranque"] == {"tipo": "estatico", "carpeta": ".", "inicio": "index.html"}
    assert isinstance(n["instrucciones"], str) and n["instrucciones"].strip()
