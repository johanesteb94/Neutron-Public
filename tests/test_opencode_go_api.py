"""Tests de OpenCode Go: broker, llaves, gasto y Consejo (sin red)."""

import pytest

from puente import broker, consejo, gasto, llaves, registro


class _Respuesta:
    status_code = 200
    headers = {"content-type": "application/json"}

    async def aiter_bytes(self):
        yield b'{"ok": true}'

    async def aclose(self):
        pass


class _ClienteFalso:
    vistos: list[dict] = []

    def __init__(self, *a, **kw):
        pass

    def build_request(self, metodo, url, params=None, headers=None, content=None):
        _ClienteFalso.vistos.append({"metodo": metodo, "url": url, "headers": dict(headers or {})})
        return "pedido"

    async def send(self, pedido, stream=True):
        return _Respuesta()

    async def aclose(self):
        pass


def test_broker_opencode_go_url_llave_y_cabeceras(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(broker.httpx, "AsyncClient", _ClienteFalso)
    monkeypatch.setattr(broker, "llave", lambda variable: "sk-go-del-env")
    monkeypatch.setattr(gasto, "exigir", lambda modelo: None)
    monkeypatch.setattr(broker, "DATOS", tmp_path)
    monkeypatch.setattr(broker, "_OPENCODE_GO_SESION", "")
    _ClienteFalso.vistos.clear()
    c = TestClient(broker.app)

    r1 = c.post("/go/v1/chat/completions", json={"model": "deepseek-v4-pro"},
                headers={"Authorization": "Bearer neutron-broker"})
    r2 = c.post("/go/v1/chat/completions", json={"model": "deepseek-v4-pro"},
                headers={"Authorization": "Bearer neutron-broker"})

    assert r1.status_code == 200 and r2.status_code == 200
    assert _ClienteFalso.vistos[0]["url"] == "https://opencode.ai/inference/go/openai/v1/chat/completions"
    assert _ClienteFalso.vistos[0]["headers"]["authorization"] == "Bearer sk-go-del-env"
    assert _ClienteFalso.vistos[0]["headers"]["user-agent"] == "Neutron"
    sesion1 = _ClienteFalso.vistos[0]["headers"]["x-opencode-session"]
    sesion2 = _ClienteFalso.vistos[1]["headers"]["x-opencode-session"]
    assert sesion1 and sesion1 == sesion2

    r3 = c.post("/go/v1/chat/completions", json={"model": "deepseek-v4-pro"},
                headers={"Authorization": "Bearer sk-cliente"})
    assert r3.status_code == 401


def test_gasto_no_frena_go_aun_con_tope_en_cero(monkeypatch):
    monkeypatch.setattr(gasto, "topes", lambda: {"diario_usd": 0.0, "mensual_usd": 0.0})
    monkeypatch.setattr(gasto, "gastado", lambda con=None: {"hoy": 99.0, "mes": 999.0})
    assert gasto.es_pago("go/deepseek-v4-pro") is False
    gasto.exigir("go/deepseek-v4-pro")


def test_llaves_estado_incluye_opencode_go():
    por_variable = {l["variable"]: l for l in llaves.estado()}
    go = por_variable["OPENCODE_GO_API_KEY"]
    assert go["proveedor"] == "OpenCode Go"
    assert "opencode.ai/go" in go["conseguir"]
    assert go["editable"] is True and go["obligatoria"] is False


@pytest.fixture
def consejo_temporal(tmp_path, monkeypatch):
    monkeypatch.setattr(consejo, "privacidad", lambda proyecto="", ruta="": (proyecto, "permite_nube"))
    monkeypatch.setattr(consejo, "exigir_para_cliente", lambda proyecto, ruta="": proyecto)
    monkeypatch.setattr(consejo, "BANDEJA", tmp_path / "bandeja")
    monkeypatch.setattr(consejo, "RAIZ", tmp_path)
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setitem(consejo.CONFIG["consejo"], "max_palabras", 120)
    return tmp_path


def test_consejo_con_go_sin_llave_avisa_y_sigue(consejo_temporal, monkeypatch):
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    monkeypatch.setattr(consejo.httpx, "post", lambda *a, **k: pytest.fail("no debía llamarse sin llave"))
    monkeypatch.setattr(consejo, "nvidia_chat", lambda *a, **k: "Crítica de NVIDIA.")

    r = consejo.consultar("Pregunta test", "proyecto_test",
                          modelos=["go/", "nvidia/nemotron-3-ultra-550b-a55b"])

    falla, ok = r["respuestas"]
    assert falla["error"] and "OPENCODE_GO_API_KEY" in falla["error"] and "Tus llaves" in falla["error"]
    assert falla["texto"] == ""
    assert not ok["error"] and ok["texto"] == "Crítica de NVIDIA."
