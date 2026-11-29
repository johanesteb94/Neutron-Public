"""Presentaciones HTML a PDF y video.

Una presentación es un HTML autocontenido que define `const PRESENTACION = {titulo, tema,
diapositivas: [...]}` y cumple el contrato de animación de `puente/html_a_video.py`
(`window.neutronDuracion`, `window.neutronSeek`, `window.neutronListo`). Aquí se exporta a
PDF (una diapositiva por página de 1920×1080) y a video MP4 apaisado de 1920×1080.

`a_video` no usa `html_a_video.armar` porque ese no recibe tamaño (captura siempre a 1080×1920
vertical): llama a `html_a_video.capturar` con `ancho=1920, alto=1080` y reutiliza
`argv_video`/`argv_final` para unir los cuadros y poner el sonido, sin tocar html_a_video.py.
"""

import re
import subprocess
import tempfile
import time
from pathlib import Path

from . import html_a_video
from .video_local import argv_video


def _lanzar_por_defecto():
    """Se pide aquí (y no arriba) para poder importar el módulo sin Playwright instalado."""
    from playwright.sync_api import sync_playwright

    return sync_playwright().start()


def _contar_paginas(datos: bytes) -> int:
    """Cuenta las páginas de un PDF contando los objetos /Type /Page (excluye /Type /Pages)."""
    return len(re.findall(rb"/Type\s*/Page\b", datos))


def a_pdf(html, salida, lanzar=None) -> dict:
    """Exporta la presentación a PDF: una diapositiva por página de 1920×1080, fondo incluido.

    `lanzar` es inyectable para las pruebas. La red se bloquea como en html_a_video: la plantilla
    tiene que ser autocontenida. Devuelve {"ok", "salida", "paginas", "segundos", "error"}."""
    salida = Path(salida)
    inicio = time.monotonic()
    resultado = {"ok": False, "salida": str(salida), "paginas": 0, "segundos": 0.0, "error": ""}
    if lanzar is None:
        lanzar = _lanzar_por_defecto
    p = navegador = None
    try:
        html = Path(html)
        if not html.is_file():
            raise ValueError(f"no existe el html: {html}")
        if html.suffix.lower() != ".html":
            raise ValueError(f"el html tiene que terminar en .html: {html}")
        p = lanzar()
        navegador = html_a_video.abrir_navegador(p)
        contexto = navegador.new_context(viewport={"width": 1920, "height": 1080})
        pagina = contexto.new_page()
        pagina.route("**/*", html_a_video._bloquear_red)
        pagina.goto(html.resolve().as_uri(), wait_until="load")
        pagina.pdf(path=str(salida), width="1920px", height="1080px", print_background=True,
                   margin={"top": "0", "right": "0", "bottom": "0", "left": "0"})
    except ValueError as error:
        resultado["error"] = str(error)
    except Exception as error:
        resultado["error"] = f"{type(error).__name__}: {error}"
    finally:
        if navegador is not None:
            try:
                navegador.close()
            except Exception:
                pass
        if p is not None:
            try:
                p.stop()
            except Exception:
                pass
    if salida.is_file():
        resultado["paginas"] = _contar_paginas(salida.read_bytes())
        resultado["ok"] = True
    elif not resultado["error"]:
        resultado["error"] = "no se generó el PDF"
    resultado["segundos"] = round(time.monotonic() - inicio, 3)
    return resultado


def a_video(html, salida, fps=30, voz=None, musica=None, srt=None, carpeta_trabajo=None,
            correr=subprocess.run, lanzar=None, avance=None) -> dict:
    """Exporta la presentación a MP4 apaisado de 1920×1080.

    Captura los cuadros con `html_a_video.capturar` (ancho=1920, alto=1080) y los une y sonoriza
    reutilizando `argv_video`/`argv_final`. Devuelve {"ok", "salida", "duracion", "segundos",
    "error"}. `correr`, `lanzar` y `avance` son inyectables para las pruebas."""
    salida = Path(salida)
    resultado = {"ok": False, "salida": str(salida), "duracion": None, "segundos": 0.0, "error": ""}
    inicio = time.monotonic()
    temporal = None
    try:
        html = Path(html)
        if not html.is_file():
            raise ValueError(f"no existe el html: {html}")
        if html.suffix.lower() != ".html":
            raise ValueError(f"el html tiene que terminar en .html: {html}")
        if carpeta_trabajo is None:
            temporal = tempfile.TemporaryDirectory(prefix="neutron_presentaciones_")
            carpeta = Path(temporal.name)
        else:
            carpeta = Path(carpeta_trabajo)
        carpeta.mkdir(parents=True, exist_ok=True)

        cuadros = carpeta / "cuadros"
        capturado = html_a_video.capturar(html, cuadros, fps=fps, ancho=1920, alto=1080,
                                          lanzar=lanzar, avance=avance)
        resultado["duracion"] = capturado["duracion"]

        mudo = carpeta / "mudo.mp4"
        if not html_a_video._correr_ffmpeg(argv_video(cuadros, mudo, fps), correr):
            resultado["error"] = "no se pudo unir los cuadros en un video"
            return resultado
        final = html_a_video.argv_final(mudo, salida, voz=voz, musica=musica, srt=srt, tamano_subtitulos=11,
                                        duracion=capturado["duracion"])
        if not html_a_video._correr_ffmpeg(final, correr):
            resultado["error"] = "no se pudo armar el video final"
            return resultado
        resultado["ok"] = True
    except ValueError as error:
        resultado["error"] = str(error)
    except Exception as error:
        resultado["error"] = f"{type(error).__name__}: {error}"
    finally:
        if temporal is not None:
            temporal.cleanup()
    resultado["segundos"] = round(time.monotonic() - inicio, 3)
    return resultado
