"""«Traer Colibri» (2026-11-07): copiarlo del disco portátil a un equipo que no lo tiene, nunca a C:."""

import time
from pathlib import Path

from puente import colibri


def _colibri_falso(carpeta: Path) -> Path:
    (carpeta / "v2.1.0").mkdir(parents=True)
    (carpeta / "v2.1.0" / "coli").write_text("lanzador")
    (carpeta / "modelos" / "qwen").mkdir(parents=True)
    (carpeta / "modelos" / "qwen" / "pesos.bin").write_bytes(b"x" * 1024)
    return carpeta


def test_una_carpeta_sin_motor_no_cuenta_como_instalado(tmp_path):
    (tmp_path / "a medias").mkdir()
    assert not colibri._valida(tmp_path / "a medias")
    assert colibri._valida(_colibri_falso(tmp_path / "bueno"))


def test_traer_copia_del_disco_y_queda_instalado(tmp_path, monkeypatch):
    origen = _colibri_falso(tmp_path / "disco" / "Neutron-encuentro" / "herramientas" / "colibri")
    destino = tmp_path / "equipo" / "herramientas" / "colibri"
    monkeypatch.setattr(colibri, "CARPETA", tmp_path / "no-esta")
    monkeypatch.setattr(colibri, "origen_en_disco", lambda: origen)
    monkeypatch.setattr(colibri, "destino_propuesto", lambda o=None: destino)
    monkeypatch.setitem(colibri.COPIA, "copiando", False)
    assert colibri.estado()["instalado"] is False and colibri.estado()["origen"] == str(origen)
    assert "Copiando Colibri" in colibri.traer()
    for _ in range(100):
        if not colibri.COPIA["copiando"]:
            break
        time.sleep(0.1)
    assert colibri.COPIA["listo"] and not colibri.COPIA["error"]
    assert (destino / "modelos" / "qwen" / "pesos.bin").stat().st_size == 1024
    assert colibri.CARPETA == destino


def test_nunca_propone_c(monkeypatch):
    monkeypatch.setattr(colibri, "RAIZ", Path("C:/Users/alguien/Neutron"))
    d = colibri.destino_propuesto()
    assert d is None or not str(d).upper().startswith("C:")
