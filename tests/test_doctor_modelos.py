"""Doctor: los modelos locales que usa Neutron (2026-11-11). Un equipo nuevo solo recibe el instalador: Ollama no viaja."""

import httpx
import pytest

from puente import doctor


class Respuesta:
    def __init__(self, datos, codigo=200):
        self.datos, self.status_code, self.text = datos, codigo, str(datos)

    def json(self):
        return self.datos


@pytest.fixture
def config(monkeypatch):
    monkeypatch.setitem(doctor.CONFIG, "ollama", {"url": "http://x", "modelo_lector": "bonsai-2:4b",
                                                  "modelo_vectores": "embeddinggemma-2"})
    monkeypatch.setitem(doctor.CONFIG, "lecciones", {"modelo": "gemma4:e4b"})
    monkeypatch.setitem(doctor.CONFIG, "encargos", {})
    monkeypatch.setattr(doctor, "_descarga", {"modelos": [], "hechos": [], "error": "", "activa": False})


def test_dice_cuales_faltan_y_para_que(config, monkeypatch):
    monkeypatch.setattr(doctor.httpx, "get", lambda *a, **k: Respuesta({"models": [{"name": "embeddinggemma-2:latest"}]}))
    filas = {r["nombre"]: r for r in doctor.ollama()}
    m = filas["Modelos locales"]
    assert m["estado"] == "aviso" and m["accion"] == "descargar_modelos"
    assert "bonsai-2:4b (vigilantes" in m["detalle"] and "gemma4:e4b (lecciones, encargos" in m["detalle"]
    assert "embeddinggemma" not in m["detalle"]


def test_sin_ollama_es_un_aviso_que_explica(config, monkeypatch):
    def caido(*a, **k):
        raise httpx.ConnectError("no")
    monkeypatch.setattr(doctor.httpx, "get", caido)
    (r,) = doctor.ollama()
    assert r["estado"] == "aviso" and "ollama.com" in r["arreglo"]


def test_descargar_solo_baja_lo_que_falta(config, monkeypatch):
    monkeypatch.setattr(doctor.httpx, "get", lambda *a, **k: Respuesta({"models": [{"name": "bonsai-2:4b"}]}))
    pedidos = []
    monkeypatch.setattr(doctor.httpx, "post", lambda url, json, timeout: pedidos.append(json["model"])
                        or Respuesta({"status": "success"}))

    class Hilo:
        def __init__(self, target, **k):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(doctor.threading, "Thread", Hilo)
    assert "Descargando" in doctor.arreglar("descargar_modelos")
    assert pedidos == ["embeddinggemma-2:latest", "gemma4:e4b"] and not doctor._descarga["error"]
