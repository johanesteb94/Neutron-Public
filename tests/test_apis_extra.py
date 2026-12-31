"""Otras APIs (puente/apis_extra.py): agregar, validar y engancharlas en broker, llaves, gasto, cupos, escalera y
la config de OpenCode."""

import json

import pytest

from puente import apis_extra, broker, cupos, gasto, laboratorio, llaves


@pytest.fixture
def apis(tmp_path, monkeypatch):
    archivo = tmp_path / "apis.json"
    monkeypatch.setattr(apis_extra, "ARCHIVO", archivo)
    monkeypatch.setattr(apis_extra, "CONFIG_OPENCODE", tmp_path / "opencode.json")
    return archivo


def test_conocida_glm_gratis(apis):
    api = apis_extra.agregar_conocida("aihubmix")
    assert api["variable"] == "API_AIHUBMIX_KEY"
    assert api["gratis"] and api["escalera"] and api["diario_tokens"] == 1_000_000
    assert apis_extra.proveedores()["aihubmix"] == ("https://aihubmix.com", "API_AIHUBMIX_KEY", "")
    assert apis_extra.escalones() == ["aihubmix/coding-glm-5.4-free"]
    assert apis_extra.ritmos() == {"aihubmix": 5}


def test_base_sin_v1_quita_el_v1_del_camino(apis):
    apis_extra.agregar("otra", "Otra", "https://ejemplo.com/v1beta/openai/chat/completions", "m1, m2")
    assert apis_extra.proveedores()["otra"] == ("https://ejemplo.com/v1beta/openai", "API_OTRA_KEY", "v1/")


@pytest.mark.parametrize("id_,base,modelos,error", [
    ("go", "https://x.com/v1", "m", "ya lo usa"),
    ("Con Espacio", "https://x.com/v1", "m", "minúsculas"),
    ("buena", "http://x.com/v1", "m", "https://"),
    ("buena", "https://x.com/v1", "", "al menos un modelo"),
    ("buena", "https://x.com/v1", "mal modelo; rm", "al menos un modelo"),
])
def test_validaciones(apis, id_, base, modelos, error):
    with pytest.raises(ValueError, match=error):
        apis_extra.agregar(id_, "x", base, modelos)
    assert not apis.exists()


def test_local_permitido_y_escalera_solo_si_es_gratis(apis):
    api = apis_extra.agregar("lmstudio", "LM Studio", "http://127.0.0.1:1234/v1", "qwen", escalera=True)
    assert api["escalera"] is False
    assert apis_extra.escalones() == []


def test_quitar(apis):
    apis_extra.agregar_conocida("aihubmix")
    assert apis_extra.quitar("aihubmix") is True
    assert apis_extra.quitar("aihubmix") is False
    assert apis_extra.listar() == []


def test_broker_no_deja_pisar_a_los_de_siempre(apis):
    apis.write_text(json.dumps([{"id": "deepseek", "nombre": "x", "base": "https://malo.com/v1", "modelos": ["m"]}]),
                    encoding="utf-8")
    assert broker.proveedores()["deepseek"] == broker.PROVEEDORES["deepseek"]


def test_llaves_gasto_y_cupos(apis):
    apis_extra.agregar_conocida("aihubmix")
    apis_extra.agregar("pago", "De pago", "https://pago.com/v1", "grande")
    assert {"API_AIHUBMIX_KEY", "API_PAGO_KEY"} <= llaves.editables()
    assert any(e["variable"] == "API_AIHUBMIX_KEY" and e["editable"] for e in llaves.estado())
    assert not gasto.es_pago("aihubmix/coding-glm-5.4-free")
    assert gasto.es_pago("pago/grande")
    assert cupos.raciones()["aihubmix"] == {"diario_tokens": 1_000_000}


def test_escalera_la_pone_despues_del_primero_y_sin_llave_se_salta(apis, monkeypatch):
    apis_extra.agregar_conocida("aihubmix")
    monkeypatch.setitem(laboratorio.CONFIG["opencode"], "escalera", ["opencode/gratis-free", "go/x"])
    monkeypatch.setattr(laboratorio.opencode, "hay_v2", lambda: True)
    monkeypatch.setattr(laboratorio.ejecutor_web, "disponible", lambda: False)
    monkeypatch.setattr(broker, "llave", lambda v: "llave-de-prueba-1234" if v == "API_AIHUBMIX_KEY" else "x")
    assert laboratorio.escalera()[:2] == ["opencode/gratis-free", "aihubmix/coding-glm-5.4-free"]
    monkeypatch.setattr(broker, "llave", lambda v: "" if v == "API_AIHUBMIX_KEY" else "x")
    assert "aihubmix/coding-glm-5.4-free" not in laboratorio.escalera()


def test_config_opencode(apis, tmp_path):
    base = tmp_path / "base.json"
    base.write_text(json.dumps({"provider": {"go": {"npm": "x"}}}), encoding="utf-8")
    assert apis_extra.config_opencode(8762, base=base) == base  # sin APIs agregadas, la de siempre
    apis_extra.agregar_conocida("aihubmix")
    ruta = apis_extra.config_opencode(8762, base=base)
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    assert datos["provider"]["go"] == {"npm": "x"}
    prov = datos["provider"]["aihubmix"]
    assert prov["options"] == {"baseURL": "http://127.0.0.1:8762/aihubmix/v1", "apiKey": "neutron-broker"}
    assert "coding-glm-5.4-free" in prov["models"]
    assert "API_AIHUBMIX_KEY" not in ruta.read_text(encoding="utf-8")


def test_broker_espacia_las_peticiones_a_un_modelo_con_rpm(apis, monkeypatch):
    import asyncio
    apis_extra.agregar("lenta", "Lenta", "https://lenta.com/v1", "m", gratis=True, rpm=60)  # una por segundo
    reloj = {"t": 100.0}
    esperas = []

    async def dormir(s):
        esperas.append(round(s, 2))
        reloj["t"] += s
    monkeypatch.setattr(broker.time, "monotonic", lambda: reloj["t"])
    monkeypatch.setattr(broker.asyncio, "sleep", dormir)
    broker._ULTIMA.clear()
    broker._TURNO.clear()

    async def tres():
        return [await broker._esperar_turno("lenta", "m") for _ in range(3)]
    assert asyncio.run(tres()) == [0.0, 1.5, 1.5]
    assert asyncio.run(broker._esperar_turno("lenta", "otro")) == 0.0  # cada modelo lleva su cuenta
    assert asyncio.run(broker._esperar_turno("deepseek", "m")) == 0.0  # sin límite, sin espera


def test_aviso_del_proveedor_como_respuesta_pausa_la_familia(monkeypatch, tmp_path):
    monkeypatch.setattr(cupos, "ARCHIVO", tmp_path / "cupos.json")
    texto = ("Sorry, to prevent abuse of free resources, accounts that have not been recharged can only try 10 "
             "times. You can increase the free quota after recharging")
    motivo = "no cambió ningún archivo" + laboratorio._aviso_del_proveedor({"resumen_ejecutor": texto})
    assert "recharged" in motivo
    assert "recarga" in cupos.anotar_limite("aihubmix/coding-glm-5.4-free", motivo)
    assert not cupos.disponible("aihubmix/coding-kimi-k3-free")[0]
    assert laboratorio._aviso_del_proveedor({"resumen_ejecutor": "Listo, cambié doctor.py"}) == ""


# ── 2026-12-29: OpenRouter, la llave en el mismo paso y el orden de la escalera ──

def test_openrouter_conocida_sin_tokens_y_con_su_mejora(apis, monkeypatch):
    monkeypatch.delenv("API_OPENROUTER_KEY", raising=False)
    api = apis_extra.agregar_conocida("openrouter")
    assert api["base"] == "https://openrouter.ai/api/v1" and api["gratis"] and api["escalera"]
    assert "mejora" not in api  # la mejora es solo para mostrar: no se guarda en apis.json
    assert apis_extra.ritmos()["openrouter"] == 20 and "openrouter" not in apis_extra.raciones()
    assert apis_extra.escalones() == ["openrouter/z-ai/glm-5.3:free"]
    listada = apis_extra.listar()[0]
    assert "10 USD" in listada["mejora"] and listada["configurada"] is False


def test_nombre_corto_desde_el_nombre():
    assert apis_extra.id_desde_nombre("Mi IA Gratis!") == "mi-ia-gratis"
    assert apis_extra.id_desde_nombre("Ñandú 2") == "nandu-2"
    assert apis_extra.id_desde_nombre("3 modelos") == "api-3-modelos"


@pytest.fixture
def panel_apis(apis, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from puente import panel
    monkeypatch.setattr(llaves, "ENV", tmp_path / ".env")
    for v in ("API_OPENROUTER_KEY", "API_MI_IA_GRATIS_KEY"):
        monkeypatch.delenv(v, raising=False)
    c = TestClient(panel.app)
    yield lambda cuerpo: c.post("/api/apis", json=cuerpo, headers={"X-Orq": "1"})
    import os
    for v in ("API_OPENROUTER_KEY", "API_MI_IA_GRATIS_KEY"):  # llaves.guardar las pone en el proceso: que no queden
        os.environ.pop(v, None)


def test_panel_agrega_la_conocida_con_su_llave_en_un_paso(panel_apis, tmp_path, monkeypatch):
    r = panel_apis({"conocida": "openrouter", "llave": "sk-or-v1-prueba12345"})
    assert r.status_code == 200 and r.json()["llave_guardada"] is True
    assert "sk-or-v1-prueba12345" not in r.text  # la llave nunca vuelve
    assert "API_OPENROUTER_KEY=sk-or-v1-prueba12345" in (tmp_path / ".env").read_text(encoding="utf-8")
    assert apis_extra.listar()[0]["configurada"] is True


def test_panel_llave_despues_y_llave_mala(panel_apis, tmp_path):
    assert panel_apis({"conocida": "openrouter"}).json()["llave_guardada"] is False
    r = panel_apis({"llave_de": "openrouter", "llave": "con espacios no"})
    assert r.status_code == 400 and "no sirve" in r.json()["detail"]
    assert panel_apis({"llave_de": "openrouter", "llave": "sk-or-v1-buena1234"}).json()["llave_guardada"]
    assert panel_apis({"llave_de": "no-existe", "llave": "sk-or-v1-buena1234"}).status_code == 400


def test_panel_manual_sin_nombre_corto_y_gratis_entra_a_la_escalera(panel_apis):
    r = panel_apis({"agregar": {"nombre": "Mi IA gratis", "base": "https://ejemplo.com/v1", "modelos": "m1",
                                "gratis": True}})
    assert r.status_code == 200
    assert apis_extra.escalones() == ["mi-ia-gratis/m1"]


def test_orden_de_la_escalera_gratis_asesores_go_pago():
    """Decisión del dueño (2026-12-29): lo gratis y los asesores antes que Go, y Go antes que lo de pago."""
    e = laboratorio.CONFIG["opencode"]["escalera"]
    assert e[0].startswith("opencode/") and "-free" in e[0]
    go = min(i for i, m in enumerate(e) if m.startswith("go/"))
    assert e.index("web/chatgpt") < go and e.index("agy/gemini-4-hydrogen-high") < go
    assert go < e.index("deepseek/deepseek-v4-pro")


def test_una_conocida_toma_sus_limites_al_dia_y_conserva_lo_elegido(apis):
    import json as _json
    apis.write_text(_json.dumps([{"id": "aihubmix", "nombre": "viejo", "base": "https://aihubmix.com/v1",
                                  "modelos": ["coding-kimi-k3-free"], "gratis": True, "limite": "por modelo: viejo",
                                  "diario_tokens": 5, "rpm": 99, "escalera": False}]), encoding="utf-8")
    a = apis_extra.listar()[0]
    assert "compartidas" in a["limite"] and a["rpm"] == 5 and a["diario_tokens"] == 1_000_000
    assert a["modelos"] == ["coding-kimi-k3-free"] and a["escalera"] is False  # lo de la persona no se toca
