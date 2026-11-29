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
