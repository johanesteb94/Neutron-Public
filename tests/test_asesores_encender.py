"""Encender los asesores desde el panel (2026-12-02): en un equipo recién instalado no hay equipo.yaml, venían apagados
y la tarjeta se escondía sin decir cómo encenderlos. Sin red: equipo.yaml en tmp_path y CONFIG restaurada."""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from puente import asesores_web, panel

H = {"X-Orq": "1"}


@pytest.fixture
def apagados(monkeypatch, tmp_path):
    conf = dict(asesores_web.CONFIG.get("asesores_web") or {}, activo=False)
    monkeypatch.setitem(asesores_web.CONFIG, "asesores_web", conf)
    archivo = tmp_path / "equipo.yaml"
    monkeypatch.setattr(asesores_web, "EQUIPO_YAML", archivo)
    return archivo


def _cargar(archivo: Path) -> dict:
    return yaml.safe_load(archivo.read_text(encoding="utf-8"))


def test_sin_equipo_yaml_lo_crea_y_enciende_al_momento(apagados):
    assert not asesores_web.NavegadorAsesores.activo()
    asesores_web.encender()
    assert _cargar(apagados) == {"asesores_web": {"activo": True}}
    assert asesores_web.NavegadorAsesores.activo()


def test_solo_cambia_activo_y_conserva_lo_demas(apagados):
    apagados.write_bytes(
        "# mi equipo\r\npersona: Ana\r\nasesores_web:\r\n  activo: false  # viejo\r\n  extra:\r\n"
        "    mia: {nombre: Mía, url: 'https://chat.ejemplo.com/', tipo: open_webui}\r\n"
        "modelos_locales:\r\n  conservar: [gemma]\r\n".encode("utf-8"))
    asesores_web.encender()
    crudo = apagados.read_bytes()
    assert b"\r\n" in crudo and b"# mi equipo" in crudo
    datos = _cargar(apagados)
    assert datos["asesores_web"]["activo"] is True
    assert datos["asesores_web"]["extra"]["mia"]["tipo"] == "open_webui"
    assert datos["persona"] == "Ana" and datos["modelos_locales"] == {"conservar": ["gemma"]}


def test_bloque_sin_activo_lo_agrega_con_su_sangria(apagados):
    apagados.write_text("asesores_web:\n    cortesia: false\npersona: Ana\n", encoding="utf-8")
    asesores_web.encender()
    assert _cargar(apagados) == {"asesores_web": {"cortesia": False, "activo": True}, "persona": "Ana"}


def test_equipo_yaml_raro_no_se_toca(apagados):
    apagados.write_text("- una lista\n- no un mapa\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        asesores_web.encender()
    assert apagados.read_text(encoding="utf-8") == "- una lista\n- no un mapa\n"
    assert not asesores_web.NavegadorAsesores.activo()


def test_la_ruta_pide_x_orq_y_enciende(apagados):
    c = TestClient(panel.app)
    assert c.post("/api/asesores_web/encender", json={}).status_code == 403
    r = c.post("/api/asesores_web/encender", json={}, headers=H)
    assert r.status_code == 200, r.text
    assert _cargar(apagados)["asesores_web"]["activo"] is True


def test_el_panel_ofrece_encender_en_vez_de_esconder():
    html = (Path(panel.__file__).parent / "panel" / "plantilla.html").read_text(encoding="utf-8")
    assert "if(!d.activo){card.hidden=true" not in html
    assert "Encender asesores" in html and "/api/asesores_web/encender" in html
