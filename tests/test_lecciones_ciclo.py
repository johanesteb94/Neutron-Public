"""Ciclo de vida de las lecciones (2026-11-17, idea de ECC): la que se repite se queda y las más viejas se van;
lo aprendido en dos proyectos distintos se vuelve general. Sin red ni modelos."""

import json
from datetime import datetime, timedelta

import pytest

from puente import lecciones
from puente.config import CONFIG


@pytest.fixture(autouse=True)
def cuaderno(tmp_path, monkeypatch):
    monkeypatch.setattr(lecciones, "ARCHIVO", tmp_path / "l.json")
    monkeypatch.setitem(CONFIG, "lecciones", {})


def _vieja(dias: int, vistas: int, texto: str = "Una lección vieja que nadie repitió") -> dict:
    cuando = (datetime.now() - timedelta(days=dias)).isoformat(timespec="seconds")
    return {"texto": texto, "origen": "prueba", "tarea": 1, "cita": "", "fecha": cuando,
            "usos": 0, "vistas": vistas, "ultima": cuando}


def _globales() -> list[dict]:
    return lecciones.listar(lecciones.GLOBAL)[lecciones.GLOBAL]


# a) repetir la misma frase no la duplica: sube sus vistas
def test_tres_veces_la_misma_frase_es_una_leccion_con_tres_vistas():
    assert lecciones.agregar("p", "Los .bat van con CRLF", "prueba", 1)
    assert not lecciones.agregar("p", "los .BAT van  con crlf", "prueba", 2)
    assert not lecciones.agregar("p", "Los .bat van con CRLF", "prueba", 3)
    lista = lecciones.listar("p")["p"]
    assert len(lista) == 1
    assert lista[0]["vistas"] == 3
    assert lista[0]["ultima"] >= lista[0]["fecha"]


# b) caducidad: la vista una sola vez se va a los 60 días; la repetida se queda
def test_caducan_las_que_nadie_repitio(monkeypatch):
    datos = {"p": [_vieja(61, 1), _vieja(200, 2, "Otra que sí se repitió")]}
    assert lecciones.caducar(datos) == 1
    assert [x["texto"] for x in datos["p"]] == ["Otra que sí se repitió"]

    monkeypatch.setitem(CONFIG["lecciones"], "caduca_dias", 300)
    datos = {"p": [_vieja(61, 1)]}
    assert lecciones.caducar(datos) == 0 and len(datos["p"]) == 1


def test_agregar_barre_lo_caduco_al_pasar():
    lecciones.ARCHIVO.write_text(json.dumps({"p": [_vieja(90, 1)]}), encoding="utf-8")
    lecciones.agregar("p", "Los .bat van con CRLF", "prueba", 2)
    assert [x["texto"] for x in lecciones.listar("p")["p"]] == ["Los .bat van con CRLF"]


# c) lo aprendido en dos proyectos distintos se vuelve general, salvo que alguno sea solo_local
def test_lo_aprendido_en_dos_proyectos_es_general():
    lecciones.agregar("a", "Los .bat van con CRLF", "prueba", 1, es_privado=lambda p: False)
    assert _globales() == []  # con uno solo todavía no
    lecciones.agregar("b", "los .BAT van  con crlf", "prueba", 2, es_privado=lambda p: False)
    globales = _globales()
    assert len(globales) == 1
    assert globales[0]["origen"] == "global" and globales[0]["proyectos"] == ["a", "b"]


def test_lo_solo_local_no_se_vuelve_general():
    lecciones.agregar("a", "Una ruta privada del cliente", "prueba", 1, es_privado=lambda p: False)
    lecciones.agregar("b", "Una ruta privada del cliente", "prueba", 2, es_privado=lambda p: p == "b")
    assert _globales() == []


# d) las generales entran al encargo, marcadas
def test_una_leccion_general_entra_marcada():
    for proyecto in ("a", "b"):
        lecciones.agregar(proyecto, "El panel se arma con scripts/armar_panel.py", "prueba", 1,
                          es_privado=lambda p: False)
    nota = lecciones.para_encargo("c", "Cambia el panel")
    assert "(general) El panel se arma" in nota


# e) entran pocas: el cupo manda
def test_el_cupo_del_encargo_es_corto(monkeypatch):
    monkeypatch.setitem(CONFIG["lecciones"], "en_encargo", 3)
    for i in range(8):
        lecciones.agregar("p", f"El panel número {i} se arma con plantilla.html", "prueba", i)
    nota = lecciones.para_encargo("p", "Cambia el panel y plantilla.html")
    assert nota.count("\n- ") == 3


# f) sin nada en común no hay nota; lo repetido entra aunque no coincidan las palabras
def test_sin_palabras_en_comun_no_hay_nota():
    lecciones.agregar("p", "Los archivos .bat llevan CRLF", "prueba", 1)
    assert lecciones.para_encargo("p", "Cambia el color del botón") == ""


def test_lo_repetido_entra_aunque_cambien_las_palabras():
    for _ in range(2):
        lecciones.agregar("p", "Los archivos .bat llevan CRLF", "prueba", 1)
    assert "CRLF" in lecciones.para_encargo("p", "Cambia el color del botón")


def test_texto_muestra_las_generales():
    for proyecto in ("a", "b"):
        lecciones.agregar(proyecto, "Los .bat van con CRLF", "prueba", 1, es_privado=lambda p: False)
    assert "generales (1):" in lecciones.texto()
