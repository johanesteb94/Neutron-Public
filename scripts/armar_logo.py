"""Arma puente/panel/neutron.ico desde el logo maestro (SVG), con Edge y sin dependencias nuevas.

  .venv\\Scripts\\python.exe scripts\\armar_logo.py

Edge (Playwright, como html_a_video) dibuja el SVG en cada tamaño con fondo transparente; el .ico es un índice con
PNG adentro (Windows Vista en adelante lo lee así en todos los tamaños). El logo es el átomo de línea fina en un cuadro
oscuro (variante C de Gemini, 2026-12-06); cada tamaño chico tiene su propio dibujo, ajustado al píxel: 32 px,
24 px (también para 20) y 16 px con dos órbitas (tres se empastaban); de 40 a 64 px el maestro y desde 128 el
grande, de línea fina.
"""

import struct
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PANEL = RAIZ / "puente" / "panel"
TAMANOS = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def dibujo(lado: int) -> Path:
    """El SVG para cada tamaño del ícono."""
    if lado <= 16:
        return PANEL / "neutron-logo-chico.svg"
    if lado <= 24:
        return PANEL / "neutron-logo-24.svg"
    if lado <= 32:
        return PANEL / "neutron-logo-32.svg"
    if lado <= 64:
        return PANEL / "neutron-logo.svg"
    return PANEL / "neutron-logo-grande.svg"   # línea fina de verdad: el de 64 escalado se veía grueso


def png(navegador, svg: Path, lado: int) -> bytes:
    pagina = navegador.new_page(viewport={"width": lado, "height": lado}, device_scale_factor=1)
    cuerpo = svg.read_text(encoding="utf-8").replace("<svg ", f'<svg width="{lado}" height="{lado}" ', 1)
    pagina.set_content(f"<html><body style='margin:0;background:transparent'>{cuerpo}</body></html>")
    datos = pagina.screenshot(omit_background=True, clip={"x": 0, "y": 0, "width": lado, "height": lado})
    pagina.close()
    return datos


def ico(imagenes: list[tuple[int, bytes]]) -> bytes:
    """ICONDIR + una ICONDIRENTRY por tamaño + los PNG (el ancho y alto 256 se escriben 0, como pide el formato)."""
    cabecera = struct.pack("<HHH", 0, 1, len(imagenes))
    desplazamiento = 6 + 16 * len(imagenes)
    entradas, datos = b"", b""
    for lado, contenido in imagenes:
        medida = 0 if lado >= 256 else lado
        entradas += struct.pack("<BBBBHHII", medida, medida, 0, 0, 1, 32, len(contenido), desplazamiento)
        desplazamiento += len(contenido)
        datos += contenido
    return cabecera + entradas + datos


def main() -> int:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        navegador = p.chromium.launch(channel="msedge", headless=True)
        imagenes = [(lado, png(navegador, dibujo(lado), lado)) for lado in TAMANOS]
        (PANEL / "neutron-256.png").write_bytes(imagenes[-1][1])
        navegador.close()
    (PANEL / "neutron.ico").write_bytes(ico(imagenes))
    print(f"puente/panel/neutron.ico listo: {', '.join(str(l) for l, _ in imagenes)} px")
    return 0


if __name__ == "__main__":
    sys.exit(main())
