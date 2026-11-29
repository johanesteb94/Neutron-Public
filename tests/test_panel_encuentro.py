"""Pruebas de las rutas del encuentro entre equipos (puente/rutas/encuentro.py).

Sin git ni disco real: se guionan encuentro.buscar y encuentro.sincronizar con monkeypatch,
así que nada sale del equipo ni toca archivos.
"""

from pathlib import Path

from fastapi.testclient import TestClient

from puente import encuentro, panel


def _cliente() -> TestClient:
    return TestClient(panel.app)


def test_estado_conectado(monkeypatch, tmp_path):
    carpeta = tmp_path / "Neutron-encuentro"
    monkeypatch.setattr(encuentro, "buscar", lambda: carpeta)

    r = _cliente().get("/api/encuentro/estado", headers={"X-Orq": "1"})

    assert r.status_code == 200
    assert r.json() == {"conectado": True, "carpeta": str(carpeta)}


def test_estado_sin_disco(monkeypatch):
    monkeypatch.setattr(encuentro, "buscar", lambda: None)

    r = _cliente().get("/api/encuentro/estado", headers={"X-Orq": "1"})

    assert r.status_code == 200
    assert r.json() == {"conectado": False, "carpeta": None}


def test_sincronizar_devuelve_las_lineas(monkeypatch):
    llamadas = []

    def falso_sincronizar(enc=None):
        llamadas.append(enc)
        return {"lineas": ["orquestador: traje 2 cambio(s)", "Tablero: 1 pendiente nuevo"],
                "neutron_cambio": True, "encuentro": "E:\\Neutron-encuentro"}

    monkeypatch.setattr(encuentro, "sincronizar", falso_sincronizar)

    r = _cliente().post("/api/encuentro/sincronizar", headers={"X-Orq": "1"})

    assert r.status_code == 200
    assert r.json() == {"lineas": ["orquestador: traje 2 cambio(s)", "Tablero: 1 pendiente nuevo"],
                        "neutron_cambio": True}
    assert llamadas == [None]  # sin argumento: la ruta deja que encuentro.buscar decida


def test_sin_x_orq_se_rechaza(monkeypatch):
    def no_llamar(*a, **k):
        raise AssertionError("no debe llegar a sincronizar ni a buscar")

    monkeypatch.setattr(encuentro, "sincronizar", no_llamar)
    monkeypatch.setattr(encuentro, "buscar", no_llamar)

    assert _cliente().get("/api/encuentro/estado").status_code == 403
    assert _cliente().post("/api/encuentro/sincronizar").status_code == 403


def test_el_panel_tiene_el_boton(monkeypatch):
    plantilla = (Path(panel.__file__).parent / "panel" / "plantilla.html").read_text(encoding="utf-8")

    assert "Sincronizar con el otro equipo" in plantilla
    assert "/api/encuentro/sincronizar" in plantilla
    assert "Llegaron herramientas nuevas: cierra Neutron y ábrelo de nuevo" in plantilla
