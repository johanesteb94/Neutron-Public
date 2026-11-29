"""Gemini directo y Colibri en el broker y la escalera (2026-11-07). OmniRoute se probó y se quitó."""

from puente import broker, gasto, laboratorio
from puente.config import CONFIG


def test_colibri_es_local_y_no_pide_llave():
    assert "colibri" in broker.SIN_LLAVE
    assert broker.PROVEEDORES["colibri"][0].startswith("http://127.0.0.1:")
    assert broker.salud()["proveedores"]["colibri"] is True
    assert "omniroute" not in broker.PROVEEDORES


def test_gemini_y_colibri_son_gratis():
    assert not gasto.es_pago("gemini/gemini-3.5-flash")
    assert not gasto.es_pago("colibri/qwen3-coder-30b")


def test_la_escalera_salta_gemini_y_go_sin_llave(monkeypatch):
    monkeypatch.setitem(CONFIG["opencode"], "escalera",
                        ["opencode/x-free", "gemini/gemini-3.5-flash", "go/y", "deepseek/z"])
    monkeypatch.setattr(laboratorio.opencode, "hay_v2", lambda: True)
    llaves = {"DEEPSEEK_API_KEY": "k"}
    monkeypatch.setattr(broker, "llave", lambda v: llaves.get(v, ""))
    assert laboratorio.escalera() == ["opencode/x-free", "deepseek/z"]
    llaves["GEMINI_API_KEY"] = "k"
    assert laboratorio.escalera() == ["opencode/x-free", "gemini/gemini-3.5-flash", "deepseek/z"]
