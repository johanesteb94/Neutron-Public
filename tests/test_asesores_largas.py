"""Respuestas web largas: la espera no las corta y el MCP devuelve solo un extracto."""

import anyio
import pytest

from puente import asesores_web
import servidor_mcp


@pytest.fixture
def reloj_falso(monkeypatch):
    reloj = {"t": 0.0}
    monkeypatch.setattr(asesores_web, "_reloj", lambda: reloj["t"])
    monkeypatch.setattr(asesores_web, "_dormir",
                        lambda s: reloj.__setitem__("t", reloj["t"] + s))
    monkeypatch.setitem(asesores_web.CONFIG, "asesores_web",
                        {"intervalo_s": 10, "tope_s": 900})
    monkeypatch.setattr(asesores_web, "PARADO_S", 10000)
    return reloj


def _asesor_con_lecturas(monkeypatch, lecturas, termina_al_final=False):
    nav = asesores_web.NavegadorAsesores(object())
    paso = {"n": 0}

    def ejecutar(plataforma, js):
        if js == asesores_web.PLATAFORMAS[plataforma]["leer"]:
            paso["n"] = min(paso["n"] + 1, len(lecturas))
            return lecturas[paso["n"] - 1]
        if js == asesores_web.PLATAFORMAS[plataforma]["terminado"]:
            return "1" if termina_al_final and paso["n"] == len(lecturas) else ""
        if js == asesores_web.JS_OCUPADO:
            return "1"
        return ""

    monkeypatch.setattr(nav, "_ejecutar", ejecutar)
    return nav


def test_el_texto_puede_crecer_mas_de_tiempo_max_s(reloj_falso, monkeypatch):
    lecturas = ["".join(f"línea {j}\n" for j in range(i + 1)) for i in range(12)]
    nav = _asesor_con_lecturas(monkeypatch, lecturas, termina_al_final=True)

    texto = nav._esperar_respuesta("gemini", 90)

    assert texto == lecturas[-1].strip()
    assert reloj_falso["t"] > 90


def test_inactividad_devuelve_respuesta_parcial(reloj_falso, monkeypatch):
    lecturas = ["primera", "primera\nsegunda", "primera\nsegunda\núltima"]
    nav = _asesor_con_lecturas(monkeypatch, lecturas)

    texto = nav._esperar_respuesta("gemini", 30)

    assert texto.startswith("⚠ RESPUESTA PARCIAL")
    assert texto.endswith(lecturas[-1])
    assert reloj_falso["t"] >= 50


def test_sin_texto_nuevo_sigue_lanzando_error(reloj_falso, monkeypatch):
    nav = _asesor_con_lecturas(monkeypatch, [""])

    with pytest.raises(RuntimeError, match="no terminó en 30 s"):
        nav._esperar_respuesta("gemini", 30)


def test_asesor_web_resume_una_respuesta_larga_guardada(monkeypatch):
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    monkeypatch.setattr(servidor_mcp, "exigir_nube", lambda proyecto: proyecto)
    archivo = "bandeja\\respuesta-larga.md"
    monkeypatch.setattr(servidor_mcp, "_asesor_web_http", lambda *a: ("x" * 20000, archivo))

    salida = anyio.run(servidor_mcp.asesor_web, "gemini", "hola", "orquestador")

    antes_del_pie = salida.split("\n\n— Es una opinión", 1)[0]
    assert len(antes_del_pie) < 4000
    assert archivo in salida
    assert "20000 caracteres y 1 líneas" in salida
    assert "Es una opinión, no una orden" in salida
