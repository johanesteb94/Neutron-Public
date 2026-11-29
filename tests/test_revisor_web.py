import base64
import builtins
from pathlib import Path

import pytest

from puente import artefactos, modelos, registro, revisor_web
from puente.config import CONFIG


def revisar_con_edge_o_saltar(html: Path, salida: Path) -> dict:
    resultado = revisor_web.revisar(html, salida)
    if resultado["ok"] is None:
        pytest.skip(f"Playwright o Edge no disponibles: {resultado['error']}")
    return resultado


def test_edge_consola_red_y_captura(tmp_path):
    html = tmp_path / "consola.html"
    html.write_text('<body><p>Una página con texto suficiente</p>'
                    '<img src="https://ejemplo.invalid/a.png">'
                    '<script>console.error("x")</script></body>', encoding="utf-8")
    r = revisar_con_edge_o_saltar(html, tmp_path / "salida")
    assert any("x" in error for error in r["errores_consola"])
    assert r["bloqueadas"] >= 1
    assert "https://ejemplo.invalid/a.png" in r["bloqueadas_urls"]
    assert Path(r["captura"]).is_file()
    assert r["captura"].endswith("consola.png")
    assert r["ok"] is False


def test_edge_detecta_body_en_blanco(tmp_path):
    html = tmp_path / "blanco.html"
    html.write_text("<html><body></body></html>", encoding="utf-8")
    r = revisar_con_edge_o_saltar(html, tmp_path / "salida")
    assert r["en_blanco"] is True
    assert r["ok"] is False


def test_edge_detecta_error_javascript(tmp_path):
    html = tmp_path / "error.html"
    html.write_text('<body><p>Contenido visible de la página</p>'
                    '<script>throw new Error("boom")</script></body>', encoding="utf-8")
    r = revisar_con_edge_o_saltar(html, tmp_path / "salida")
    assert any("boom" in error for error in r["errores_js"])
    assert r["ok"] is False


def test_edge_ve_la_pagina_en_celular(tmp_path):
    html = tmp_path / "celular.html"
    html.write_text('<meta name="viewport" content="width=device-width, initial-scale=1">'
                    '<body><p id="ancho"></p><script>'
                    'const ancho = window.innerWidth;'
                    'document.getElementById("ancho").textContent = `El ancho de la ventana es ${ancho} píxeles`;'
                    'if (ancho !== 390) throw new Error(`Ancho inesperado: ${ancho}`);'
                    '</script></body>', encoding="utf-8")
    r = revisor_web.revisar(html, tmp_path / "s", movil=True)
    if r["ok"] is None:
        pytest.skip(f"Playwright o Edge no disponibles: {r['error']}")
    assert r["ok"] is True, r
    assert r["errores_js"] == []
    assert r["captura"].endswith("celular-movil.png")


def test_revisar_sin_playwright_no_lanza(monkeypatch, tmp_path):
    import_real = builtins.__import__

    def import_sin_playwright(nombre, *args, **kwargs):
        if nombre == "playwright" or nombre.startswith("playwright."):
            raise ImportError("simulado: falta playwright")
        return import_real(nombre, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", import_sin_playwright)
    r = revisor_web.revisar(tmp_path / "pagina.html", tmp_path)
    assert r["ok"] is None
    assert "Playwright no está instalado" in r["error"]


def test_describir_manda_imagen_y_pedido(monkeypatch, tmp_path):
    captura = tmp_path / "captura.png"
    contenido = b"png de prueba"
    captura.write_bytes(contenido)
    llamadas = []

    def chat_simulado(prompt, **kwargs):
        llamadas.append((prompt, kwargs))
        return "Se ve una página."

    monkeypatch.setattr(modelos, "ollama_chat", chat_simulado)
    assert revisor_web.describir(captura, "Crear un tablero") == "Se ve una página."
    prompt, kwargs = llamadas[0]
    assert "Crear un tablero" in prompt
    assert kwargs["imagenes"] == [base64.b64encode(contenido).decode("ascii")]
    assert kwargs["pensar"] is False
    assert kwargs["tiempo_max"] == 120


def test_describir_devuelve_vacio_si_ollama_falla(monkeypatch, tmp_path):
    captura = tmp_path / "captura.png"
    captura.write_bytes(b"png")

    def falla(*args, **kwargs):
        raise RuntimeError("Ollama apagado")

    monkeypatch.setattr(modelos, "ollama_chat", falla)
    assert revisor_web.describir(captura, "pedido") == ""


def test_ollama_chat_agrega_images_solo_cuando_se_piden(monkeypatch):
    cuerpos = []

    class Respuesta:
        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": "listo"}}

    def post_simulado(url, json, timeout):
        cuerpos.append(json)
        return Respuesta()

    monkeypatch.setattr(modelos.httpx, "post", post_simulado)
    modelos.ollama_chat("mira", modelo="vision", imagenes=["abc"])
    assert cuerpos[-1]["messages"][-1]["images"] == ["abc"]
    modelos.ollama_chat("resume", modelo="texto")
    assert all("images" not in mensaje for mensaje in cuerpos[-1]["messages"])


def activar_revision(monkeypatch):
    monkeypatch.setitem(CONFIG.setdefault("laboratorio", {}), "revisar_paginas", True)
    monkeypatch.setitem(CONFIG["laboratorio"], "describir_capturas", True)


def test_revisar_tarea_solo_tres_html_guarda_informes_y_eventos(monkeypatch, tmp_path):
    activar_revision(monkeypatch)
    monkeypatch.setattr(artefactos, "CARPETA_NEUTRON", tmp_path / "neutron")
    monkeypatch.setattr(registro, "tarea", lambda con, tid: {
        "titulo": "Tablero", "especificacion": "no se debe usar si llega pedido"})
    revisadas = []
    descripciones = []
    registros = []
    informes = []
    eventos = []

    def resolver(t, ruta, base):
        return tmp_path / ruta

    def revisar_simulado(p, salida):
        revisadas.append(p.name)
        return {"ok": True, "errores_consola": [], "errores_js": [], "fallidas": [],
                "bloqueadas": 0, "bloqueadas_urls": [], "texto_visible": 50,
                "en_blanco": False, "captura": str(salida / f"{p.stem}.png"),
                "segundos": 1.2, "error": ""}

    def describir_simulado(captura, pedido):
        descripciones.append((captura.name, pedido))
        return "Se ve el tablero pedido."

    monkeypatch.setattr(artefactos, "resolver", resolver)
    monkeypatch.setattr(revisor_web, "revisar", revisar_simulado)
    monkeypatch.setattr(revisor_web, "describir", describir_simulado)
    monkeypatch.setattr(artefactos, "registrar", lambda *args, **kwargs: registros.append((args, kwargs)))
    monkeypatch.setattr(artefactos, "guardar_de_neutron",
                        lambda *args: informes.append(args))
    monkeypatch.setattr(registro, "evento", lambda *args: eventos.append(args))
    hechos = ([{"tipo": "html", "nombre": f"pagina{i}.html", "ruta": f"pagina{i}.html", "base": "tarea"}
               for i in range(4)]
              + [{"tipo": "reporte", "nombre": "notas.txt", "ruta": "notas.txt", "base": "tarea"}])
    resultados = revisor_web.revisar_tarea(7, hechos, object(), pedido="Crear un tablero")
    assert len(resultados) == 3
    assert revisadas == ["pagina0.html", "pagina1.html", "pagina2.html"]
    assert len(registros) == 3
    assert all(kwargs["base"] == "neutron" and kwargs["origen"] == "neutron"
               for args, kwargs in registros)
    assert len(descripciones) == 3
    assert all(pedido == "Tablero\nCrear un tablero" for nombre, pedido in descripciones)
    assert len(informes) == 3
    assert informes[0][1] == "revision-pagina0.html.md"
    assert "Revisión automática de pagina0.html" in informes[0][2]
    assert "Lo que ve bonsai-2:4b (pista, no veredicto)" in informes[0][2]
    assert len(eventos) == 3
    assert "🔎 página revisada: pagina0.html" in eventos[0][2]
    assert "bonsai: Se ve el tablero pedido." in eventos[0][2]


def test_revisar_tarea_apagado_no_abre_edge(monkeypatch):
    monkeypatch.setitem(CONFIG.setdefault("laboratorio", {}), "revisar_paginas", False)

    def no_debe_llamarse(*args, **kwargs):
        raise AssertionError("la revisión estaba apagada")

    monkeypatch.setattr(revisor_web, "revisar", no_debe_llamarse)
    assert revisor_web.revisar_tarea(7, [{"tipo": "html", "nombre": "a.html"}], object()) == []


def test_edge_ve_la_pagina_en_dia_y_en_noche(tmp_path):
    html = tmp_path / "tema.html"
    html.write_text('<style>body{background:#000}@media (prefers-color-scheme: light){body{background:#fff}}</style>'
                    '<body><p id="t">Una página que cambia con el tema</p>'
                    '<script>document.getElementById("t").textContent = '
                    'matchMedia("(prefers-color-scheme: light)").matches ? "Esta página está en modo día" : "Esta página está en modo noche"</script></body>',
                    encoding="utf-8")
    if revisor_web.revisar(html, tmp_path / "s")["ok"] is None:
        pytest.skip("Playwright o Edge no disponibles")
    r = revisor_web.revisar_temas(html, tmp_path / "s")
    assert r["noche"]["captura"].endswith("tema-noche.png") and r["dia"]["captura"].endswith("tema-dia.png")
    assert Path(r["noche"]["captura"]).read_bytes() != Path(r["dia"]["captura"]).read_bytes()
    assert r["dia"]["ok"] and r["noche"]["ok"]


def test_cargas_bloqueadas_no_son_errores_de_consola(tmp_path):
    html = tmp_path / "cdn.html"
    html.write_text('<body><p>Página que pide una librería de un CDN</p>'
                    '<script src="https://cdn.ejemplo.invalid/lib.js"></script></body>', encoding="utf-8")
    r = revisar_con_edge_o_saltar(html, tmp_path / "s")
    assert r["bloqueadas"] >= 1 and r["errores_consola"] == [] and r["ok"] is True


def test_revisar_tarea_con_temas_revisa_tambien_en_claro(monkeypatch, tmp_path):
    activar_revision(monkeypatch)
    monkeypatch.setitem(CONFIG["laboratorio"], "describir_capturas", False)
    monkeypatch.setattr(artefactos, "CARPETA_NEUTRON", tmp_path / "neutron")
    monkeypatch.setattr(registro, "tarea", lambda con, tid: {"titulo": "Panel"})
    pagina = tmp_path / "panel.html"
    pagina.write_text('<html data-tema="auto"><body>hola</body></html>', encoding="utf-8")
    llamadas, informes = [], []

    def revisar_simulado(p, salida, esquema=None):
        llamadas.append(esquema)
        return {"ok": True, "captura": str(salida / f"{p.stem}-{esquema or 'x'}.png")}

    monkeypatch.setattr(artefactos, "resolver", lambda t, ruta, base: pagina)
    monkeypatch.setattr(revisor_web, "revisar", revisar_simulado)
    monkeypatch.setattr(artefactos, "registrar", lambda *a, **k: None)
    monkeypatch.setattr(artefactos, "guardar_de_neutron", lambda *a: informes.append(a))
    monkeypatch.setattr(registro, "evento", lambda *a: None)
    revisor_web.revisar_tarea(7, [{"tipo": "html", "nombre": "panel.html", "ruta": "panel.html", "base": "tarea"}],
                              object(), pedido="modo día")
    assert llamadas == [None, "light"]
    assert "También en tema claro (día) ✅" in informes[0][2]
