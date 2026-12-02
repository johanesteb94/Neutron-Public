"""Rutas del Estudio para efectos (Earshot) y música libre (Openverse): puente/rutas/sonidos.py. App propia, RAIZ en
una carpeta temporal y los módulos reemplazados: nada de red ni de Earshot."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from puente.rutas import sonidos

H = {"X-Orq": "1"}


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    monkeypatch.setattr(sonidos, "RAIZ", tmp_path)
    app = FastAPI()
    app.include_router(sonidos.router)
    return TestClient(app)


class _So:
    def __init__(self, instalado=True):
        self.instalado, self.pedidos = instalado, []

    def estado(self):
        return {"instalado": self.instalado, "carpeta": "D:/x" if self.instalado else None}

    def _modelo(self):
        return "bonsai-2:4b"

    def efecto(self, descripcion, salida, duracion, variantes):
        self.pedidos.append((descripcion, salida))
        salida.write_bytes(b"RIFF")
        return {"ok": True, "archivos": [str(salida)], "sonido": "door/shut", "pedido_en": "a door closing",
                "aproximado": False, "alternativas": ["door/close"], "resumen": "x", "segundos": 1.0}

    def texto(self, r):
        return "listo"


def test_exige_x_orq(cliente):
    assert cliente.get("/api/estudio/sonidos").status_code == 403
    assert cliente.post("/api/estudio/libre/buscar", json={"consulta": "x"}).status_code == 403


def test_estado_y_sugerencia(cliente, monkeypatch):
    monkeypatch.setattr(sonidos, "_so", lambda: _So(False))
    r = cliente.get("/api/estudio/sonidos", headers=H).json()
    assert r["estado"]["instalado"] is False and r["sugerencia"].endswith("Neutron-paquetes\\sonido")


def test_instalar_pide_confirmacion(cliente, monkeypatch):
    monkeypatch.setattr(sonidos, "_so", lambda: _So(False))
    assert cliente.post("/api/estudio/sonidos/instalar", headers=H, json={"destino": "D:/x"}).status_code == 400


def test_efecto_queda_en_el_estudio_con_ficha(cliente, monkeypatch, tmp_path):
    so = _So()
    monkeypatch.setattr(sonidos, "_so", lambda: so)
    r = cliente.post("/api/estudio/sonidos/efecto", headers=H, json={"descripcion": "una puerta que se cierra"})
    assert r.status_code == 200, r.text
    cuerpo = r.json()
    assert cuerpo["nombres"] == ["sonidos/una-puerta-que-se-cierra-1.wav"]
    assert (tmp_path / "datos" / "estudio" / "sonidos" / "una-puerta-que-se-cierra-1.wav.json").is_file()
    r2 = cliente.post("/api/estudio/sonidos/efecto", headers=H, json={"descripcion": "una puerta que se cierra"})
    assert r2.json()["nombres"] == ["sonidos/una-puerta-que-se-cierra-2.wav"]  # no pisa el anterior
    assert cliente.post("/api/estudio/sonidos/efecto", headers=H, json={"descripcion": " "}).status_code == 400


def test_libre_buscar_y_descargar(cliente, monkeypatch, tmp_path):
    from puente import audio_libre as al

    def buscar(consulta, tipo, largo, maximo):
        return {"consulta_en": "calm piano music", "traducida": True, "total": 1, "resultados": [
            {"id": "x", "titulo": "Calma", "autor": "Ana", "licencia_texto": "CC0", "duracion_s": 30.0,
             "proveedor": "freesound", "pagina": "https://f/1", "archivo_url": "https://f/1.mp3", "extra": 1}]}

    def descargar(ident, carpeta):
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / "calma-x.mp3").write_bytes(b"ID3")
        return {"archivo": str(carpeta / "calma-x.mp3"), "credito": "Calma de Ana", "aviso": ""}

    monkeypatch.setattr(al, "buscar", buscar)
    monkeypatch.setattr(al, "descargar", descargar)
    r = cliente.post("/api/estudio/libre/buscar", headers=H, json={"consulta": "piano tranquilo", "tipo": "musica"})
    assert r.status_code == 200 and "extra" not in r.json()["resultados"][0]
    d = cliente.post("/api/estudio/libre/descargar", headers=H, json={"id": "x"}).json()
    assert d["nombre"] == "audio_libre/calma-x.mp3" and d["credito"] == "Calma de Ana"


def test_imagenes_buscar_y_descargar(cliente, monkeypatch):
    from puente import imagen_libre as il

    def buscar(consulta, tipo, forma, maximo):
        assert (tipo, forma) == ("foto", "vertical")
        return {"consulta_en": "mountain", "traducida": True, "total": 1, "resultados": [
            {"id": "x", "titulo": "Montaña", "autor": "Ana", "licencia_texto": "CC0", "formato": "jpg", "ancho": 10,
             "alto": 20, "proveedor": "flickr", "pagina": "https://f/1", "miniatura": "https://t/1", "extra": 1}]}

    def descargar(ident, carpeta):
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / "montana-x.jpg").write_bytes(b"\xff\xd8\xff")
        return {"archivo": str(carpeta / "montana-x.jpg"), "credito": "Montaña de Ana", "aviso": ""}

    monkeypatch.setattr(il, "buscar", buscar)
    monkeypatch.setattr(il, "descargar", descargar)
    r = cliente.post("/api/estudio/imagenes/buscar", headers=H,
                     json={"consulta": "montaña", "tipo": "foto", "forma": "vertical"})
    assert r.status_code == 200 and "extra" not in r.json()["resultados"][0]
    d = cliente.post("/api/estudio/imagenes/descargar", headers=H, json={"id": "x"}).json()
    assert d["nombre"] == "imagen_libre/montana-x.jpg" and d["credito"] == "Montaña de Ana"
    assert cliente.post("/api/estudio/imagenes/buscar", headers=H, json={"consulta": " "}).status_code == 400
