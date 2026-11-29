import shutil
from pathlib import Path

import pytest

from puente import estudio, registro


def _plan_ok(_idea, _carpeta):
    return {
        "ok": True,
        "plan": {
            "objetivo": "Mejorar el proyecto",
            "pasos": [
                {
                    "id": 1,
                    "objetivo": "Ajustar lógica",
                    "archivos": ["juego.js"],
                    "criterios": ["Las pruebas pasan"],
                    "comprobacion": "python -m pytest -q",
                }
            ],
        },
        "errores": [],
    }


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    raiz = tmp_path / "raiz"
    datos = raiz / "datos"
    raiz.mkdir()
    datos.mkdir()
    shutil.copytree(Path(__file__).resolve().parent.parent / "plantillas", raiz / "plantillas")

    monkeypatch.setattr(estudio, "RAIZ", raiz)
    monkeypatch.setattr(estudio, "DATOS", datos)
    monkeypatch.setattr(registro, "DATOS", datos)
    monkeypatch.setattr(estudio.catalogo, "agregar", lambda *a, **k: {})
    return raiz, datos


def _delegar_falso(carpeta, _especificacion, titulo, modelo=""):
    con = registro.conectar()
    tid = registro.nueva_tarea(
        con,
        proyecto=Path(carpeta).name,
        tipo="codigo",
        titulo=titulo,
        ejecutor="x",
        directorio=str(carpeta),
    )
    registro.actualizar_tarea(con, tid, repo=str(carpeta), rama="rama-simple", base="HEAD")
    return tid


def test_crear_copia_plantilla_git_version_y_proyectos(entorno):
    r = estudio.crear("juego-web", "Naves Épicas")
    carpeta = Path(r["carpeta"])
    assert r["proyecto"] == "naves-epicas"
    assert (carpeta / ".git").is_dir()
    assert r["version"] == 1
    lista = estudio.proyectos()
    assert any(p["proyecto"] == "naves-epicas" for p in lista)


def test_planificar_guarda_y_pasa_a_plan(entorno, monkeypatch):
    estudio.crear("juego-web", "Naves")
    monkeypatch.setattr(estudio.planificador, "planificar", _plan_ok)
    r = estudio.planificar("naves", "Quiero sumar asteroides y puntos")
    assert r["ok"] is True and r["plan_id"] > 0
    e = estudio.estado("naves")
    assert e["etapa"] == "plan"


def test_construir_encola_y_pasa_a_construyendo(entorno, monkeypatch):
    estudio.crear("juego-web", "Naves")
    monkeypatch.setattr(estudio.planificador, "planificar", _plan_ok)
    p = estudio.planificar("naves", "Quiero sumar asteroides y puntos")
    monkeypatch.setattr(estudio.laboratorio, "delegar_inicio", _delegar_falso)
    c = estudio.construir(p["plan_id"])
    assert c["tarea_id"] > 0 and c["cola_id"] > 0
    e = estudio.estado("naves")
    assert e["etapa"] == "construyendo"


def test_probar_juego_corre_check_navegador_contra_la_sala(entorno, monkeypatch):
    estudio.crear("juego-web", "Naves")
    # Sin Edge en la prueba: la consola se da por limpia para no depender del navegador del equipo.
    monkeypatch.setattr(estudio.sala, "comprobar_consola",
                        lambda url, tiempo_s=20: {"ok": True, "motivo": "limpia", "errores": []})
    r = estudio.probar("naves")
    try:
        assert r["sala"]["tipo"] == "estatico"
        assert r["sala"].get("url", "").startswith("http://127.0.0.1:")
        nav = next(c for c in r["comprobaciones"] if c["tipo"] == "navegador")
        # Antes quedaba «pendiente»; ahora se corre de verdad contra la sala y, sin errores, pasa.
        assert nav["estado"] == "paso"
    finally:
        estudio.detener("naves")


def test_aceptar_niega_con_critico_roto_y_luego_sube_version_y_volver(entorno, monkeypatch):
    creado = estudio.crear("juego-web", "Naves")
    carpeta = Path(creado["carpeta"])
    monkeypatch.setattr(estudio.planificador, "planificar", _plan_ok)
    p = estudio.planificar("naves", "Quiero sumar asteroides y puntos")
    monkeypatch.setattr(estudio.laboratorio, "delegar_inicio", _delegar_falso)
    estudio.construir(p["plan_id"])

    # Sin Edge en la prueba: la consola se da por limpia (aceptar también mira el navegador).
    monkeypatch.setattr(estudio.sala, "comprobar_consola",
                        lambda url, tiempo_s=20: {"ok": True, "motivo": "limpia", "errores": []})

    (carpeta / "juego.js").write_text("window.Juego = {};\n", encoding="utf-8")
    with pytest.raises(ValueError, match="comprobación crítica"):
        estudio.aceptar("naves")

    shutil.copyfile(Path(__file__).resolve().parent.parent / "plantillas" / "juego-web" / "juego.js", carpeta / "juego.js")
    shutil.rmtree(carpeta / "tests" / "__pycache__", ignore_errors=True)
    shutil.rmtree(carpeta / ".pytest_cache", ignore_errors=True)
    monkeypatch.setattr(estudio.laboratorio, "integrar", lambda _tid: {})
    monkeypatch.setattr(estudio.produccion, "llevar", lambda _proyecto: {})
    a = estudio.aceptar("naves")
    assert a["version"] == 2
    aceptado = (carpeta / "juego.js").read_text(encoding="utf-8")

    (carpeta / "juego.js").write_text("cambio temporal\n", encoding="utf-8")
    v = estudio.volver("naves")
    assert v["version"] == 2
    assert (carpeta / "juego.js").read_text(encoding="utf-8") == aceptado


def test_endpoints_403_sin_cabecera_y_400_con_detail_si_no_existe(entorno, monkeypatch):
    from fastapi.testclient import TestClient
    from puente import panel

    monkeypatch.setenv("NEUTRON_SIN_TRABAJADOR", "1")
    c = TestClient(panel.app)
    assert c.post("/api/simple/crear", json={"tipo": "juego-web", "nombre": "X"}).status_code == 403

    r = c.get("/api/simple/estado", params={"proyecto": "no-existe"})
    assert r.status_code == 400
    assert "detail" in r.json()
    assert any(p in r.json()["detail"].lower() for p in ("no se encontró", "proyecto"))
