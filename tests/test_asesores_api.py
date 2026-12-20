"""Tests de los asesores por API (Gemini y Mistral): broker, llaves, gasto y Consejo.

No se llama a ninguna API real: se simula httpx (idea del #17 del tablero).
"""

import pytest

from puente import broker, consejo, gasto, llaves, registro


class _Respuesta:
    """Lo mínimo de una respuesta de httpx para el broker (streaming)."""

    status_code = 200
    headers = {"content-type": "application/json"}

    async def aiter_bytes(self):
        yield b'{"ok": true}'

    async def aclose(self):
        pass


class _RespuestaChat:
    """Lo mínimo para gemini_chat/mistral_chat: raise_for_status() y json()."""

    def __init__(self, texto: str = "respuesta"):
        self._texto = texto
        self.status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": self._texto}}]}


class _ClienteFalso:
    """Sustituye a httpx.AsyncClient: apunta a dónde iría la petición y no sale a internet."""

    visto: dict = {}

    def __init__(self, *a, **kw):
        pass

    def build_request(self, metodo, url, params=None, headers=None, content=None):
        _ClienteFalso.visto.update(url=url, headers=dict(headers or {}))
        return "pedido"

    async def send(self, pedido, stream=True):
        return _Respuesta()

    async def aclose(self):
        pass


# ---- El broker arma la URL y pone la llave -----------------------------------------

@pytest.mark.parametrize("ruta, esperada", [
    # Gemini: OpenCode pide /v1/... y el broker lo quita porque su base ya acaba en /v1beta/openai
    ("/gemini/v1/chat/completions", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"),
    ("/gemini/chat/completions", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"),
    ("/mistral/v1/chat/completions", "https://api.mistral.ai/v1/chat/completions"),
    # Los de siempre no cambian
    ("/deepseek/v1/chat/completions", "https://api.deepseek.com/v1/chat/completions"),
    ("/nvidia/v1/chat/completions", "https://integrate.api.nvidia.com/v1/chat/completions"),
])
def test_el_broker_arma_la_url_de_cada_asesor(ruta, esperada, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(broker.httpx, "AsyncClient", _ClienteFalso)
    monkeypatch.setattr(broker, "llave", lambda variable: "sk-del-env")
    monkeypatch.setattr(gasto, "exigir", lambda modelo: None)  # sin tope ni base de datos
    _ClienteFalso.visto.clear()

    r = TestClient(broker.app).post(ruta, json={"model": "un-modelo"},
                                    headers={"Authorization": "Bearer neutron-broker"})

    assert r.status_code == 200
    assert _ClienteFalso.visto["url"] == esperada


def test_la_llave_la_pone_el_broker_y_no_el_cliente(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(broker.httpx, "AsyncClient", _ClienteFalso)
    monkeypatch.setattr(broker, "llave", lambda variable: "sk-real-del-env")
    monkeypatch.setattr(gasto, "exigir", lambda modelo: None)
    _ClienteFalso.visto.clear()
    c = TestClient(broker.app)

    r = c.post("/gemini/v1/chat/completions", json={"model": "gemini-3.8-flash"},
               headers={"Authorization": "Bearer neutron-broker"})
    assert r.status_code == 200
    assert _ClienteFalso.visto["headers"]["authorization"] == "Bearer sk-real-del-env"
    assert "sk-real-del-env" not in r.text

    # Una llave que mande el cliente (OpenCode) no se acepta: solo la falsa del broker.
    r = c.post("/gemini/v1/chat/completions", json={"model": "gemini-3.8-flash"},
               headers={"Authorization": "Bearer sk-del-cliente"})
    assert r.status_code == 401
    assert "neutron-broker" not in r.text and "sk-del-cliente" not in r.text


def test_sin_llave_el_broker_avisa_donde_ponerla(monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setattr(broker, "llave", lambda variable: "")
    r = TestClient(broker.app).post("/mistral/v1/chat/completions", json={"model": "mistral-small-latest"},
                                    headers={"Authorization": "Bearer neutron-broker"})
    assert r.status_code == 401
    assert "Tus llaves" in r.json()["error"]["message"]


# ---- Gasto y llaves ----------------------------------------------------------------

def test_gemini_y_mistral_cuentan_como_gratis(monkeypatch):
    monkeypatch.setattr(gasto, "topes", lambda: {"diario_usd": 0.0, "mensual_usd": 0.0})
    monkeypatch.setattr(gasto, "gastado", lambda con=None: {"hoy": 99.0, "mes": 999.0})
    assert gasto.es_pago("gemini/gemini-3.8-flash") is False
    assert gasto.es_pago("mistral/mistral-small-latest") is False
    gasto.exigir("gemini/gemini-3.8-flash")  # con el tope agotado, no frena: es gratis
    gasto.exigir("mistral/mistral-small-latest")
    assert gasto.es_pago("deepseek/deepseek-v4-pro") is True


def test_las_dos_llaves_salen_en_el_panel_con_su_aviso():
    por_variable = {l["variable"]: l for l in llaves.estado()}
    gemini, mistral = por_variable["GEMINI_API_KEY"], por_variable["MISTRAL_API_KEY"]
    assert gemini["proveedor"] == "Gemini" and gemini["editable"] is True
    assert "aistudio.google.com" in gemini["conseguir"]
    assert "puede usar tus datos" in gemini["para"]
    assert mistral["proveedor"] == "Mistral" and mistral["editable"] is True
    assert "console.mistral.ai" in mistral["conseguir"]
    assert "puede usar tus datos" in mistral["para"]


# ---- El Consejo --------------------------------------------------------------------

@pytest.fixture
def consejo_temporal(tmp_path, monkeypatch):
    """Bandeja, raíz y base de datos del Consejo en un temporal, con privacidad de nube."""
    monkeypatch.setattr(consejo, "privacidad", lambda proyecto="", ruta="": (proyecto, "permite_nube"))
    monkeypatch.setattr(consejo, "exigir_para_cliente", lambda proyecto, ruta="": proyecto)
    monkeypatch.setattr(consejo, "BANDEJA", tmp_path / "bandeja")
    monkeypatch.setattr(consejo, "RAIZ", tmp_path)
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setitem(consejo.CONFIG["consejo"], "max_palabras", 120)
    return tmp_path


def test_consejo_pregunta_a_gemini_y_a_nvidia(consejo_temporal, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "clave-gemini-de-prueba")
    visto = {}

    def post_falso(url, **kw):
        visto.update(url=url, headers=kw["headers"], json=kw["json"])
        return _RespuestaChat("Repite la cabecera en cada página y no partas una fila.")
    monkeypatch.setattr(consejo.httpx, "post", post_falso)
    monkeypatch.setattr(consejo, "nvidia_chat",
                        lambda prompt, modelo="", sistema="", tiempo_max=300: "Añade un pie con la página X de Y.")

    r = consejo.consultar("¿Cómo pagino un PDF de 80 facturas?", "proyecto_test",
                          modelos=["gemini/gemini-3.8-flash", "nvidia/nemotron-3-ultra-550b-a55b"])

    assert [x["modelo"] for x in r["respuestas"]] == ["gemini/gemini-3.8-flash", "nvidia/nemotron-3-ultra-550b-a55b"]
    assert all(not x["error"] for x in r["respuestas"])
    assert "cabecera" in r["respuestas"][0]["texto"] and "pie" in r["respuestas"][1]["texto"]
    assert visto["url"] == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert visto["headers"] == {"Authorization": "Bearer clave-gemini-de-prueba"}
    assert visto["json"]["model"] == "gemini-3.8-flash"

    contenido = (consejo_temporal / r["archivo"]).read_text(encoding="utf-8")
    assert "## Respuesta de gemini/gemini-3.8-flash" in contenido
    assert "## Respuesta de nvidia/nemotron-3-ultra-550b-a55b" in contenido


def test_sin_modelo_se_usa_el_de_por_defecto_de_cada_asesor(consejo_temporal, monkeypatch):
    modelos, urls = [], []

    def post_falso(url, **kw):
        urls.append(url)
        modelos.append(kw["json"]["model"])
        return _RespuestaChat("ok")
    monkeypatch.setattr(consejo.httpx, "post", post_falso)
    monkeypatch.setenv("GEMINI_API_KEY", "clave-gemini-de-prueba")
    monkeypatch.setenv("MISTRAL_API_KEY", "clave-mistral-de-prueba")

    consejo.consultar("¿Algo?", "proyecto_test", modelos=["gemini/", "mistral/"])

    assert modelos == ["gemini-3.8-flash", "mistral-small-latest"]
    assert urls == ["https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                    "https://api.mistral.ai/v1/chat/completions"]


def test_sin_llave_de_gemini_avisa_y_sigue_con_la_otra(consejo_temporal, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(consejo.httpx, "post", lambda *a, **k: pytest.fail("no debía llamarse sin llave"))
    monkeypatch.setattr(consejo, "nvidia_chat",
                        lambda prompt, modelo="", sistema="", tiempo_max=300: "Crítica de NVIDIA.")

    r = consejo.consultar("Pregunta test", "proyecto_test",
                          modelos=["gemini/gemini-3.8-flash", "nvidia/nemotron-3-ultra-550b-a55b"])

    falla, ok = r["respuestas"]
    assert falla["error"] and "GEMINI_API_KEY" in falla["error"] and "Tus llaves" in falla["error"]
    assert falla["texto"] == ""
    assert not ok["error"] and ok["texto"] == "Crítica de NVIDIA."
    contenido = (consejo_temporal / r["archivo"]).read_text(encoding="utf-8")
    assert "**Error:**" in contenido and "Crítica de NVIDIA." in contenido


def test_el_429_del_plan_gratuito_se_explica(consejo_temporal, monkeypatch):
    """El fallo más probable de la capa gratis (429) no rompe el Consejo ni asusta: se explica."""
    import httpx

    monkeypatch.setenv("MISTRAL_API_KEY", "clave-mistral-de-prueba")
    falsa = httpx.Response(429, text='{"message":"Rate limit exceeded"}',
                           request=httpx.Request("POST", "https://api.mistral.ai/v1/chat/completions"))
    monkeypatch.setattr(consejo.httpx, "post", lambda *a, **k: falsa)
    monkeypatch.setattr(consejo, "nvidia_chat", lambda *a, **k: "La otra IA sí responde.")

    r = consejo.consultar("Pregunta test", "proyecto_test",
                          modelos=["mistral/mistral-small-latest", "nvidia/nemotron-3-ultra-550b-a55b"])

    falla, ok = r["respuestas"]
    assert "límite de su plan gratuito" in falla["error"] and "429" in falla["error"]
    assert "clave-mistral-de-prueba" not in falla["error"]  # la llave nunca se muestra
    assert ok["texto"] == "La otra IA sí responde."


def test_solo_local_no_manda_nada_a_gemini(consejo_temporal, monkeypatch):
    """Privacidad: en un proyecto solo_local ni Gemini ni Mistral ni NVIDIA; solo Ollama."""
    monkeypatch.setattr(consejo, "privacidad", lambda proyecto="", ruta="": ("secreto", "solo_local"))
    monkeypatch.setitem(consejo.CONFIG["consejo"], "modelos_locales", ["qwen2.5-coder:7b"])
    monkeypatch.setattr(consejo.httpx, "post", lambda *a, **k: pytest.fail("solo_local no puede salir a la nube"))
    monkeypatch.setattr(consejo, "nvidia_chat", lambda *a, **k: pytest.fail("solo_local no puede salir a la nube"))
    llamadas = []

    def ollama_falso(prompt, modelo="", sistema="", formato_json=False, tiempo_max=600):
        llamadas.append(modelo)
        return "Crítica local."
    monkeypatch.setattr(consejo, "ollama_chat", ollama_falso)

    r = consejo.consultar("Pregunta test", "secreto", modelos=["gemini/gemini-3.8-flash", "mistral/mistral-small-latest"])

    assert llamadas == ["qwen2.5-coder:7b"]
    assert [x["modelo"] for x in r["respuestas"]] == ["qwen2.5-coder:7b"]


# ---- Config y opencode.json sin z-ai/glm-5.3 ------------------------------------

def test_nvidia_no_esta_en_la_escalera_de_codigo_pero_sigue_para_lo_demas():
    """Decisión del dueño (2026-10-30): acertó 2 de 21 tareas de código; sirve para resúmenes y consultas."""
    from puente.config import CONFIG
    assert not [m for m in CONFIG["opencode"]["escalera"] if m.startswith("nvidia/")]
    assert [m for m in CONFIG["opencode"]["modelos"] if m.startswith("nvidia/")]
    assert CONFIG["nvidia"]["modelo_resumen"]


def test_la_config_no_trae_glm_5_3():
    from puente.config import CONFIG
    assert "nvidia/z-ai/glm-5.3" not in CONFIG["opencode"]["escalera"]
    assert "nvidia/z-ai/glm-5.3" not in CONFIG["opencode"]["modelos"]
    assert "z-ai/glm-5.3" not in CONFIG["consejo"]["modelos"]
    # 2026-12-20: minimax no respondió en 90 s; la consulta pasó a nemotron-3.5-lightning (medido 6 s)
    assert CONFIG["nvidia"]["modelo_consulta"] == "nvidia/nemotron-3.5-lightning-30b-a3b"
    assert "minimaxai/minimax-m3.1-flash" in CONFIG["consejo"]["modelos"]


def test_opencode_json_sin_glm_5_3():
    import json
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    datos = json.loads((root / "opencode" / "opencode.json").read_text(encoding="utf-8"))
    assert "z-ai/glm-5.3" not in datos["provider"]["nvidia"]["models"]


# ---- Kimi por Go: el 400 de temperature se repite sin ese campo -----------------

def test_go_kimi_400_de_temperature_se_repite_sin_temperature(monkeypatch):
    import httpx
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "clave-go")
    monkeypatch.setattr(consejo, "sesion_opencode_go", lambda: "sesion-de-prueba")
    url = "https://opencode.ai/inference/go/openai/v1/chat/completions"
    llamadas = []

    def post_falso(url_, **kw):
        llamadas.append(kw["json"])
        if len(llamadas) == 1:
            return httpx.Response(400, text='{"error": "invalid temperature: only 1 is allowed"}',
                                  request=httpx.Request("POST", url_))
        return _RespuestaChat("Kimi respondió bien")

    monkeypatch.setattr(consejo.httpx, "post", post_falso)

    texto = consejo._chat_compatible("go", url, "OPENCODE_GO_API_KEY", "kimi-k3.1-pro", "pregunta", "sistema")

    assert texto == "Kimi respondió bien"
    assert len(llamadas) == 2
    assert "temperature" in llamadas[0] and "temperature" not in llamadas[1]


def test_go_400_por_otra_causa_no_se_repite_y_da_error(monkeypatch):
    import httpx
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "clave-go")
    monkeypatch.setattr(consejo, "sesion_opencode_go", lambda: "sesion-de-prueba")
    url = "https://opencode.ai/inference/go/openai/v1/chat/completions"
    llamadas = []

    def post_falso(url_, **kw):
        llamadas.append(kw["json"])
        return httpx.Response(400, text='{"error": "bad request"}',
                              request=httpx.Request("POST", url_))

    monkeypatch.setattr(consejo.httpx, "post", post_falso)

    with pytest.raises(RuntimeError) as exc:
        consejo._chat_compatible("go", url, "OPENCODE_GO_API_KEY", "kimi-k3.1-pro", "pregunta", "sistema")

    assert len(llamadas) == 1  # no se repite
    assert "400" in str(exc.value)


# ---- Al fallar, el paso al respaldo lleva el error real -------------------------

def test_al_fallar_pasa_al_respaldo_con_el_error_real(monkeypatch):
    from puente import laboratorio
    motivos = []
    monkeypatch.setattr(laboratorio.registro, "conectar", lambda: None)
    monkeypatch.setattr(laboratorio.registro, "tarea",
                        lambda con, tid: {"modo": "informacion", "directorio": ".", "especificacion": "x",
                                          "modelo": "opencode/deepseek-v4.1-flash-free", "rama": "r"})
    monkeypatch.setattr(laboratorio.registro, "actualizar_tarea", lambda *a, **k: None)
    monkeypatch.setattr(laboratorio.registro, "evento", lambda *a, **k: None)
    monkeypatch.setattr(laboratorio, "_con_respaldo", lambda t: True)
    monkeypatch.setattr(laboratorio, "_pasar_a_respaldo",
                        lambda tid, motivo, tiempo_max_s: motivos.append(motivo) or None)
    monkeypatch.setattr(laboratorio.opencode, "ejecutar",
                        lambda *a, **k: {"abortada": False, "error": "el error real de OpenCode",
                                         "resumen_ejecutor": "", "costo_usd": 0, "tokens_entrada": 0,
                                         "tokens_salida": 0})

    laboratorio.delegar_correr(1)

    assert motivos and "el error real de OpenCode" in motivos[0]
