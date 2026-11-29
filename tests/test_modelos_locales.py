"""Pruebas de puente/modelos_locales.py: recomendación de modelos locales sin red ni procesos."""

from puente import modelos_locales

INSTALADOS = [
    {"nombre": "bonsai-2:4b", "gb": 1.6},
    {"nombre": "embeddinggemma-2:latest", "gb": 1.3},
    {"nombre": "gemma3:270m", "gb": 0.3},
    {"nombre": "andreymaznyak/qwen2.5-coder-32k:14b", "gb": 9.0},
]


def test_donde_corre():
    assert modelos_locales.donde_corre(1.6, 32, 4) == "gpu"
    assert modelos_locales.donde_corre(6.6, 32, 4) == "mixto"
    assert modelos_locales.donde_corre(40, 8, 0) == "no_cabe"


def test_instalados():
    r = modelos_locales.recomendar(32, 4, INSTALADOS)
    por_rol = {fila["rol"]: fila for fila in r["recomendados"]}
    assert [fila["rol"] for fila in r["recomendados"]] == ["lector", "embeddings", "revisor", "codigo"]
    assert por_rol["lector"]["instalado"] is True
    assert por_rol["embeddings"]["instalado"] is True
    assert por_rol["revisor"]["instalado"] is False
    assert por_rol["codigo"]["instalado"] is False


def test_sobran():
    r = modelos_locales.recomendar(32, 4, INSTALADOS)
    assert r["sobran"] == [
        {"nombre": "andreymaznyak/qwen2.5-coder-32k:14b", "gb": 9.0},
        {"nombre": "gemma3:270m", "gb": 0.3},
    ]
    assert r["liberar_gb"] == 9.3


def test_texto():
    t = modelos_locales.texto(modelos_locales.recomendar(32, 4, INSTALADOS))
    assert "✓ lector: bonsai-2:4b" in t
    assert "↓ revisor: gemma4:e4b" in t
    assert "Sobran (liberan 9.3 GB)" in t


def test_lo_que_usa_la_configuracion_no_sobra_y_lo_que_falta_se_avisa():
    """2026-11-14: la auditoría usa abliterate y los resúmenes qwen2.5-coder; no se puede proponer borrarlos."""
    conf = {"ollama": {"modelo_resumen": "qwen2.5-coder-32k", "modelo_lector": "bonsai-2:4b"},
            "auditoria": {"modelos": ["qwen2.5-coder:7b", "huihui_ai/qwen2.5-abliterate:7b-instruct"]},
            "lecciones": {"modelo": "colibri/qwen3"}}
    usados = modelos_locales.usados_por_config(conf)
    assert "colibri/qwen3" not in usados and "bonsai-2:4b" in usados
    instalados = [{"nombre": "bonsai-2:4b", "gb": 1.6}, {"nombre": "huihui_ai/qwen2.5-abliterate:7b-instruct", "gb": 4.7},
                  {"nombre": "gemma3:270m", "gb": 0.3}]
    r = modelos_locales.con_config(modelos_locales.recomendar(32, 4, instalados), usados, instalados)
    assert [s["nombre"] for s in r["sobran"]] == ["gemma3:270m"] and r["liberar_gb"] == 0.3
    assert [s["nombre"] for s in r["en_config"]] == ["huihui_ai/qwen2.5-abliterate:7b-instruct"]
    assert r["faltan_config"] == ["qwen2.5-coder-32k", "qwen2.5-coder:7b"]
    assert "La configuración los pide y no están: qwen2.5-coder-32k" in modelos_locales.texto(r)


def test_lo_que_usan_otros_programas_se_conserva():
    conf = {"modelos_locales": {"conservar": ["gemma3:4b", "nomic-embed-text"]}}
    instalados = [{"nombre": "gemma3:4b", "gb": 3.3}, {"nombre": "nomic-embed-text:latest", "gb": 0.3},
                  {"nombre": "gemma3:1b", "gb": 0.8}]
    r = modelos_locales.con_config(modelos_locales.recomendar(32, 4, instalados),
                                   modelos_locales.usados_por_config(conf), instalados)
    assert [s["nombre"] for s in r["sobran"]] == ["gemma3:1b"]
    assert {s["nombre"] for s in r["en_config"]} == {"gemma3:4b", "nomic-embed-text:latest"}
