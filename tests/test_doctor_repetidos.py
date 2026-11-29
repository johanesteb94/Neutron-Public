"""Doctor: paquetes instalados en dos versiones rompen las copias de trabajo (2026-11-20)."""

from puente import doctor


def _crear(tmp_path, *nombres):
    for nombre in nombres:
        (tmp_path / nombre).mkdir()
    return tmp_path


def test_dos_versiones_de_pydantic_salen_repetidas(tmp_path):
    _crear(tmp_path, "pydantic-2.11.1.dist-info", "pydantic-2.12.0.dist-info", "click-8.1.0.dist-info")
    assert doctor.paquetes_repetidos([tmp_path]) == {"pydantic": ["2.11.1", "2.12.0"]}


def test_mayusculas_y_guion_bajo_cuentan_como_el_mismo_paquete(tmp_path):
    _crear(tmp_path, "Typing_Inspection-0.4.0.dist-info", "typing_inspection-0.4.1.dist-info")
    assert doctor.paquetes_repetidos([tmp_path]) == {"typing-inspection": ["0.4.0", "0.4.1"]}


def test_sin_repetidos_es_vacio_y_ok(tmp_path, monkeypatch):
    _crear(tmp_path, "click-8.1.0.dist-info")
    assert doctor.paquetes_repetidos([tmp_path]) == {}
    monkeypatch.setattr(doctor, "paquetes_repetidos", lambda: {})
    (fila,) = doctor.repetidos()
    assert fila["estado"] == "ok" and fila["detalle"] == "ninguno"


def test_con_repetidos_es_aviso_y_nombra_el_paquete(monkeypatch):
    monkeypatch.setattr(doctor, "paquetes_repetidos", lambda: {"pydantic": ["2.11.1", "2.12.0"]})
    (fila,) = doctor.repetidos()
    assert fila["estado"] == "aviso"
    assert "pydantic" in fila["detalle"] and "2.11.1" in fila["detalle"] and "2.12.0" in fila["detalle"]
