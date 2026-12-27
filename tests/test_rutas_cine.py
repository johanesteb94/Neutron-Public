"""El módulo Cine 3D del Estudio: rutas del panel, sin red, sin tarjeta y sin lanzar nada."""
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from puente import cine3d, panel, video_local
from puente.rutas import cine

EJEMPLO = json.loads((cine3d.KIT / "ejemplo-ficha" / "pelicula.json").read_text(encoding="utf-8"))
EJEMPLO["planos"]["app"]["escena"]["piezas"][-1].pop("imagen")


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(cine3d, "base", lambda: tmp_path / "cine3d")
    monkeypatch.setattr(cine3d, "RAIZ", tmp_path)
    monkeypatch.setattr(cine3d, "faltantes", lambda: [])
    monkeypatch.setattr(panel, "_origen_local", lambda r: None)
    monkeypatch.setattr(video_local, "ollama_en_gpu", lambda: [])
    app = FastAPI()
    app.include_router(cine.router)
    return TestClient(app)


def test_armar_y_cambiar_una_pelicula(cliente, monkeypatch):
    pedidos = []

    def modelo(p, *a, **k):
        pedidos.append(p)
        return json.dumps(EJEMPLO)
    monkeypatch.setattr(cine3d.modelos, "ollama_chat", modelo)
    for esperado in ("una-luz-en-el-taller-de", "una-luz-en-el-taller-de-2"):
        r = cliente.post("/api/estudio/cine/planear", json={"idea": "Una luz en el taller de noche", "motor": "ollama"})
        assert r.status_code == 200 and r.json()["nombre"] == esperado
    r = cliente.post("/api/estudio/cine/planear", json={"nombre": esperado, "cambio": "que diga hola mundo", "motor": "ollama"})
    assert r.json()["nombre"] == esperado and "deja lo demás" in pedidos[-1]
    d = cliente.get("/api/estudio/cine").json()
    assert [p["nombre"] for p in d["peliculas"]] == [esperado, "una-luz-en-el-taller-de"]     # la última, primero
    assert d["peliculas"][0]["titulo"].startswith("Una luz") and not d["peliculas"][0]["listo"] and d["peliculas"][0]["total"] == 273


def test_pide_permiso_antes_de_soltar_la_tarjeta(cliente, monkeypatch):
    cine3d.guardar("uno", EJEMPLO)
    hecho = []
    monkeypatch.setattr(video_local, "ollama_en_gpu", lambda: [{"nombre": "x", "vram_gb": 2}])
    monkeypatch.setattr(video_local, "liberar_gpu", lambda: hecho.append("libre"))
    monkeypatch.setattr(cine3d, "lanzar", lambda n, orden: hecho.append(orden) or {"minutos": 3})
    r = cliente.post("/api/estudio/cine/hacer", json={"nombre": "uno"})
    assert r.status_code == 409 and "tarjeta de video" in r.json()["detail"] and hecho == []
    assert cliente.post("/api/estudio/cine/hacer", json={"nombre": "uno", "liberar_gpu": True}).status_code == 200
    assert hecho == ["libre", "todo"]


def test_el_video_terminado_llega_solo_a_tus_medios_una_vez(cliente, tmp_path):
    import os
    import time
    cine3d.guardar("uno", EJEMPLO)
    v = cine3d.carpeta("uno") / "videos" / "video.mp4"
    v.parent.mkdir()
    v.write_bytes(b"video")
    os.utime(v, (time.time() + 5, time.time() + 5))
    for _ in range(2):
        assert cliente.get("/api/estudio/cine").json()["peliculas"][0]["listo"]
    assert len(list((tmp_path / "datos" / "estudio").glob("*.mp4"))) == 1


def test_una_prueba_de_la_version_anterior_no_se_muestra(cliente):
    import os
    cine3d.guardar("uno", EJEMPLO)
    f = cine3d.carpeta("uno") / "pruebas" / "lamina.png"
    f.parent.mkdir()
    f.write_bytes(b"x")
    assert cliente.get("/api/estudio/cine").json()["peliculas"][0]["lamina"]
    os.utime(f, (1000, 1000))
    assert not cliente.get("/api/estudio/cine").json()["peliculas"][0]["lamina"]


def test_errores_en_palabras(cliente):
    assert cliente.post("/api/estudio/cine/planear", json={"idea": "x"}).status_code == 400
    assert cliente.post("/api/estudio/cine/hacer", json={"nombre": "../x"}).status_code == 400
    assert cliente.post("/api/estudio/cine/detener", json={"nombre": "uno"}).status_code == 400
    assert cliente.post("/api/estudio/cine/otra", json={}).status_code == 404
    assert cliente.get("/estudio/cine/..%2F..%2Fx/lamina").status_code == 404
    assert cliente.get("/estudio/cine/uno/lamina").status_code == 404
