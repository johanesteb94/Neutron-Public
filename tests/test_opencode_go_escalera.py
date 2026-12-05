"""Tarea B: la escalera usa el plan OpenCode Go (provider "go") antes de pagar por uso.

Sin red: se miran los archivos de configuración y las funciones escalera()/preferido()
de laboratorio, con la llave de Go simulada (monkeypatch de broker.llave).
"""

import json

import yaml

from puente import broker, laboratorio
from puente.config import RAIZ


def test_escalera_salta_go_sin_llave(monkeypatch):
    monkeypatch.setattr(broker, "llave", lambda variable: "")
    assert not any(m.startswith("go/") for m in laboratorio.escalera())


def test_escalera_deja_go_con_llave(monkeypatch):
    monkeypatch.setattr(broker, "llave", lambda variable: "plan-go")
    e = laboratorio.escalera()
    assert "go/deepseek-v4-pro" in e
    assert "go/kimi-k3.1-pro" in e


def test_preferido_cambia_con_llave(monkeypatch):
    monkeypatch.setattr(broker, "llave", lambda variable: "plan-go")
    assert laboratorio.preferido("deepseek/deepseek-v4-pro") == "go/deepseek-v4-pro"


def test_preferido_igual_sin_llave(monkeypatch):
    monkeypatch.setattr(broker, "llave", lambda variable: "")
    assert laboratorio.preferido("deepseek/deepseek-v4-pro") == "deepseek/deepseek-v4-pro"


def test_preferido_igual_sin_equivalente(monkeypatch):
    monkeypatch.setattr(broker, "llave", lambda variable: "plan-go")
    assert laboratorio.preferido("deepseek/deepseek-chat") == "deepseek/deepseek-chat"


def test_opencode_json_trae_go():
    data = json.loads((RAIZ / "opencode" / "opencode.json").read_text(encoding="utf-8"))
    assert "go" in data["provider"]
    go = data["provider"]["go"]
    assert go["options"]["baseURL"] == "http://127.0.0.1:8762/go/v1"
    modelos = set(go["models"])
    for prohibido in ("muse-spark", "iceman", "gpt-", "claude", "grok", "gemini"):
        assert not any(prohibido in m for m in modelos), prohibido


def test_orquestador_yaml_escalera_go_antes_de_deepseek():
    data = yaml.safe_load((RAIZ / "config" / "orquestador.yaml").read_text(encoding="utf-8"))
    e = data["opencode"]["escalera"]
    assert "go/deepseek-v4-pro" in e
    assert "deepseek/deepseek-v4-pro" in e
    assert e.index("go/deepseek-v4-pro") < e.index("deepseek/deepseek-v4-pro")


def test_el_modo_simple_usa_el_plan_go_con_la_llave(monkeypatch):
    """Revisión de Claude (2026-10-29): el planificador arma el camino del broker con el prefijo del modelo
    (/{proveedor}/v1/...). Con la llave de Go, deepseek/deepseek-v4-pro pasa a go/deepseek-v4-pro y debe ir a
    /go/v1/...: el saldo de la API de DeepSeek se acabó y el modo simple fallaba."""
    from puente import broker, planificador
    llamadas = []

    class Respuesta:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "ok"}}]}

    def post(url, **kw):
        llamadas.append((url, kw["json"]["model"]))
        return Respuesta()
    monkeypatch.setattr(planificador.httpx, "post", post)
    monkeypatch.setattr(broker, "llave", lambda v: "x" if v == "OPENCODE_GO_API_KEY" else "")
    assert planificador.llamar_modelo("hola", "deepseek/deepseek-v4-pro") == "ok"
    assert llamadas[-1][0].endswith("/go/v1/chat/completions") and llamadas[-1][1] == "deepseek-v4-pro"
    monkeypatch.setattr(broker, "llave", lambda v: "")
    planificador.llamar_modelo("hola", "deepseek/deepseek-v4-pro")
    assert llamadas[-1][0].endswith("/deepseek/v1/chat/completions")


def test_los_del_plan_aguantan_mas_silencio_que_los_gratis(monkeypatch):
    """V4 Pro por Go se cortaba con los 60 s de los gratis y se perdía el trabajo (tareas 138 y 139)."""
    from puente import laboratorio
    monkeypatch.setattr(laboratorio, "_con_respaldo", lambda t: True)
    assert laboratorio._sin_avance({"modelo": "go/deepseek-v4-pro"}) >= 300
    assert laboratorio._sin_avance({"modelo": "opencode/deepseek-v4.1-flash-free"}) <= 60
    monkeypatch.setattr(laboratorio, "_con_respaldo", lambda t: False)
    assert laboratorio._sin_avance({"modelo": "opencode/deepseek-v4.1-flash-free"}) == 0


def test_la_escalera_termina_con_la_llave_de_go(monkeypatch, tmp_path):
    """preferido() cambiaba el último escalón (la API de DeepSeek) por go/…, que tiene escalones después: la
    escalera daba vueltas sin fin (tarea 150). Un reintento usa justo el modelo pedido, y un Go callado no queda mudo."""
    from puente import broker, gasto, laboratorio, registro
    monkeypatch.setattr(broker, "llave", lambda v: "x")
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(laboratorio, "MUDOS", tmp_path / "mudos.json")
    monkeypatch.setitem(laboratorio.CONFIG["opencode"], "escalera", ["go/deepseek-v4-pro", "deepseek/deepseek-v4-pro"])
    monkeypatch.setitem(laboratorio.CONFIG["opencode"], "modelos", ["go/deepseek-v4-pro"])
    monkeypatch.setattr(laboratorio.opencode, "disponible", lambda: True)
    monkeypatch.setattr(gasto, "exigir", lambda m: None)
    monkeypatch.setattr(laboratorio, "exigir_nube", lambda *a, **k: "p", raising=False)
    # Lo que importa: el modelo que queda elegido en cada caso.
    assert laboratorio.modelo_de_pedido("desarrollo", "deepseek/deepseek-v4-pro") == "go/deepseek-v4-pro"
    assert laboratorio.siguiente("deepseek/deepseek-v4-pro") is None
    llamado = []
    monkeypatch.setattr(laboratorio, "marcar_mudo", llamado.append)
    monkeypatch.setattr(laboratorio.registro, "tarea", lambda con, tid: {"modelo": "go/deepseek-v4-pro"})
    monkeypatch.setattr(laboratorio, "preparar_reintento", lambda *a: 1)
    monkeypatch.setattr(laboratorio, "delegar_correr", lambda *a: {})
    laboratorio._pasar_a_respaldo(1, "el modelo no dio ninguna señal en 300 s", 10)
    assert llamado == []


def test_no_se_reintenta_una_tarea_que_ya_tomaron(monkeypatch):
    """Tablero #80 (2026-11-05): Claude integró la 232 mientras corría su verificación completa; la verificación
    falló después y la escalera abrió 233-238 sobre un código que ya tenía el cambio (plan Go y pago)."""
    from puente import gasto, registro
    estado, eventos, corridas = {"valor": "correcta"}, [], []
    monkeypatch.setattr(registro, "conectar", lambda: None)
    monkeypatch.setattr(registro, "tarea", lambda con, tid: {"modelo": "opencode/a-free", "estado": estado["valor"]})
    monkeypatch.setattr(registro, "evento", lambda con, tid, texto: eventos.append(texto))
    monkeypatch.setattr(laboratorio, "elegir_respaldo", lambda actual, motivo, **k: "go/x")
    monkeypatch.setattr(gasto, "exigir", lambda m: None)
    monkeypatch.setattr(laboratorio, "preparar_reintento", lambda *a: 2)
    monkeypatch.setattr(laboratorio, "delegar_correr", lambda *a: corridas.append(a) or {})
    for ya_tomada in ("correcta", "descartada", "pausada"):
        estado["valor"] = ya_tomada
        assert laboratorio._pasar_a_respaldo(1, "la verificación terminó «fallo»", 10) is None
    assert corridas == [] and all("no se reintenta" in e for e in eventos)
    estado["valor"] = "por_revisar"  # todavía del ejecutor: la escalera sigue como siempre
    assert laboratorio._pasar_a_respaldo(1, "la verificación terminó «fallo»", 10) == {
        "respaldo_de": {"tarea_id": 1, "motivo": "la verificación terminó «fallo»"}}
    assert len(corridas) == 1


def test_si_se_acaba_el_cupo_de_go_baja_a_un_gratis_antes_que_al_de_pago(tmp_path, monkeypatch):
    # Obra directorio (2026-11-04): Kimi por Go agotó las 5 h y pasó directo a DeepSeek de pago.
    from puente import config
    monkeypatch.setattr(laboratorio, "MUDOS", tmp_path / "mudos.json")
    monkeypatch.setitem(config.CONFIG["opencode"], "escalera",
                        ["opencode/a-free", "opencode/b-free", "go/x", "go/y", "deepseek/pago"])
    monkeypatch.setattr(laboratorio, "escalera", lambda: config.CONFIG["opencode"]["escalera"])
    error = 'no terminó: {"type": "provider.go-limit", "message": "OpenCode Go 5 hour usage limit reached."}'
    assert laboratorio.es_limite_del_plan(error)
    assert laboratorio.elegir_respaldo("go/y", error) == "opencode/a-free"
    # Otro motivo (no pasó las pruebas) sigue la escalera de siempre.
    assert laboratorio.elegir_respaldo("go/x", "la verificación terminó «fallo»") == "go/y"
    # Todo el plan Go queda en pausa: las tareas nuevas empiezan en los gratis y no vuelven a Go.
    laboratorio.marcar_mudo("go/y")
    assert laboratorio.siguiente("opencode/b-free") == "deepseek/pago"
    # Si los gratis también están mudos, entonces sí el de pago.
    laboratorio.marcar_mudo("opencode/a-free")
    assert laboratorio.elegir_respaldo("go/y", error) == "deepseek/pago"


def test_antes_del_de_pago_prueba_go_si_el_pedido_no_lo_probo(tmp_path, monkeypatch):
    """2026-12-04, tarea 305: empezó en web/chatgpt (después de Go en la escalera) y «el siguiente» fue la API de
    DeepSeek sin saldo; Go nunca se intentó. Antes de un escalón de pago va un go/* que el pedido no haya probado."""
    from puente import config, gasto
    monkeypatch.setattr(laboratorio, "MUDOS", tmp_path / "mudos.json")
    monkeypatch.setattr(laboratorio, "escalera",
                        lambda: ["opencode/a-free", "go/x", "go/y", "web/chatgpt", "deepseek/pago"])
    monkeypatch.setattr(gasto, "es_pago", lambda m: m.startswith("deepseek/"))
    monkeypatch.setattr(laboratorio.cupos, "disponible", lambda m: (True, ""))
    assert laboratorio.elegir_respaldo("web/chatgpt", "no terminó", probados={"web/chatgpt"}) == "go/x"
    assert laboratorio.elegir_respaldo("web/chatgpt", "no terminó", probados={"web/chatgpt", "go/x"}) == "go/y"
    # Si el pedido ya pasó por todo Go, entonces sí el de pago.
    assert laboratorio.elegir_respaldo("web/chatgpt", "x", probados={"go/x", "go/y", "web/chatgpt"}) == "deepseek/pago"
    # Un escalón gratis sigue siendo el de siempre.
    assert laboratorio.elegir_respaldo("opencode/a-free", "x", probados={"opencode/a-free"}) == "go/x"
    assert config  # la escalera de verdad no se toca
