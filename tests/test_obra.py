"""Pruebas de puente/obra.py: segmentos, dependencias y archivos con un dueño."""

import json

import pytest

from puente import obra


@pytest.fixture(autouse=True)
def archivo_temporal(monkeypatch, tmp_path):
    """Cada prueba trabaja con su propio obras.json, sin datos reales."""
    monkeypatch.setattr(obra, "ARCHIVO", tmp_path / "obras.json")


def de_ejemplo() -> dict:
    return {
        "nombre": "panel-ayuda",
        "contrato": "La ayuda del panel: texto() y su pantalla.",
        "segmentos": [
            {
                "id": "contrato",
                "titulo": "Interfaces",
                "tipo": "contrato",
                "archivos": ["puente/ayuda.py"],
                "depende_de": [],
                "criterios": ["ayuda.texto() devuelve str"],
                "ejecutor": "",
            },
            {
                "id": "pantalla",
                "titulo": "Pantalla",
                "tipo": "codigo",
                "archivos": ["puente/panel/ayuda.html"],
                "depende_de": ["contrato"],
                "criterios": ["la ayuda se ve en el panel"],
                "ejecutor": "",
            },
        ],
        "estado": {"contrato": "hecho", "pantalla": "pendiente"},
    }


def test_a_la_obra_de_ejemplo_es_valida():
    assert obra.validar(de_ejemplo()) == []


def test_b_dos_segmentos_no_comparten_archivo():
    ejemplo = de_ejemplo()
    ejemplo["segmentos"][0]["archivos"] = ["Puente\\X.py"]
    ejemplo["segmentos"][1]["archivos"] = ["puente/x.py"]
    errores = obra.validar(ejemplo)
    assert len(errores) == 1
    assert "un solo dueño" in errores[0]


def test_c_ciclo_de_dependencias():
    ejemplo = de_ejemplo()
    ejemplo["segmentos"][0]["depende_de"] = ["pantalla"]
    ejemplo["segmentos"][1]["depende_de"] = ["contrato"]
    errores = obra.validar(ejemplo)
    assert any(e.startswith("hay un ciclo:") for e in errores)
    ciclo = next(e for e in errores if e.startswith("hay un ciclo:"))
    assert "→" in ciclo
    assert "contrato" in ciclo and "pantalla" in ciclo
    with pytest.raises(ValueError):
        obra.capas(ejemplo)


def test_d_errores_sueltos_uno_por_cada_uno():
    ejemplo = de_ejemplo()
    ejemplo["segmentos"] = [
        {
            "id": "a",
            "tipo": "codigo",
            "archivos": [],
            "depende_de": ["nada"],
            "criterios": ["algo"],
        },
        {
            "id": "b",
            "tipo": "raro",
            "archivos": [],
            "depende_de": [],
            "criterios": ["algo"],
        },
        {
            "id": "c",
            "tipo": "codigo",
            "archivos": [],
            "depende_de": [],
            "criterios": [],
        },
        {
            "id": "d",
            "tipo": "codigo",
            "archivos": ["../fuera.py"],
            "depende_de": [],
            "criterios": ["algo"],
        },
        {
            "id": "e",
            "tipo": "codigo",
            "archivos": ["C:\\x.py"],
            "depende_de": [],
            "criterios": ["algo"],
        },
    ]
    errores = obra.validar(ejemplo)
    assert len(errores) == 5
    assert any("nada" in e and "no existe" in e for e in errores)
    assert any("tipo desconocido" in e for e in errores)
    assert any("necesita criterios" in e for e in errores)
    assert any("../fuera.py" in e for e in errores)
    assert any("C:\\x.py" in e for e in errores)


def de_cuatro() -> dict:
    """a; b y c detrás de a; d detrás de b y c."""
    return {
        "nombre": "cuatro",
        "contrato": "cuatro segmentos para probar capas y listos",
        "segmentos": [
            {"id": "a", "tipo": "contrato", "archivos": ["a.py"],
             "depende_de": [], "criterios": ["a listo"]},
            {"id": "b", "tipo": "codigo", "archivos": ["b.py"],
             "depende_de": ["a"], "criterios": ["b listo"]},
            {"id": "c", "tipo": "codigo", "archivos": ["c.py"],
             "depende_de": ["a"], "criterios": ["c listo"]},
            {"id": "d", "tipo": "contenido", "archivos": ["d.py"],
             "depende_de": ["b", "c"], "criterios": ["d listo"]},
        ],
    }


def test_e_capas_y_listos():
    cuatro = de_cuatro()
    assert obra.validar(cuatro) == []
    assert obra.capas(cuatro) == [["a"], ["b", "c"], ["d"]]
    assert obra.listos(cuatro, {"a"}) == ["b", "c"]
    assert obra.listos(cuatro, {"a"}, {"b"}) == ["c"]
    assert obra.listos(cuatro, {"a", "b", "c"}) == ["d"]


def test_f_guardar_cargar_y_marcar():
    ejemplo = de_ejemplo()
    ejemplo.pop("estado")
    obra.guardar(ejemplo)

    guardada = obra.cargar("panel-ayuda")
    assert guardada is not None
    assert guardada["estado"] == {"contrato": "pendiente", "pantalla": "pendiente"}
    datos = json.loads(obra.ARCHIVO.read_text(encoding="utf-8"))
    assert "panel-ayuda" in datos

    invalida = de_ejemplo()
    invalida["nombre"] = "Con Mayúsculas"
    with pytest.raises(ValueError):
        obra.guardar(invalida)

    marcada = obra.marcar("panel-ayuda", "pantalla", "hecho")
    assert marcada["estado"]["pantalla"] == "hecho"
    assert obra.cargar("panel-ayuda")["estado"]["pantalla"] == "hecho"

    with pytest.raises(ValueError):
        obra.marcar("panel-ayuda", "pantalla", "raro")

    otra = de_cuatro()
    obra.guardar(otra)
    assert obra.listar() == ["cuatro", "panel-ayuda"]


def test_g_dueno_del_archivo():
    ejemplo = de_ejemplo()
    assert obra.dueno(ejemplo, "PUENTE\\ayuda.py") == "contrato"
    assert obra.dueno(ejemplo, "otro.py") is None
