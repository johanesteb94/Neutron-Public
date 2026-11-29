"""Pruebas de la plantilla de movimiento determinista (movimiento.js y demo.html)."""

from pathlib import Path
import pytest

RAIZ = Path(__file__).resolve().parent.parent
PLANTILLA = RAIZ / "plantillas" / "movimiento"


def test_js_sin_timers():
    js_path = PLANTILLA / "movimiento.js"
    contenido = js_path.read_text(encoding="utf-8")

    # Limpiar comentarios para evitar falsos positivos
    lineas = [l for l in contenido.splitlines() if not l.strip().startswith("//") and not l.strip().startswith("*")]
    codigo = "\n".join(lineas)

    assert "setTimeout" not in codigo, "movimiento.js contiene setTimeout"
    assert "setInterval" not in codigo, "movimiento.js contiene setInterval"


def test_demo_sin_timers_ni_css_animations():
    demo_path = PLANTILLA / "demo.html"
    contenido = demo_path.read_text(encoding="utf-8")

    assert "setTimeout" not in contenido, "demo.html contiene setTimeout"
    assert "setInterval" not in contenido, "demo.html contiene setInterval"
    assert "@keyframes" not in contenido, "demo.html contiene @keyframes"


def _hay_playwright():
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return False
    try:
        with sync_playwright() as p:
            p.chromium.launch(headless=True).close()
        return True
    except Exception:
        return False


@pytest.mark.skipif(not _hay_playwright(), reason="Playwright o Chromium no están instalados")
def test_demo_playwright_contrato_y_determinismo():
    from playwright.sync_api import sync_playwright

    demo_file = PLANTILLA / "demo.html"
    file_url = demo_file.as_uri()

    errores_consola = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        page.on("console", lambda msg: errores_consola.append(msg.text) if msg.type == "error" else None)

        page.goto(file_url)
        page.wait_for_load_state("domcontentloaded")

        # 1. Sin errores de consola
        assert len(errores_consola) == 0, f"Errores en consola: {errores_consola}"

        # 2. window.neutronDuracion > 20
        duracion = page.evaluate("window.neutronDuracion")
        assert isinstance(duracion, (int, float)), f"neutronDuracion debe ser un número, obtenido {type(duracion)}"
        assert duracion > 20, f"neutronDuracion debe ser > 20, obtenido {duracion}"

        # 3. window.neutronListo == True
        listo = page.evaluate("window.neutronListo")
        assert listo is True, "window.neutronListo debe ser true"

        # 4. Determinismo: neutronSeek(5) dos veces con neutronSeek(15) en medio
        html_t5_primero = page.evaluate("""() => {
            window.neutronSeek(5);
            return document.getElementById('lienzo').outerHTML;
        }""")

        page.evaluate("""() => { window.neutronSeek(15); }""")

        html_t5_segundo = page.evaluate("""() => {
            window.neutronSeek(5);
            return document.getElementById('lienzo').outerHTML;
        }""")

        assert html_t5_primero == html_t5_segundo, "neutronSeek(5) no es determinista tras llamar a neutronSeek(15)"

        browser.close()
