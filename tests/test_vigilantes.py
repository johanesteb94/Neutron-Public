"""Vigilantes (2026-11-11): agentes pequeños con IA local que miran una cosa y avisan sin gastar cupo."""

import json

import pytest
from fastapi.testclient import TestClient

from puente import panel, registro, tablero, vigilantes, web

PAGINA = ("Releases v2.2.7 v2.2.7 Compare github-actions released this. v2.2.7 fedc6f2 Highlights GitHub Copilot Auto: "
          "Pick Auto in the model picker. Issues 2.7k Pull requests 1.5k")


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(tablero, "DATOS", tmp_path, raising=False)
    monkeypatch.setattr(vigilantes, "ARCHIVO", tmp_path / "vigilantes.json")
    monkeypatch.setitem(vigilantes.CONFIG, "vigilantes", [
        {"nombre": "Versiones", "tipo": "web", "url": "https://ejemplo.com/releases", "pregunta": "¿versión nueva?"},
        {"nombre": "Pruebas", "tipo": "pruebas", "proyecto": "p", "comando": "python -c x", "cada_min": 60},
        {"nombre": "Roto", "tipo": "otro"}])
    avisos = []
    monkeypatch.setattr(vigilantes, "_notificar", lambda t, x: avisos.append((t, x)))
    monkeypatch.setattr(web, "es_publica", lambda url, resolver=None: None)
    monkeypatch.setattr(web, "leer", lambda url, n=20000: {"url_final": url, "titulo": "Releases", "texto": PAGINA})
    return avisos


def _modelo(monkeypatch, respuesta: dict, llamadas: list | None = None):
    def falso(prompt, modelo="", sistema="", formato_json=False, tiempo_max=0, pensar=None):
        if llamadas is not None:
            llamadas.append(prompt)
        return json.dumps(respuesta)
    monkeypatch.setattr(vigilantes.modelos, "ollama_chat", falso)


def test_solo_valen_los_tipos_conocidos(entorno):
    assert [v["nombre"] for v in vigilantes.definidos()] == ["Versiones", "Pruebas"]
    with pytest.raises(ValueError, match="No hay un vigilante"):
        vigilantes.correr("nadie")


def test_un_hallazgo_comprobado_va_al_tablero_una_vez_y_avisa(entorno, monkeypatch):
    llamadas = []
    _modelo(monkeypatch, {"hay_algo": True, "resumen": "Salió la v2.2.7 con Copilot Auto.",
                          "cita": "v2.2.7 Highlights GitHub Copilot Auto", "para": "claude"}, llamadas)
    r = vigilantes.correr("Versiones")
    assert r["comprobado"] and r["para"] == "claude" and r["tablero"]
    item = next(i for i in tablero.listar() if str(i["id"]) == r["tablero"])
    assert item["titulo"].startswith("[para Claude] 👁 Versiones") and "Cita comprobada" in item["detalle"]
    assert item["detalle"].startswith("¡Hola, Claude! Soy «Versiones», uno de los vigilantes de Neutron.")
    assert "¡Gracias" in item["detalle"]
    assert entorno and "Versiones" in entorno[0][0] and entorno[0][1].startswith("¡Hola!")
    assert "<<<\n" + PAGINA in llamadas[0]   # la página va marcada como datos
    # La misma página otra vez: ni se pregunta al modelo ni se repite el aviso.
    r2 = vigilantes.correr("Versiones")
    assert "no cambió" in r2["resumen"] and len(llamadas) == 1 and len(entorno) == 1


@pytest.mark.parametrize("resumen,cita", [
    ("Salió la versión 2.7.", "v2.2.7 Highlights GitHub Copilot Auto"),        # el número no está así
    ("Salió la v2.2.7.", "una frase que no aparece en ninguna parte"),          # la cita no sale de los datos
])
def test_lo_que_no_se_comprueba_no_avisa_a_nadie(entorno, monkeypatch, resumen, cita):
    _modelo(monkeypatch, {"hay_algo": True, "resumen": resumen, "cita": cita, "para": "claude"})
    r = vigilantes.correr("Versiones")
    assert r["para"] == "nadie" and not r["tablero"] and "sin comprobar" in r["resumen"] and entorno == []


def test_sin_modelo_local_lo_dice_y_no_inventa(entorno, monkeypatch):
    def caido(*a, **k):
        raise ConnectionError("ollama apagado")
    monkeypatch.setattr(vigilantes.modelos, "ollama_chat", caido)
    r = vigilantes.correr("Versiones")
    assert r["hay_algo"] is None and "no respondió" in r["resumen"] and not r["tablero"]


def test_pruebas_que_fallan_van_a_opencode_y_las_que_pasan_no(entorno, monkeypatch, tmp_path):
    monkeypatch.setattr(vigilantes.privacidad, "proyectos", lambda: {"p": {"ruta_abs": str(tmp_path), "privacidad": "permite_nube"}})
    monkeypatch.setattr(vigilantes.privacidad, "exigir_para_cliente", lambda p: p)
    monkeypatch.setattr(vigilantes.shutil, "which", lambda p: "python.exe")
    salida = {"codigo": 1}
    monkeypatch.setattr(vigilantes.procesos, "correr", lambda *a, **k: type("R", (), {
        "returncode": salida["codigo"], "stdout": "tests/test_a.py::test_x FAILED assert 1 == 2", "stderr": ""})())
    _modelo(monkeypatch, {"hay_algo": True, "resumen": "Falla test_x en tests/test_a.py",
                          "cita": "tests/test_a.py::test_x FAILED assert", "para": "nadie"})
    r = vigilantes.correr("Pruebas")
    assert r["hay_algo"] and r["para"] == "opencode" and r["tablero"]
    salida["codigo"] = 0
    r = vigilantes.correr("Pruebas")
    assert r["hay_algo"] is False and "todo pasa" in r["resumen"]


def test_sin_su_programa_no_es_un_fallo_del_codigo(entorno, monkeypatch, tmp_path):
    """La app instalada no trae .venv: «no encuentro python» no debe llegar al tablero como un error."""
    monkeypatch.setattr(vigilantes.privacidad, "proyectos", lambda: {"p": {"ruta_abs": str(tmp_path)}})
    monkeypatch.setattr(vigilantes.shutil, "which", lambda p: None)
    r = vigilantes.correr("Pruebas")
    assert r["hay_algo"] is None and "no pude revisar" in r["resumen"] and not r["tablero"]


def test_el_estado_dice_cuando_les_toca(entorno):
    e = {v["nombre"]: v for v in vigilantes.estado()}
    assert e["Pruebas"]["toca_en_min"] == 0 and e["Versiones"]["toca_en_min"] is None
    assert "a pedido" in vigilantes.texto() and "cada 60 min" in vigilantes.texto()


def test_las_rutas_del_panel(entorno, monkeypatch):
    _modelo(monkeypatch, {"hay_algo": False, "resumen": "nada nuevo", "cita": "", "para": "nadie"})
    c = TestClient(panel.app)
    assert [v["nombre"] for v in c.get("/api/vigilantes", headers={"X-Orq": "1"}).json()] == ["Versiones", "Pruebas"]
    r = c.post("/api/vigilantes/correr", headers={"X-Orq": "1"}, json={"nombre": "Versiones"})
    assert r.status_code == 200 and r.json()["resumen"] == "nada nuevo"
    assert c.post("/api/vigilantes/correr", headers={"X-Orq": "1"}, json={"nombre": "x"}).status_code == 404


def test_un_segundo_hallazgo_va_a_la_misma_tarjeta(entorno, monkeypatch):
    """Una tarjeta por vigilante mientras siga abierta: lo nuevo es una nota, no otra tarjeta (antes, 19 iguales)."""
    _modelo(monkeypatch, {"hay_algo": True, "resumen": "Salió la v2.2.7 con Copilot Auto.",
                          "cita": "v2.2.7 Highlights GitHub Copilot Auto", "para": "claude"})
    primera = vigilantes.correr("Versiones")["tablero"]
    otra = PAGINA.replace("v2.2.7", "v2.2.8")
    monkeypatch.setattr(web, "leer", lambda url, n=20000: {"url_final": url, "titulo": "Releases", "texto": otra})
    _modelo(monkeypatch, {"hay_algo": True, "resumen": "Salió la v2.2.8 con Copilot Auto.",
                          "cita": "v2.2.8 Highlights GitHub Copilot Auto", "para": "claude"})
    assert vigilantes.correr("Versiones")["tablero"] == primera
    abiertas = [i for i in tablero.listar() if i["etiqueta"] == "vigilante"]
    assert len(abiertas) == 1 and "v2.2.8" in abiertas[0]["notas"][-1]["texto"]
    # Cerrada la tarjeta, el siguiente hallazgo abre una nueva.
    tablero.cerrar(int(primera), "dueno", "visto")
    monkeypatch.setattr(web, "leer", lambda url, n=20000: {"url_final": url, "titulo": "Releases",
                                                           "texto": PAGINA.replace("v2.2.7", "v2.2.9")})
    _modelo(monkeypatch, {"hay_algo": True, "resumen": "Salió la v2.2.9 con Copilot Auto.",
                          "cita": "v2.2.9 Highlights GitHub Copilot Auto", "para": "claude"})
    assert vigilantes.correr("Versiones")["tablero"] != primera
