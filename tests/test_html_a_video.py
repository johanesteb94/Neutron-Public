"""Pruebas de puente/html_a_video.py: Playwright y FFmpeg se simulan; solo una prueba usa los reales."""

from pathlib import Path

import pytest

from puente import html_a_video


class PaginaFalsa:
    """Registra evaluate/screenshot y devuelve la duración que le digan."""

    def __init__(self, duracion=1.0, listo=False):
        self.duracion = duracion
        self.listo = listo
        self.evals = []   # (expresion, args)
        self.shots = []   # rutas de las capturas

    def route(self, patron, handler):
        pass

    def goto(self, url, wait_until="load"):
        self.url = url

    def evaluate(self, expresion, *args):
        self.evals.append((expresion, args))
        if "neutronDuracion" in expresion and "typeof" not in expresion and "===" not in expresion:
            return self.duracion
        if "typeof window.neutronListo" in expresion:
            return "boolean" if self.listo else "undefined"
        if "neutronListo ===" in expresion:
            return self.listo
        return None

    def screenshot(self, path=None, **kwargs):
        self.shots.append(path)


class ContextoFalso:
    def __init__(self, pagina):
        self.pagina = pagina

    def new_page(self):
        return self.pagina


class NavegadorFalso:
    def __init__(self, pagina):
        self.pagina = pagina

    def new_context(self, viewport=None, device_scale_factor=None):
        return ContextoFalso(self.pagina)

    def close(self):
        pass


class ChromiumFalso:
    def __init__(self, pagina):
        self.pagina = pagina

    def launch(self, headless=True):
        return NavegadorFalso(self.pagina)


class PlaywrightFalso:
    """Imita lo que devuelve sync_playwright().start(): .chromium.launch(...) y .stop()."""

    def __init__(self, pagina):
        self.chromium = ChromiumFalso(pagina)
        self.detenido = False

    def stop(self):
        self.detenido = True


def _lanzar(pagina):
    return lambda: PlaywrightFalso(pagina)


def test_capturar_llama_seek_y_guarda_los_cuadros(tmp_path):
    html = tmp_path / "anim.html"
    html.write_text("<html><body></body></html>", encoding="utf-8")
    pagina = PaginaFalsa(duracion=1.0)

    resultado = html_a_video.capturar(html, tmp_path / "cuadros", fps=10, lanzar=_lanzar(pagina))

    assert resultado["ok"] is True
    assert resultado["cuadros"] == 10
    assert resultado["duracion"] == 1.0
    assert [Path(p).name for p in pagina.shots] == [f"f_{i:04d}.png" for i in range(1, 11)]
    tiempos = [args[0] for expresion, args in pagina.evals if "neutronSeek" in expresion]
    assert tiempos == [i / 10 for i in range(10)]


def test_capturar_sin_contrato_lanza_valueerror(tmp_path):
    html = tmp_path / "anim.html"
    html.write_text("<html><body></body></html>", encoding="utf-8")
    pagina = PaginaFalsa(duracion=None)

    with pytest.raises(ValueError, match="contrato"):
        html_a_video.capturar(html, tmp_path / "cuadros", fps=10, lanzar=_lanzar(pagina))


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
def test_captura_real_dos_cuadros_distintos(tmp_path):
    html = tmp_path / "anim.html"
    html.write_text(
        """<!doctype html><html><body>
        <canvas id="c" width="270" height="480"></canvas>
        <script>
        window.neutronDuracion = 0.5;
        window.neutronSeek = function (t) {
          var ctx = document.getElementById('c').getContext('2d');
          ctx.fillStyle = t < 0.25 ? 'red' : 'blue';
          ctx.fillRect(0, 0, 270, 480);
        };
        </script>
        </body></html>""",
        encoding="utf-8",
    )
    carpeta = tmp_path / "cuadros"

    resultado = html_a_video.capturar(html, carpeta, fps=4, ancho=270, alto=480)

    assert resultado["ok"] is True
    assert resultado["cuadros"] == 2
    pngs = sorted(carpeta.glob("f_*.png"))
    assert len(pngs) == 2
    assert pngs[0].read_bytes() != pngs[1].read_bytes()


def test_argv_final_con_voz_musica_y_srt(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    voz = tmp_path / "voz.wav"
    voz.write_bytes(b"x")
    musica = tmp_path / "mus.mp3"
    musica.write_bytes(b"x")
    srt = tmp_path / "sub.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\nhola\n", encoding="utf-8")

    argv = html_a_video.argv_final(video, tmp_path / "salida.mp4", voz=voz, musica=musica, srt=srt,
                                   duracion=10.0)

    texto = " ".join(argv)
    assert "sidechaincompress" in texto
    assert "amix" in texto
    assert "asplit" in texto
    assert "subtitles=" in texto
    assert html_a_video._ruta_filtro(srt.resolve()) in texto
    assert "-movflags" in argv and "+faststart" in argv


def test_ruta_filtro_escapa_barra_y_dos_puntos():
    assert html_a_video._ruta_filtro(r"C:\a\b.srt") == "C\\:/a/b.srt"


def test_argv_final_rechaza_volumen_y_salida(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    with pytest.raises(ValueError):
        html_a_video.argv_final(video, tmp_path / "o.mp4", volumen_musica=2)
    with pytest.raises(ValueError):
        html_a_video.argv_final(video, tmp_path / "o.avi")


def test_armar_une_y_luego_arma_el_final(tmp_path):
    html = tmp_path / "anim.html"
    html.write_text("<html><body></body></html>", encoding="utf-8")
    pagina = PaginaFalsa(duracion=1.0)
    llamadas = []

    class Proceso:
        returncode = 0
        stdout = ""
        stderr = ""

    def correr(argv, **opciones):
        llamadas.append(list(argv))
        return Proceso()

    resultado = html_a_video.armar(
        html, tmp_path / "salida.mp4", fps=10,
        lanzar=_lanzar(pagina), correr=correr, carpeta_trabajo=tmp_path / "trabajo",
    )

    assert resultado["ok"] is True
    assert len(llamadas) == 2
    assert "f_%04d.png" in " ".join(llamadas[0])
    assert "libx264" in llamadas[1] and "-movflags" in llamadas[1]


class _ChromiumSinDescargar:
    """Como Playwright en la app instalada: el Chromium propio no está; Edge (channel=msedge) sí."""

    def __init__(self):
        self.llamadas = []

    def launch(self, headless=True, channel=None):
        self.llamadas.append(channel)
        if channel is None:
            raise RuntimeError("BrowserType.launch: Executable doesn't exist at C:/x/chrome-headless-shell.exe")
        return "edge"


def test_abrir_navegador_usa_edge_si_falta_chromium():
    p = type("P", (), {})()
    p.chromium = _ChromiumSinDescargar()
    assert html_a_video.abrir_navegador(p) == "edge"
    assert p.chromium.llamadas == [None, "msedge"]


def test_abrir_navegador_no_tapa_otros_errores():
    class Roto:
        def launch(self, headless=True, channel=None):
            raise RuntimeError("otro fallo")
    p = type("P", (), {})()
    p.chromium = Roto()
    with pytest.raises(RuntimeError, match="otro fallo"):
        html_a_video.abrir_navegador(p)
