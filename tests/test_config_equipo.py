"""equipo.yaml va encima de config/orquestador.yaml, sección por sección."""

from puente import config


def test_mezclar_conserva_lo_que_no_cambia():
    base = {"asesores_web": {"activo": False, "ritmo_s": 20}, "panel": {"puerto": 8757}}
    config._mezclar(base, {"asesores_web": {"activo": True}})
    assert base == {"asesores_web": {"activo": True, "ritmo_s": 20}, "panel": {"puerto": 8757}}


def test_equipo_yaml_enciende_sin_tocar_el_resto(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "orquestador.yaml").write_text("asesores_web:\n  activo: false\n  ritmo_s: 20\n",
                                                          encoding="utf-8")
    monkeypatch.setattr(config, "RAIZ", tmp_path)
    assert config.cargar_config()["asesores_web"]["activo"] is False
    (tmp_path / "equipo.yaml").write_text("asesores_web:\n  activo: true\n", encoding="utf-8")
    assert config.cargar_config()["asesores_web"] == {"activo": True, "ritmo_s": 20}
