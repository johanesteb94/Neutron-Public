"""La herramienta MCP revisar_pagina y la función común revisar_archivo: revisar una página
sin línea de comandos. Sin abrir Edge: el revisor va simulado (como en test_donde.py)."""

import importlib.util
import sys
from pathlib import Path

import anyio

from puente import revisor_web
import servidor_mcp

RAIZ = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("revisar_pagina", RAIZ / "scripts" / "revisar_pagina.py")
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


def _proyecto(tmp_path, monkeypatch):
    """Un proyecto «p» con una página dentro; servidor_mcp con sus piezas simuladas."""
    repo = tmp_path / "proyecto"
    repo.mkdir()
    (repo / "pagina.html").write_text("<html><body>hola</body></html>", encoding="utf-8")
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    monkeypatch.setattr(servidor_mcp, "exigir_para_cliente", lambda proyecto, ruta="": proyecto)
    monkeypatch.setattr(servidor_mcp, "proyectos", lambda: {"p": {"ruta_abs": str(repo)}})
    return repo


def _llamar(proyecto, ruta, temas=False, movil=False, describir=""):
    return anyio.run(servidor_mcp.revisar_pagina, proyecto, ruta, temas, movil, describir)


def test_ruta_fuera_del_proyecto_se_rechaza(tmp_path, monkeypatch):
    _proyecto(tmp_path, monkeypatch)
    fuera = tmp_path / "otro.html"
    fuera.write_text("<html></html>", encoding="utf-8")
    llamado = []
    monkeypatch.setattr(revisor_web, "revisar_archivo",
                        lambda *a, **k: llamado.append(a) or {"normal": {"ok": True}})
    assert "fuera" in _llamar("p", "..\\otro.html")
    assert "fuera" in _llamar("p", str(fuera))
    assert llamado == []


def test_archivo_que_no_existe_o_no_es_html(tmp_path, monkeypatch):
    repo = _proyecto(tmp_path, monkeypatch)
    llamado = []
    monkeypatch.setattr(revisor_web, "revisar_archivo", lambda *a, **k: llamado.append(a) or {})
    assert "No existe" in _llamar("p", "nada.html")
    (repo / "nota.txt").write_text("hola", encoding="utf-8")
    assert "no es una página" in _llamar("p", "nota.txt")
    assert llamado == []


def test_proyecto_desconocido(tmp_path, monkeypatch):
    _proyecto(tmp_path, monkeypatch)
    assert _llamar("otro", "pagina.html") == "No conozco el proyecto «otro»."


def test_revisa_y_resume_cada_vista(tmp_path, monkeypatch):
    repo = _proyecto(tmp_path, monkeypatch)
    llamadas = []

    def revisar_simulado(archivo, temas=False, movil=False, describir=""):
        llamadas.append((archivo, temas, movil, describir))
        base = {"errores_consola": ["boom"], "errores_js": [], "fallidas": [],
                "bloqueadas": 1, "texto_visible": 10, "en_blanco": False, "segundos": 1.0, "error": ""}
        if temas:
            return {"noche": {**base, "ok": True, "captura": str(repo / "noche.png")},
                    "dia": {**base, "ok": False, "captura": str(repo / "dia.png"), "vista": "Se ve rota."}}
        return {"normal": {**base, "ok": True, "captura": str(repo / "normal.png")}}

    monkeypatch.setattr(revisor_web, "revisar_archivo", revisar_simulado)
    salida = _llamar("p", "pagina.html", temas=True, describir="un tablero")
    assert llamadas == [(repo / "pagina.html", True, False, "un tablero")]
    assert "noche: bien" in salida and "dia: revisar" in salida
    assert "captura:" in salida and "noche.png" in salida
    assert "boom" in salida
    assert "pista, no veredicto" in salida and "Se ve rota." in salida


def test_revisar_archivo_elige_revisar_o_temas_y_describe(tmp_path, monkeypatch):
    html = tmp_path / "p.html"
    revisadas, temas, descritas = [], [], []

    def revisar_simulado(p, salida, movil=False):
        revisadas.append((p, salida, movil))
        return {"ok": True, "captura": str(salida / f"{p.stem}.png")}

    def temas_simulado(p, salida, movil=False):
        temas.append((p, salida, movil))
        return {"noche": {"ok": True, "captura": str(salida / f"{p.stem}-noche.png")},
                "dia": {"ok": True, "captura": str(salida / f"{p.stem}-dia.png")}}

    def describir_simulado(captura, pedido):
        descritas.append((captura, pedido))
        return "Se ve la página."

    monkeypatch.setattr(revisor_web, "revisar", revisar_simulado)
    monkeypatch.setattr(revisor_web, "revisar_temas", temas_simulado)
    monkeypatch.setattr(revisor_web, "describir", describir_simulado)
    monkeypatch.setattr(revisor_web, "DATOS", tmp_path / "datos")

    salida_esperada = tmp_path / "datos" / "revisiones" / "p"
    r = revisor_web.revisar_archivo(html, describir="un tablero")
    assert revisadas == [(html, salida_esperada, False)] and temas == []
    assert r["normal"]["vista"] == "Se ve la página."
    assert descritas == [(Path(r["normal"]["captura"]), "un tablero")]

    revisadas.clear(); temas.clear(); descritas.clear()
    r = revisor_web.revisar_archivo(html, temas=True, describir="modo día")
    assert temas == [(html, salida_esperada, False)] and revisadas == []
    assert len(descritas) == 2
    assert r["noche"]["vista"] == "Se ve la página." and r["dia"]["vista"] == "Se ve la página."


def test_main_del_script_usa_revisar_archivo(tmp_path, monkeypatch, capsys):
    llamadas = []

    def revisar_simulado(html, temas=False, movil=False, describir=""):
        llamadas.append((html, temas, movil, describir))
        return {"normal": {"ok": True, "captura": str(html), "nota": "x"}}

    monkeypatch.setattr(revisor_web, "revisar_archivo", revisar_simulado)
    monkeypatch.setattr(sys, "argv", ["revisar_pagina.py", "pagina.html"])
    assert script.main() == 0
    salida = capsys.readouterr().out
    assert llamadas == [(Path("pagina.html").resolve(), False, False, "")]
    assert "== normal: bien" in salida and "captura" in salida


def test_una_pagina_en_blanco_dice_por_que_hay_que_revisarla():
    """Sin errores pero en blanco: antes decía «revisar» sin explicar el motivo."""
    import servidor_mcp
    texto = servidor_mcp._texto_revision({"normal": {"ok": False, "en_blanco": True, "captura": "c.png"}})
    assert "normal: revisar" in texto and "en blanco" in texto
