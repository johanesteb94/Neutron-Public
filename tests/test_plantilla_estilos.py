"""Pruebas de la librería de dibujo determinista estilos.js (window.Estilos)."""

from pathlib import Path
import json
import urllib.parse

import pytest

RAIZ = Path(__file__).resolve().parent.parent
ESTILOS = RAIZ / "plantillas" / "estilos" / "estilos.js"

FUNCIONES = [
    "semilla",
    "trazoMano",
    "circuloMano",
    "flechaCurva",
    "progresoTrazo",
    "isoPunto",
    "isoCubo",
    "cota",
    "ruido",
    "sprite",
    "textoPixel",
    "anchoPixel",
    "tramado",
    "aSaltos",
    "cuadro",
    "hervor",
    "semitono",
    "bordeRasgado",
]

PROHIBIDOS = ["setTimeout", "setInterval", "requestAnimationFrame", "Math.random", "Date"]


def test_archivo_existe_y_no_usa_azar_ni_reloj():
    assert ESTILOS.is_file()
    contenido = ESTILOS.read_text(encoding="utf-8")
    for prohibido in PROHIBIDOS:
        assert prohibido not in contenido, "estilos.js contiene %r" % prohibido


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


@pytest.fixture(scope="module")
def navegador():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


@pytest.fixture
def evaluar(navegador, tmp_path):
    html = tmp_path / "estilos.html"
    html.write_text(
        '<!doctype html><meta charset="utf-8"><script src="%s"></script>'
        % ESTILOS.as_uri(),
        encoding="utf-8",
    )
    pagina = navegador.new_page()
    pagina.goto(html.as_uri())
    yield pagina.evaluate
    pagina.close()


necesita_chromium = pytest.mark.skipif(
    not _hay_playwright(), reason="Playwright o Chromium no están instalados"
)


@necesita_chromium
def test_expone_todas_las_funciones(evaluar):
    tipos = evaluar("() => %s.map(function (k) { return typeof Estilos[k]; })" % json.dumps(FUNCIONES))
    assert tipos == ["function"] * len(FUNCIONES)


@necesita_chromium
def test_trazo_mano_es_determinista(evaluar):
    d1 = evaluar("() => Estilos.trazoMano([[0,0],[100,0]], {semilla: 7})")
    d2 = evaluar("() => Estilos.trazoMano([[0,0],[100,0]], {semilla: 7})")
    d3 = evaluar("() => Estilos.trazoMano([[0,0],[100,0]], {semilla: 8})")

    assert d1 == d2
    assert d1 != d3
    assert d1.startswith("M0,0")


@necesita_chromium
def test_semilla_da_la_misma_secuencia_en_rango(evaluar):
    expr = (
        "() => { var g = Estilos.semilla(3); var a = [];"
        " for (var i = 0; i < 5; i++) { a.push(g()); } return a; }"
    )
    a = evaluar(expr)
    b = evaluar(expr)

    assert a == b
    assert len(a) == 5
    assert all(0 <= v < 1 for v in a)


@necesita_chromium
def test_progreso_trazo(evaluar):
    assert evaluar("() => Estilos.progresoTrazo(100, 0.25)") == (
        "stroke-dasharray:100;stroke-dashoffset:75"
    )
    assert evaluar("() => Estilos.progresoTrazo(100, 2)") == (
        "stroke-dasharray:100;stroke-dashoffset:0"
    )


@necesita_chromium
def test_isometrico(evaluar):
    px, py = evaluar("() => Estilos.isoPunto(1, 0, 0)")
    assert round(px, 2) == 0.87
    assert round(py, 2) == 0.5

    cubo = evaluar("() => Estilos.isoCubo(0, 0, 0, 1, 1, 1)")
    assert set(cubo.keys()) == {"arriba", "izquierda", "derecha"}
    for cara in ("arriba", "izquierda", "derecha"):
        pares = cubo[cara].split()
        assert len(pares) == 4, "%s no tiene 4 esquinas" % cara
        for par in pares:
            assert len(par.split(",")) == 2


@necesita_chromium
def test_cota_escapa_el_texto(evaluar):
    markup = evaluar("() => Estilos.cota(0, 0, 100, 0, %s)" % json.dumps("<b>&"))
    assert 'class="cota"' in markup
    assert "&lt;b&gt;&amp;" in markup
    assert "<b>" not in markup


@necesita_chromium
def test_ruido_es_svg_con_fe_turbulence(evaluar):
    valor = evaluar("() => Estilos.ruido(5)")
    assert valor.startswith('url("data:image/svg+xml,')

    decodificado = urllib.parse.unquote(valor)
    assert "feTurbulence" in decodificado
    assert 'seed="5"' in decodificado


@necesita_chromium
def test_trazos_y_flecha_devuelven_paths(evaluar):
    circulo = evaluar("() => Estilos.circuloMano(0, 0, 50)")
    assert circulo.startswith("M")
    assert "Z" not in circulo

    flecha = evaluar("() => Estilos.flechaCurva(0, 0, 100, 0)")
    assert flecha["cuerpo"].startswith("M0,0")
    assert "Q" in flecha["cuerpo"]
    assert flecha["punta"].count("M") == 2


@necesita_chromium
def test_sprite_junta_corridas_por_color_y_voltea(evaluar):
    g = evaluar("() => Estilos.sprite(['kk.', 'k.r'], {k: '#000', r: '#f00'}, {tam: 2})")
    assert g.count("<path") == 2 and 'shape-rendering="crispEdges"' in g
    assert 'd="M0,0h4v2h-4zM0,2h2v2h-2z"' in g and 'fill="#f00" d="M4,2h2v2h-2z"' in g
    espejo = evaluar("() => Estilos.sprite(['kk.'], {k: '#000'}, {tam: 2, espejo: true})")
    assert 'd="M2,0h4v2h-4z"' in espejo


@necesita_chromium
def test_texto_pixel_mide_escribe_y_quita_tildes(evaluar):
    assert evaluar("() => Estilos.anchoPixel('HOLA', {tam: 2})") == (4 * 6 - 1) * 2
    vacio = evaluar("() => Estilos.textoPixel('HOLA', {hasta: 0})")
    assert 'd=""' in vacio
    # La tilde se quita (Á dibuja la A) y la Ñ tiene su propio glifo.
    assert evaluar("() => Estilos.textoPixel('Á') === Estilos.textoPixel('A')") is True
    assert evaluar("() => Estilos.textoPixel('Ñ') !== Estilos.textoPixel('N')") is True
    assert "<b>" not in evaluar("() => Estilos.textoPixel('x', {color: '<b>'})")


@necesita_chromium
def test_tramado_bayer(evaluar):
    medio = urllib.parse.unquote(evaluar("() => Estilos.tramado(0.5, '#000', '#fff', {tam: 1})"))
    assert medio.count("h1v1h-1z") == 8          # la mitad de las 16 celdas
    nada = urllib.parse.unquote(evaluar("() => Estilos.tramado(0, '#000', '#fff')"))
    assert "<path" not in nada


@necesita_chromium
def test_tiempo_a_saltos_y_hervor_deterministas(evaluar):
    assert evaluar("() => Estilos.aSaltos(0.99, 12)") == 11 / 12
    assert evaluar("() => [Estilos.cuadro(1.0, 4, 3), Estilos.cuadro(9, 4, 3, {bucle: false})]") == [1, 2]
    a, b, c = evaluar("() => [Estilos.hervor(1, 0.10), Estilos.hervor(1, 0.12), Estilos.hervor(1, 0.30)]")
    assert a == b and a != c and all(abs(v) <= 2 for v in a + c)


@necesita_chromium
def test_semitono_y_borde_rasgado(evaluar):
    s = evaluar("() => Estilos.semitono(0.5, '#f0f', {paso: 10, angulo: 30})")
    assert s["tamano"] == "10px 10px" and s["giro"] == "rotate(30deg)" and "circle" in urllib.parse.unquote(s["imagen"])
    d = evaluar("() => Estilos.bordeRasgado(0, 0, 100, 50, {semilla: 3})")
    assert d.startswith("M0,0") and d.endswith("Z")
    assert d == evaluar("() => Estilos.bordeRasgado(0, 0, 100, 50, {semilla: 3})")
