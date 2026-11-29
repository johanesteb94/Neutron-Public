"""Lecciones que se guardan solas (2026-11-11): de una prueba que falló, una línea comprobada para el encargo siguiente."""

import json

import pytest

from puente import lecciones

SALIDA = ("tests/test_panel.py::test_rutas FAILED\nE   AssertionError: puente/panel/index.html está desactualizado: "
          "corre scripts/armar_panel.py después de editar plantilla.html\n1 failed, 40 passed in 3.2s")


@pytest.fixture(autouse=True)
def archivo(tmp_path, monkeypatch):
    monkeypatch.setattr(lecciones, "ARCHIVO", tmp_path / "lecciones.json")


def _modelo(monkeypatch, respuesta):
    monkeypatch.setattr(lecciones.modelos, "ollama_chat",
                        lambda *a, **k: json.dumps(respuesta) if isinstance(respuesta, dict) else respuesta)


def test_una_leccion_comprobada_se_guarda_una_vez(monkeypatch):
    _modelo(monkeypatch, {"leccion": "Después de editar plantilla.html corre scripts/armar_panel.py.",
                          "cita": "corre scripts/armar_panel.py después de editar plantilla.html"})
    r = lecciones.de_fallo("neutron", 7, "Agrega un botón al panel", "pytest -q", SALIDA)
    assert r["guardada"] and lecciones.listar("neutron")["neutron"][0]["tarea"] == 7
    assert not lecciones.de_fallo("neutron", 8, "otro", "pytest -q", SALIDA)["guardada"]  # ya la tenía
    assert len(lecciones.listar("neutron")["neutron"]) == 1


@pytest.mark.parametrize("respuesta,motivo", [
    ({"leccion": "Corre armar_panel.py.", "cita": "una cita que no está en ninguna parte"}, "sin comprobar"),
    ({"leccion": "Hay 41 pruebas que fallan.", "cita": "1 failed, 40 passed in"}, "sin comprobar"),  # 41 no está
    ({"leccion": "", "cita": ""}, "no enseña"),
    ("esto no es json", "no respondió"),
])
def test_lo_que_no_se_comprueba_no_se_guarda(monkeypatch, respuesta, motivo):
    _modelo(monkeypatch, respuesta)
    r = lecciones.de_fallo("neutron", 1, "pedido", "pytest", SALIDA)
    assert not r["guardada"] and motivo in r["motivo"] and lecciones.listar() == {}


def test_un_archivo_que_no_sale_en_la_prueba_la_invalida(monkeypatch):
    """En vivo, bonsai respondió a «No module named flask_login» con el archivo de un ejemplo del pedido."""
    _modelo(monkeypatch, {"leccion": "Corre scripts/armar_panel.py", "cita": "No module named 'flask_login'"})
    r = lecciones.de_fallo("p", 1, "Mejora el login", "pytest", "ModuleNotFoundError: No module named 'flask_login'")
    assert not r["guardada"] and "sin comprobar" in r["motivo"]
    assert lecciones._anclada("Los archivos .bat deben ir con CRLF", "scripts/x.bat con LF")


def test_al_encargo_van_las_mas_parecidas_y_se_cuentan(monkeypatch):
    monkeypatch.setattr(lecciones, "EN_ENCARGO", 2)
    lecciones.agregar("p", "En el panel, después de editar plantilla.html corre armar_panel.py", "prueba", 1)
    lecciones.agregar("p", "Las rutas de la API exigen la cabecera X-Orq", "prueba", 2)
    lecciones.agregar("p", "Los .bat van con CRLF", "prueba", 3)
    lecciones.agregar("otro", "No debe aparecer", "prueba", 4)
    nota = lecciones.para_encargo("p", "Cambia el color de un botón en plantilla.html del panel")
    assert "plantilla.html" in nota and "No debe aparecer" not in nota and nota.count("\n- ") == 2
    assert lecciones.listar("p")["p"][0]["usos"] == 1
    assert lecciones.para_encargo("vacio", "x") == ""


def test_se_pueden_olvidar_y_hay_tope(monkeypatch):
    monkeypatch.setattr(lecciones, "MAX_POR_PROYECTO", 2)
    for i in range(3):
        lecciones.agregar("p", f"lección número {i}", "prueba", i)
    assert [x["texto"] for x in lecciones.listar("p")["p"]] == ["lección número 1", "lección número 2"]
    assert lecciones.olvidar("p", 1) == "lección número 1"
    with pytest.raises(ValueError):
        lecciones.olvidar("p", 5)
    assert "lección número 2" in lecciones.texto("p")


def test_el_laboratorio_las_lleva_en_el_encargo(monkeypatch):
    from puente import laboratorio
    lecciones.agregar("p", "Las rutas exigen X-Orq", "prueba", 1)
    eventos = []
    monkeypatch.setattr(laboratorio.registro, "evento", lambda con, tid, texto: eventos.append(texto))
    nota = laboratorio._lecciones(None, 5, {"proyecto": "p", "especificacion": "Agrega una ruta"})
    assert "X-Orq" in nota and "1 lección" in eventos[0]
