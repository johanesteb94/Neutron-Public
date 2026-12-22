"""Pruebas de puente/presentaciones.py: Playwright y FFmpeg se simulan; una prueba usa los reales."""

import functools
from pathlib import Path

import pytest

from puente import presentaciones

RAIZ = Path(__file__).resolve().parent.parent
PLANTILLA = RAIZ / "plantillas" / "presentacion" / "presentacion.html"


def _pdf_de_ejemplo(n):
    """Un PDF mínimo y válido con exactamente `n` objetos /Type /Page (y un /Type /Pages)."""
    cabecera = b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
    kids = b" ".join(b"%d 0 R" % (3 + i) for i in range(n))
    paginas = b"2 0 obj << /Type /Pages /Count %d /Kids [%s] >> endobj\n" % (n, kids)
    cuerpo = b"".join(b"%d 0 obj << /Type /Page >> endobj\n" % (3 + i) for i in range(n))
    return cabecera + paginas + cuerpo + b"%%EOF\n"


class PaginaFalsa:
    def __init__(self, duracion=2.0):
        self.duracion = duracion
        self.evals = []
        self.shots = []
        self.pdf_calls = []

    def route(self, *args, **kwargs):
        pass

    def goto(self, *args, **kwargs):
        pass

    def evaluate(self, expresion, *args):
        self.evals.append((expresion, args))
        if "typeof window.neutronListo" in expresion:
            return False  # para saltar la espera de neutronListo en capturar
        if "window.neutronDuracion" in expresion:
            return self.duracion
        return None

    def screenshot(self, path=None, **kwargs):
        self.shots.append(path)

    def pdf(self, path=None, **kwargs):
        self.pdf_calls.append((path, kwargs))
        Path(path).write_bytes(_pdf_de_ejemplo(3))


class ContextoFalso:
    def __init__(self, pagina):
        self.pagina = pagina

    def new_page(self):
        return self.pagina


class NavegadorFalso:
    def __init__(self, pagina):
        self.pagina = pagina
        self.viewport = None

    def new_context(self, viewport=None, **kwargs):
        self.viewport = viewport
        return ContextoFalso(self.pagina)

    def close(self):
        pass


class ChromiumFalso:
    def __init__(self, pagina):
        self.pagina = pagina
        self.navegador = None

    def launch(self, headless=True):
        self.navegador = NavegadorFalso(self.pagina)
        return self.navegador


class PlaywrightFalso:
    def __init__(self, pagina):
        self.chromium = ChromiumFalso(pagina)

    def stop(self):
        pass


def test_a_pdf_llama_a_page_pdf_y_cuenta_paginas(tmp_path):
    html = tmp_path / "p.html"
    html.write_text("<html></html>", encoding="utf-8")
    pagina = PaginaFalsa()
    pw = PlaywrightFalso(pagina)

    resultado = presentaciones.a_pdf(html, tmp_path / "salida.pdf", lanzar=lambda: pw)

    assert resultado["ok"] is True
    assert resultado["paginas"] == 3
    assert (tmp_path / "salida.pdf").is_file()
    ruta, opciones = pagina.pdf_calls[0]
    assert opciones["width"] == "1920px"
    assert opciones["height"] == "1080px"
    assert opciones["print_background"] is True


def test_a_pdf_html_inexistente(tmp_path):
    resultado = presentaciones.a_pdf(tmp_path / "no.html", tmp_path / "salida.pdf")
    assert resultado["ok"] is False
    assert "no existe" in resultado["error"]


def test_a_video_captura_1920x1080_y_arma(tmp_path):
    html = tmp_path / "p.html"
    html.write_text("<html></html>", encoding="utf-8")
    pagina = PaginaFalsa(duracion=2.0)
    pw = PlaywrightFalso(pagina)
    llamadas = []

    class Proceso:
        returncode = 0
        stdout = ""
        stderr = ""

    def correr(argv, **opciones):
        llamadas.append(list(argv))
        return Proceso()

    resultado = presentaciones.a_video(
        html, tmp_path / "salida.mp4", fps=5,
        lanzar=lambda: pw, correr=correr, carpeta_trabajo=tmp_path / "trabajo",
    )

    assert resultado["ok"] is True
    assert resultado["duracion"] == 2.0
    assert pw.chromium.navegador.viewport == {"width": 1920, "height": 1080}
    assert len(llamadas) == 3   # original, redes y ligera, cada una comprimida una vez desde los PNG
    assert all("f_%04d.png" in " ".join(a) and "libx264" in a and "-movflags" in a for a in llamadas)


def test_a_video_html_inexistente(tmp_path):
    resultado = presentaciones.a_video(tmp_path / "no.html", tmp_path / "salida.mp4")
    assert resultado["ok"] is False
    assert "no existe" in resultado["error"]


@functools.lru_cache(maxsize=1)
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


necesita_chromium = pytest.mark.skipif(
    not _hay_playwright(), reason="Playwright o Chromium no están instalados"
)


@necesita_chromium
def test_plantilla_real_contrato_y_pdf(tmp_path):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        navegador = p.chromium.launch(headless=True)
        pagina = navegador.new_page()
        errores = []
        pagina.on("pageerror", lambda error: errores.append(str(error)))
        pagina.goto(PLANTILLA.resolve().as_uri(), wait_until="load")

        assert pagina.evaluate("() => window.neutronListo === true")
        assert pagina.evaluate(
            "() => window.neutronDuracion === "
            "PRESENTACION.diapositivas.reduce((s, d) => s + d.duracion, 0)"
        )

        def estado(t):
            return pagina.evaluate(
                """(t) => {
                    window.neutronSeek(t);
                    return Array.from(document.querySelectorAll('.diapositiva'))
                        .map(s => s.style.opacity + '|' + s.style.visibility).join(',');
                }""", t)

        primera = estado(3.0)
        estado(15.0)
        assert estado(3.0) == primera

        n = pagina.evaluate("() => document.querySelectorAll('.diapositiva').length")
        navegador.close()

    assert errores == []

    salida = tmp_path / "salida.pdf"
    resultado = presentaciones.a_pdf(PLANTILLA, salida)
    assert resultado["ok"] is True
    assert resultado["paginas"] == n
    assert salida.is_file()
