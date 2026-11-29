"""Un modelo «colibri/…» va a Colibri por su API de OpenAI, no a Ollama (2026-11-07)."""

from puente import modelos


class _Respuesta:
    def raise_for_status(self):
        pass

    def json(self):
        return {"choices": [{"message": {"content": '```json\n{"a": 1}\n```'}}]}


def test_colibri_va_por_su_api_y_pide_el_json_en_el_sistema(monkeypatch):
    vistos = {}

    def post(url, timeout, json):
        vistos.update(url=url, timeout=timeout, cuerpo=json)
        return _Respuesta()
    monkeypatch.setattr(modelos.httpx, "post", post)
    texto = modelos.ollama_chat("describe", modelo="colibri/qwen3-coder", formato_json=True, tiempo_max=120)
    assert texto == '{"a": 1}'                                    # sin las vallas ```
    assert vistos["url"].endswith(":8000/v1/chat/completions") and vistos["timeout"] >= 600
    assert vistos["cuerpo"]["model"] == "qwen3-coder" and "response_format" not in vistos["cuerpo"]
    assert "JSON" in vistos["cuerpo"]["messages"][0]["content"]
