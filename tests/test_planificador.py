"""Tests para puente/planificador.py: el planificador de Neutron v2 sin Claude
(DISENO_NEUTRON_V2.md, secciones 5.2 y 5.10). Nunca se llama a un modelo real: la
función «llamar» es falsa y «llamar_modelo» se prueba con httpx.post simulado."""

import json
import shutil
from pathlib import Path

import httpx
import pytest

from puente import planificador

PLANTILLA = Path(__file__).resolve().parent.parent / "plantillas" / "juego-web"

IDEA = "Haz que la nave vaya más rápido y que caigan más objetos."

PLAN_VALIDO = {
    "objetivo": "Hacer la nave más rápida.",
    "pasos": [
        {
            "id": 1,
            "objetivo": "Subir la velocidad de la nave en CONFIG.",
            "archivos": ["juego.js"],
            "criterios": ["Las pruebas pasan", "la velocidad sube"],
            "comprobacion": "python -m pytest -q",
        }
    ],
}

PLAN_SIN_OBLIGATORIO = {
    "objetivo": "Hacer la nave más rápida.",
    "pasos": [
        {
            "id": 1,
            "objetivo": "Subir la velocidad de la nave.",
            "archivos": ["juego.js"],
            "criterios": ["la velocidad sube"],
            "comprobacion": "python -m pytest -q",
        }
    ],
}

PLAN_TOCA_TESTS = {
    "objetivo": "Cambiar las pruebas.",
    "pasos": [
        {
            "id": 1,
            "objetivo": "Editar la prueba del juego.",
            "archivos": ["tests/test_juego.py"],
            "criterios": ["Las pruebas pasan"],
            "comprobacion": "python -m pytest -q",
        }
    ],
}


def _carpeta_minima(tmp_path):
    """Una carpeta con neutron.yaml y checks.yaml (una comprobación crítica y tests/
    protegidos), más un juego.js que ya existe."""
    carpeta = tmp_path / "proyecto"
    carpeta.mkdir()
    (carpeta / "neutron.yaml").write_text(
        "tipo: juego-web\n"
        "nombre: Juego web\n"
        "instrucciones: |\n"
        "  Haz cambios pequeños sobre la plantilla.\n",
        encoding="utf-8",
    )
    (carpeta / "checks.yaml").write_text(
        "checks:\n"
        "  - nombre: Las pruebas pasan\n"
        "    tipo: comando\n"
        "    comando: python -m pytest -q\n"
        "    critico: true\n"
        "protegidos:\n"
        "  - tests/\n"
        "  - checks.yaml\n"
        "  - neutron.yaml\n",
        encoding="utf-8",
    )
    (carpeta / "juego.js").write_text("// vacío", encoding="utf-8")
    return carpeta


def _copiar_juego(tmp_path):
    carpeta = tmp_path / "juego"
    shutil.copytree(PLANTILLA, carpeta)
    return carpeta


# ---- contexto ---------------------------------------------------------------

def test_contexto_lee_la_plantilla_juego_web(tmp_path):
    carpeta = _copiar_juego(tmp_path)
    (carpeta / ".git").mkdir()
    (carpeta / ".git" / "config").write_text("[core]", encoding="utf-8")
    (carpeta / "__pycache__").mkdir()
    (carpeta / "__pycache__" / "juego.cpython.pyc").write_bytes(b"x")

    ctx = planificador.contexto(str(carpeta))

    assert ctx["tipo"] == "juego-web"
    assert ctx["nombre"] == "Juego web"
    assert "Las pruebas pasan" in ctx["obligatorios"]
    assert "index.html" in ctx["archivos"]
    assert "tests/test_juego.py" in ctx["archivos"]
    assert not any(".git" in a.split("/") for a in ctx["archivos"])
    assert not any(".venv" in a for a in ctx["archivos"])
    assert not any("__pycache__" in a for a in ctx["archivos"])


def test_contexto_sin_neutron_yaml_lanza_error_en_espanol(tmp_path):
    with pytest.raises(ValueError, match="neutron.yaml"):
        planificador.contexto(str(tmp_path))


# ---- planificar -------------------------------------------------------------

def test_plan_valido_a_la_primera(tmp_path):
    carpeta = _carpeta_minima(tmp_path)
    llamadas = []

    def llamar(prompt):
        llamadas.append(prompt)
        return json.dumps(PLAN_VALIDO)

    r = planificador.planificar(IDEA, str(carpeta), llamar=llamar)

    assert r["ok"] is True
    assert r["intentos"] == 1
    assert r["plan"]["objetivo"] == "Hacer la nave más rápida."
    assert len(llamadas) == 1


def test_invalido_y_luego_valido(tmp_path):
    carpeta = _carpeta_minima(tmp_path)
    llamadas = []

    def llamar(prompt):
        llamadas.append(prompt)
        return json.dumps(PLAN_SIN_OBLIGATORIO if len(llamadas) == 1 else PLAN_VALIDO)

    r = planificador.planificar(IDEA, str(carpeta), llamar=llamar)

    assert r["ok"] is True
    assert r["intentos"] == 2
    assert len(llamadas) == 2
    assert "falta el criterio obligatorio" in llamadas[1]


def test_invalido_dos_veces(tmp_path):
    carpeta = _carpeta_minima(tmp_path)

    def llamar(prompt):
        return json.dumps(PLAN_SIN_OBLIGATORIO)

    r = planificador.planificar(IDEA, str(carpeta), llamar=llamar)

    assert r["ok"] is False
    assert r["intentos"] == 2
    assert any("falta el criterio obligatorio" in e for e in r["errores"])


def test_texto_sin_json_y_luego_valido(tmp_path):
    carpeta = _carpeta_minima(tmp_path)
    llamadas = []

    def llamar(prompt):
        llamadas.append(prompt)
        return "Aquí no hay ningún plan." if len(llamadas) == 1 else json.dumps(PLAN_VALIDO)

    r = planificador.planificar(IDEA, str(carpeta), llamar=llamar)

    assert r["ok"] is True
    assert r["intentos"] == 2


def test_paso_que_toca_protegido_es_error(tmp_path):
    carpeta = _carpeta_minima(tmp_path)

    def llamar(prompt):
        return json.dumps(PLAN_TOCA_TESTS)

    r = planificador.planificar(IDEA, str(carpeta), llamar=llamar)

    assert r["ok"] is False
    assert any("protegido" in e and "tests/test_juego.py" in e for e in r["errores"])


def test_idea_corta_no_llama_al_modelo(tmp_path):
    carpeta = _carpeta_minima(tmp_path)
    llamadas = []

    def llamar(prompt):
        llamadas.append(prompt)
        return json.dumps(PLAN_VALIDO)

    r = planificador.planificar("hola", str(carpeta), llamar=llamar)

    assert r["ok"] is False
    assert r["errores"] == ["Cuéntale a Neutron un poco más de lo que quieres"]
    assert llamadas == []


# ---- llamar_modelo ----------------------------------------------------------

def test_llamar_modelo_arma_url_cabecera_y_modelo(monkeypatch):
    captura = {}

    class Respuesta:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "hola desde el broker"}}]}

    def post_falso(url, **kwargs):
        captura["url"] = url
        captura["kwargs"] = kwargs
        return Respuesta()

    monkeypatch.setattr(httpx, "post", post_falso)

    resultado = planificador.llamar_modelo("el prompt")

    assert resultado == "hola desde el broker"
    assert captura["url"] == "http://127.0.0.1:8762/deepseek/v1/chat/completions"
    assert captura["kwargs"]["headers"] == {"Authorization": "Bearer neutron-broker"}
    cuerpo = captura["kwargs"]["json"]
    assert cuerpo["model"] == "deepseek-v4-pro"
    assert cuerpo["messages"] == [{"role": "user", "content": "el prompt"}]
    assert cuerpo["temperature"] == 0.2
    assert captura["kwargs"]["timeout"] == 180


def test_llamar_modelo_dice_el_tope_y_no_abre_neutron(monkeypatch):
    """El 429 del broker es el tope de gasto: el mensaje lo dice (no «abre Neutron»)."""
    import httpx
    from puente import planificador
    falsa = httpx.Response(429, json={"error": {"message": "Neutron: se llegó al tope de gasto de hoy (2.50 USD)."}},
                           request=httpx.Request("POST", "http://127.0.0.1:8762/deepseek/v1/chat/completions"))
    monkeypatch.setattr(httpx, "post", lambda *a, **k: falsa)
    with pytest.raises(RuntimeError) as e:
        planificador.llamar_modelo("hola")
    assert "tope" in str(e.value) and "abre Neutron" not in str(e.value)
