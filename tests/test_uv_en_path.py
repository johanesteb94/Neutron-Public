"""El uv que trae Neutron entra al PATH (#180): en un equipo nuevo, sin setup.ps1, el Estudio y las tareas lo hallan."""

import os

from puente import config


def _uv_falso(carpeta):
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / ("uv.exe" if os.name == "nt" else "uv")).write_bytes(b"")
    return carpeta


def test_el_uv_propio_va_al_frente_del_path(tmp_path, monkeypatch):
    propio = _uv_falso(tmp_path / "herramientas" / "uv")
    monkeypatch.setattr(config, "UV_PROPIO", propio)
    monkeypatch.setattr(config.Path, "home", lambda: tmp_path / "casa_sin_uv")
    entorno = {"PATH": os.pathsep.join([r"C:\Windows", r"C:\otra"])}

    agregadas = config.herramientas_en_path(entorno)

    assert agregadas == [str(propio)]
    assert entorno["PATH"].split(os.pathsep)[0] == str(propio)


def test_no_se_repite_ni_agrega_carpetas_sin_uv(tmp_path, monkeypatch):
    propio = _uv_falso(tmp_path / "herramientas" / "uv")
    monkeypatch.setattr(config, "UV_PROPIO", propio)
    monkeypatch.setattr(config.Path, "home", lambda: tmp_path / "casa_sin_uv")
    entorno = {"PATH": str(propio)}

    assert config.herramientas_en_path(entorno) == []
    assert entorno["PATH"] == str(propio)

    monkeypatch.setattr(config, "UV_PROPIO", tmp_path / "vacia")
    entorno = {"PATH": "x"}
    assert config.herramientas_en_path(entorno) == []
    assert entorno["PATH"] == "x"
