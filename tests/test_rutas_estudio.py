"""Rutas del Estudio (puente/rutas/estudio.py).

App propia con el router incluido. Se cambia RAIZ del módulo a una carpeta temporal y se
reemplazan _abrir, _reproductor y tablero.agregar: no se abre ningún reproductor ni se toca el tablero.
"""

import json
import threading
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from puente import tablero
from puente.rutas import estudio


@pytest.fixture
def cliente(monkeypatch, tmp_path):
    """Un Estudio de mentira con un video, un audio en subcarpeta y un .txt que no debe salir."""
    monkeypatch.setattr(estudio, "RAIZ", tmp_path)
    carpeta = tmp_path / "datos" / "estudio"
    (carpeta / "sub").mkdir(parents=True)
    (carpeta / "clip.mp4").write_bytes(b"video-falso")
    (carpeta / "sub" / "cancion.wav").write_bytes(b"RIFF-falso")
    (carpeta / "notas.txt").write_text("no soy un medio", encoding="utf-8")
    (carpeta / "malo.bat").write_text("echo no", encoding="utf-8")
    (carpeta / "clip.mp4.json").write_text(
        json.dumps({"titulo": "Mi clip", "descripcion": "Un clip de prueba"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(estudio, "_reproductor", lambda: "vlc")

    app = FastAPI()
    app.include_router(estudio.router)
    c = TestClient(app)
    c.carpeta = carpeta
    return c


def test_pagina_es_el_html_del_estudio(cliente):
    r = cliente.get("/estudio")
    assert r.status_code == 200
    assert "Estudio" in r.text
    assert r.headers["cache-control"] == "no-store"


def test_listar_exige_x_orq(cliente):
    assert cliente.get("/api/estudio").status_code == 403


def test_listar_medios_con_tipo_y_titulo(cliente):
    r = cliente.get("/api/estudio", headers={"X-Orq": "1"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["reproductor"] == "vlc"
    assert cuerpo["carpeta"] == str(cliente.carpeta)

    medios = {m["nombre"]: m for m in cuerpo["medios"]}
    assert medios["clip.mp4"]["tipo"] == "video"
    assert medios["sub/cancion.wav"]["tipo"] == "audio"
    assert medios["clip.mp4"]["titulo"] == "Mi clip"
    assert medios["clip.mp4"]["descripcion"] == "Un clip de prueba"
    assert "notas.txt" not in medios
    assert "malo.bat" not in medios
    assert all(isinstance(m["bytes"], int) and m["fecha"] for m in medios.values())


def test_servir_medio_devuelve_los_bytes(cliente):
    r = cliente.get("/estudio/medio/clip.mp4")
    assert r.status_code == 200
    assert r.content == b"video-falso"


def test_servir_medio_no_sale_de_la_carpeta(cliente):
    (cliente.carpeta.parent.parent / "secreto.mp4").write_bytes(b"secreto")
    assert cliente.get("/estudio/medio/../secreto.mp4").status_code == 404
    assert cliente.get("/estudio/medio/malo.bat").status_code == 404


def test_abrir_llama_al_reproductor_con_la_ruta_absoluta(cliente, monkeypatch):
    llamadas = []

    def falso(ruta):
        llamadas.append(Path(ruta))
        return {"ok": True, "con": "vlc"}

    monkeypatch.setattr(estudio, "_abrir", falso)

    r = cliente.post("/api/estudio/abrir", json={"nombre": "clip.mp4"}, headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "con": "vlc"}
    assert llamadas == [(cliente.carpeta / "clip.mp4").resolve()]


def test_abrir_fuera_de_la_carpeta_da_404(cliente, monkeypatch):
    llamadas = []
    monkeypatch.setattr(estudio, "_abrir", lambda ruta: llamadas.append(ruta) or {"ok": True})
    r = cliente.post("/api/estudio/abrir", json={"nombre": "../secreto.mp4"}, headers={"X-Orq": "1"})
    assert r.status_code == 404
    assert llamadas == []


def test_carpeta_sin_x_orq_no_abre_nada(cliente, monkeypatch):
    llamadas = []
    monkeypatch.setattr(estudio, "_explorar", lambda argv: llamadas.append(argv) or {"ok": True})
    assert cliente.post("/api/estudio/carpeta", json={"nombre": "clip.mp4"}).status_code == 403
    assert cliente.post(
        "/api/estudio/carpeta",
        json={"nombre": "clip.mp4"},
        headers={"X-Orq": "1", "Origin": "https://ejemplo.com"},
    ).status_code == 403
    assert llamadas == []


def test_carpeta_selecciona_el_medio_en_el_explorador(cliente, monkeypatch):
    llamadas = []

    def falso(argv):
        llamadas.append(argv)
        return {"ok": True}

    monkeypatch.setattr(estudio, "_explorar", falso)

    r = cliente.post("/api/estudio/carpeta", json={"nombre": "sub/cancion.wav"}, headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    assert llamadas == [["explorer.exe", "/select,", str((cliente.carpeta / "sub" / "cancion.wav").resolve())]]


def test_carpeta_sin_nombre_abre_la_carpeta_del_estudio(cliente, monkeypatch):
    llamadas = []
    monkeypatch.setattr(estudio, "_explorar", lambda argv: llamadas.append(argv) or {"ok": True})

    r = cliente.post("/api/estudio/carpeta", json={}, headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == {"ok": True}
    assert llamadas == [["explorer.exe", str(cliente.carpeta.resolve())]]


def test_carpeta_fuera_de_la_carpeta_da_404(cliente, monkeypatch):
    llamadas = []
    monkeypatch.setattr(estudio, "_explorar", lambda argv: llamadas.append(argv) or {"ok": True})

    for nombre in ("../../.env", "no-existe.mp4"):
        r = cliente.post("/api/estudio/carpeta", json={"nombre": nombre}, headers={"X-Orq": "1"})
        assert r.status_code == 404
    assert llamadas == []


def test_carpeta_explorar_informa_el_error(cliente, monkeypatch):
    def roto(argv):
        return {"ok": False, "error": "no hay Explorador"}

    monkeypatch.setattr(estudio, "_explorar", roto)
    r = cliente.post("/api/estudio/carpeta", json={}, headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == {"ok": False, "error": "no hay Explorador"}


def test_pagina_tiene_los_botones_de_carpeta(cliente):
    r = cliente.get("/estudio")
    assert r.status_code == 200
    assert "Mostrar en la carpeta" in r.text
    assert "Abrir la carpeta del Estudio" in r.text
    assert "/api/estudio/carpeta" in r.text


def test_pedir_cambio_lo_deja_en_el_tablero(cliente, monkeypatch):
    llamadas = []

    def falso(titulo, detalle="", etiqueta="", prioridad=2, depende_de="", autor="claude"):
        llamadas.append({"titulo": titulo, "detalle": detalle, "etiqueta": etiqueta,
                         "prioridad": prioridad, "autor": autor})
        return 42

    monkeypatch.setattr(tablero, "agregar", falso)

    r = cliente.post("/api/estudio/cambio",
                     json={"nombre": "clip.mp4", "pedido": "más suave"},
                     headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "tablero": 42}
    assert len(llamadas) == 1
    llamada = llamadas[0]
    assert "clip.mp4" in llamada["titulo"]
    assert llamada["etiqueta"] == "estudio"
    assert llamada["autor"] == "dueno"
    assert llamada["prioridad"] == 2
    assert "más suave" in llamada["detalle"]
    assert str((cliente.carpeta / "clip.mp4").resolve()) in llamada["detalle"]
    assert "Un clip de prueba" in llamada["detalle"]


def test_pedir_cambio_vacio_da_400(cliente, monkeypatch):
    monkeypatch.setattr(tablero, "agregar", lambda *a, **kw: 1)
    r = cliente.post("/api/estudio/cambio",
                     json={"nombre": "clip.mp4", "pedido": "  "},
                     headers={"X-Orq": "1"})
    assert r.status_code == 400
    assert "Cuéntame" in r.json()["detail"]


def test_pagina_tiene_la_tarjeta_de_musica(cliente):
    r = cliente.get("/estudio")
    assert r.status_code == 200
    assert "Música para tus videos" in r.text


def test_musica_exige_x_orq(cliente):
    assert cliente.get("/api/estudio/musica").status_code == 403


def test_musica_trae_estado_instalacion_y_sugerencia(cliente, monkeypatch):
    class Falso:
        def estado(self):
            return {"instalado": False, "carpeta": None}

    monkeypatch.setattr(estudio, "_audio", lambda: Falso())
    r = cliente.get("/api/estudio/musica", headers={"X-Orq": "1"})
    assert r.status_code == 200
    cuerpo = r.json()
    assert cuerpo["estado"] == {"instalado": False, "carpeta": None}
    assert cuerpo["instalacion"]["corriendo"] is False
    assert cuerpo["instalacion"]["inicio"] is None
    assert isinstance(cuerpo["sugerencia"], str)
    assert cuerpo["sugerencia"].endswith("Neutron-paquetes\\musica")


def test_revisar_devuelve_la_info_del_destino(cliente, monkeypatch):
    class Falso:
        def revisar_destino(self, destino):
            return {"destino": destino, "unidad": "D:", "libre_gb": 100.0,
                    "alcanza": True, "aviso": ""}

    monkeypatch.setattr(estudio, "_audio", lambda: Falso())
    r = cliente.post("/api/estudio/musica/revisar", json={"destino": "D:\\musica"},
                     headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json()["alcanza"] is True
    assert r.json()["unidad"] == "D:"


def test_revisar_destino_que_no_sirve_da_400(cliente, monkeypatch):
    class Falso:
        def revisar_destino(self, destino):
            raise ValueError("no sirve")

    monkeypatch.setattr(estudio, "_audio", lambda: Falso())
    r = cliente.post("/api/estudio/musica/revisar", json={"destino": "X:\\x"},
                     headers={"X-Orq": "1"})
    assert r.status_code == 400
    assert "no sirve" in r.json()["detail"]


def test_instalar_sin_confirmo_da_400(cliente, monkeypatch):
    class Falso:
        def instalar(self, *a, **kw):
            raise AssertionError("no debe instalarse")

    monkeypatch.setattr(estudio, "_audio", lambda: Falso())
    r = cliente.post("/api/estudio/musica/instalar", json={"destino": "D:\\musica"},
                     headers={"X-Orq": "1"})
    assert r.status_code == 400
    assert "Confirma la instalación" in r.json()["detail"]


def test_instalar_lanza_el_hilo_y_bloquea_un_segundo(cliente, monkeypatch):
    empezado = threading.Event()
    liberar = threading.Event()
    llamadas = []

    class Falso:
        def instalar(self, destino, avance=None):
            llamadas.append((destino, avance))
            empezado.set()
            liberar.wait(10)
            return {"ok": True, "carpeta": destino, "segundos": 0.1}

    monkeypatch.setattr(estudio, "_audio", lambda: Falso())
    with estudio._BLOQUEO:
        estudio._INSTALACION.update(corriendo=False, paso="", inicio=None, resultado=None)

    r = cliente.post("/api/estudio/musica/instalar",
                     json={"destino": "D:\\musica", "confirmo": True},
                     headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json() == {"ok": True, "empezo": True}

    assert empezado.wait(5), "el hilo no arrancó"
    assert len(llamadas) == 1
    destino, avance = llamadas[0]
    assert destino == "D:\\musica"
    assert callable(avance)
    avance("descargar código")
    with estudio._BLOQUEO:
        assert estudio._INSTALACION["paso"] == "descargar código"

    r2 = cliente.post("/api/estudio/musica/instalar",
                      json={"destino": "D:\\musica", "confirmo": True},
                      headers={"X-Orq": "1"})
    assert r2.status_code == 409
    assert "Ya se está instalando" in r2.json()["detail"]

    liberar.set()
    tope = time.time() + 5
    while time.time() < tope:
        with estudio._BLOQUEO:
            if not estudio._INSTALACION["corriendo"]:
                break
        time.sleep(0.05)
    with estudio._BLOQUEO:
        assert estudio._INSTALACION["corriendo"] is False
        assert estudio._INSTALACION["resultado"]["ok"] is True
