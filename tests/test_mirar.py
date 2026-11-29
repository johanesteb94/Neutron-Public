"""Mirar a la IA local investigar (tablero #148): la sesión en jsonl, los eventos que deja investigar.py (lo que el
modelo leyó, sus citas con veredicto) y las rutas del panel. Sin red ni modelo: lector y modelo guionados."""

import json
import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from puente import investigar, mirar
from puente.rutas import mirar as rutas_mirar

PAGINA = ("pandas lee archivos CSV con la función read_csv. Para separar por punto y coma se usa sep=';'. "
          "También acepta encoding='utf-8'.")


def _leer(url, n):
    return {"url_final": url, "titulo": "Leer CSV con pandas", "texto": PAGINA}


def _buscar(consulta, n=5):
    return [{"url": "https://es.stackoverflow.com/q/1", "titulo": "CSV"}]


def _chat(prompt):
    return json.dumps({"hay_informacion": "si", "respuesta": "Con read_csv y sep.",
                       "citas": ["Para separar por punto y coma se usa sep=';'", "pandas es de Microsoft"]})


def test_sesion_y_eventos_de_una_investigacion(tmp_path, monkeypatch):
    monkeypatch.setattr(investigar, "CARPETA", tmp_path / "inv")
    s = mirar.Sesion("¿Cómo leo un CSV con pandas?", carpeta=tmp_path)
    r = investigar.investigar("¿Cómo leo un CSV con pandas?", leer=_leer, buscar_fn=_buscar, chat=_chat, observar=s)
    assert r["fuentes"][0]["responde"]
    d = mirar.leer(s.id, carpeta=tmp_path)
    tipos = [e["tipo"] for e in d["eventos"]]
    assert tipos[:5] == ["inicio", "buscar", "candidatas", "abrir", "leida"] and tipos[-1] == "fin" and d["terminado"]
    leida = next(e for e in d["eventos"] if e["tipo"] == "leida")
    assert leida["texto"] == PAGINA   # lo que se muestra es exactamente lo que recibió el modelo
    citas = [(e["cita"], e["comprobada"]) for e in d["eventos"] if e["tipo"] == "cita"]
    assert citas == [("Para separar por punto y coma se usa sep=';'", True), ("pandas es de Microsoft", False)]
    assert all("t" in e for e in d["eventos"])
    # leer desde un punto devuelve solo lo nuevo
    assert mirar.leer(s.id, desde=d["siguiente"] - 1, carpeta=tmp_path)["eventos"][0]["tipo"] == "fin"
    assert mirar.recientes(carpeta=tmp_path)[0] == {"id": s.id, "pregunta": "¿Cómo leo un CSV con pandas?",
                                                    "terminado": True}


def test_error_deja_fin(tmp_path, monkeypatch):
    monkeypatch.setattr(investigar, "CARPETA", tmp_path / "inv")
    s = mirar.Sesion("x pregunta", carpeta=tmp_path)
    with pytest.raises(ValueError):
        investigar.investigar("", observar=s)
    assert mirar.leer(s.id, carpeta=tmp_path)["eventos"][-1]["tipo"] == "fin"


def test_ids_y_capturas_validados(tmp_path):
    for malo in ("../x", "20261126-101010-a/../../b", "", "abc"):
        assert not mirar.valido(malo)
    with pytest.raises(ValueError):
        mirar.leer("../../etc", carpeta=tmp_path)
    with pytest.raises(ValueError):
        mirar.captura("20261126-101010-a", 99, carpeta=tmp_path)


def test_poda_a_las_ultimas(tmp_path, monkeypatch):
    monkeypatch.setattr(mirar, "GUARDAR", 3)
    for i in range(5):
        (tmp_path / f"20260101-00000{i}-viejo.jsonl").write_text('{"tipo": "inicio"}\n', encoding="utf-8")
    mirar.Sesion("nueva", carpeta=tmp_path)
    assert len(list(tmp_path.glob("*.jsonl"))) == 3


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(mirar, "CARPETA", tmp_path)
    monkeypatch.setattr(investigar, "CARPETA", tmp_path / "inv")
    app = FastAPI()
    app.include_router(rutas_mirar.router)
    return TestClient(app)


def test_rutas(cliente, monkeypatch):
    assert cliente.get("/api/mirar").status_code == 403
    assert cliente.get("/mirar").status_code == 200

    def falso(pregunta, observar=None, **kw):
        return investigar.investigar(pregunta, leer=_leer, buscar_fn=_buscar, chat=_chat, observar=observar)

    monkeypatch.setattr(rutas_mirar, "_investigar", lambda: type("M", (), {"investigar": staticmethod(falso),
                                                                         "sitios": staticmethod(lambda: ["x"])}))
    r = cliente.post("/api/mirar/investigar", headers={"X-Orq": "1"}, json={"pregunta": "¿cómo leo un CSV?"})
    assert r.status_code == 200
    ident = r.json()["id"]
    for _ in range(50):
        d = cliente.get(f"/api/mirar/{ident}", headers={"X-Orq": "1"}).json()
        if d["terminado"]:
            break
        time.sleep(0.1)
    assert d["terminado"] and any(e["tipo"] == "cita" for e in d["eventos"])
    assert cliente.post("/api/mirar/investigar", headers={"X-Orq": "1"}, json={"pregunta": "x"}).status_code == 400
    assert cliente.get("/api/mirar/..%2F..%2Fx", headers={"X-Orq": "1"}).status_code in (400, 404)
    assert cliente.get("/mirar/captura/20261126-101010-a/1").status_code == 404


def test_palabras_clave_y_nucleo():
    q = "¿Cómo leo un archivo CSV separado por punto y coma con pandas?"
    assert investigar.palabras_clave(q) == "archivo CSV separado punto coma pandas"
    assert investigar.nucleo(q) == "CSV pandas"
    assert investigar.nucleo("¿Qué hace git rebase --onto?") == "git rebase --onto"
    assert investigar.nucleo("¿Cómo convierto un string a fecha en Python?") == "string fecha Python"


def test_stackexchange_reintenta_con_menos_palabras():
    import httpx
    consultas = []

    def manejador(req):
        if req.url.path.endswith("/search/advanced"):
            consultas.append(req.url.params["q"])
            items = [{"question_id": 7, "title": "Hacer un csv con pandas", "body": "<p>¿cómo?</p>",
                      "link": "https://es.stackoverflow.com/q/7"}] if req.url.params["q"] == "CSV pandas" else []
            return httpx.Response(200, json={"items": items})
        return httpx.Response(200, json={"items": [{"question_id": 7, "body": "<p>usa sep</p>", "score": 3}]})

    cliente = httpx.Client(transport=httpx.MockTransport(manejador))
    r = investigar.buscar_stackexchange("¿Cómo leo un archivo CSV separado por punto y coma con pandas?",
                                        "es.stackoverflow", 3, cliente)
    assert consultas == ["¿Cómo leo un archivo CSV separado por punto y coma con pandas?",
                         "archivo CSV separado punto coma pandas", "CSV pandas"]
    assert r[0]["titulo"] == "Hacer un csv con pandas" and "usa sep" in r[0]["texto"]
