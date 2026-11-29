"""Obra piloto «modo día» (obras/modo-dia/CONTRATO.md): un solo juego de tokens de color, en noche y en día.

Cada segmento corre solo la prueba de su archivo: pytest tests/test_tema.py -k <segmento>.
"""

import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent

# Los tokens BASE (skill diseno, 2026-11-17): cada uno con su valor en noche y en día. Los demás nombres del contrato
# (DERIVADOS) existen, pero se calculan una sola vez a partir de los base (color-mix o var()): así un tema son 12
# decisiones y no 44. simple.html todavía los define todos en cada tema, y también cumple.
TOKENS = {"--fondo", "--superficie", "--superficie-2", "--borde", "--texto", "--texto-suave",
          "--acento", "--sobre-acento", "--ok", "--aviso", "--error", "--sombra"}
DERIVADOS = {"--fondo-luz", "--acento-fuerte", "--ok-fondo", "--aviso-fondo", "--error-fondo", "--info"}

# Un bloque de tokens: «:root{…}», «:root[data-tema="dia"]{…}», «:root:not(...)…{…}».
BLOQUE = re.compile(r':root(?:\[[^\]]*\]|:not\([^)]*\))*\s*\{[^{}]*\}')
# Una declaración CSS con un color fijo (hex o rgb/rgba con números).
COLOR_FIJO = re.compile(r'[a-z-]+\s*:\s*[^;{}"\'<>]*?(#[0-9a-fA-F]{3,8}\b|rgba?\(\s*\d)')


def _texto(segmento: str) -> str:
    if segmento == "armar":
        fuente = (RAIZ / "scripts" / "armar_panel.py").read_text(encoding="utf-8")
        return re.search(r'EXTRA = """(.*?)"""', fuente, re.S).group(1)
    ruta = {"panel": "puente/panel/estilos.html", "simple": "puente/panel/simple.html",
            "plantilla": "puente/panel/plantilla.html"}[segmento]
    return (RAIZ / ruta).read_text(encoding="utf-8")


def _definidos(bloque: str) -> set[str]:
    return set(re.findall(r'(--[a-z0-9-]+)\s*:', bloque))


@pytest.mark.parametrize("segmento", ["panel", "armar", "simple", "plantilla"])
def test_sin_colores_fijos_fuera_de_los_tokens(segmento):
    resto = BLOQUE.sub("", _texto(segmento))
    fijos = [m.group(0)[:80] for m in COLOR_FIJO.finditer(resto)]
    assert not fijos, f"{len(fijos)} colores fijos fuera de los tokens, p. ej.: {fijos[:5]}"


@pytest.mark.parametrize("segmento", ["panel", "simple"])
def test_tokens_en_noche_y_en_dia(segmento):
    texto = _texto(segmento)
    noche = dia = None
    for m in BLOQUE.finditer(texto):
        cabeza = m.group(0).split("{", 1)[0]
        if cabeza.strip() == ":root":
            noche = (noche or set()) | _definidos(m.group(0))
        elif 'data-tema="dia"' in cabeza:
            dia = (dia or set()) | _definidos(m.group(0))
    assert noche and dia, "faltan el bloque :root (noche) o el de :root[data-tema=\"dia\"]"
    assert TOKENS <= noche, f"faltan en noche: {sorted(TOKENS - noche)}"
    assert TOKENS <= dia, f"faltan en día: {sorted(TOKENS - dia)}"
    assert DERIVADOS <= noche, f"faltan (derivados o por tema): {sorted(DERIVADOS - noche)}"
    if segmento == "panel":   # el panel ya va con pocos tokens por tema (skill diseno: como mucho 12 + foco + sombra)
        assert len(dia) <= 14, f"el tema de día define {len(dia)} colores propios: {sorted(dia)}"
    # Lo que cambia de un tema a otro está en los dos; los alias (--bg:var(--fondo)) solo hacen falta en noche.
    assert dia <= noche, f"en día pero no en noche: {sorted(dia - noche)}"
    assert "prefers-color-scheme: light" in texto.replace("prefers-color-scheme:light", "prefers-color-scheme: light"), \
        "«Automático» debe seguir a Windows"


@pytest.mark.parametrize("segmento", ["plantilla", "simple"])
def test_selector_de_tema(segmento):
    texto = _texto(segmento)
    assert re.search(r'<html[^>]*data-tema="auto"', texto)
    for valor in ("auto", "dia", "noche"):
        assert f'data-elegir-tema="{valor}"' in texto
    assert "neutron.tema" in texto


def test_plantilla_tiene_la_ayuda():
    texto = _texto("plantilla")
    assert 'data-tab="ayuda"' in texto and 'id="ayuda"' in texto
    for paso in ("Pide", "Mira cómo avanza", "Pruébalo", "Tráelo"):
        assert paso in texto
    assert "¿Qué hago si" in texto and "neutron.saludo" in texto
