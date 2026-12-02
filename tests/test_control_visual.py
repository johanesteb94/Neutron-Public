"""Control visual: lo que se ve mal en un video, medido antes de renderizar."""

import pytest

from puente import control_visual as cv


def _el(texto="Hola", x=200, y=600, ancho=400, alto=100, letra=96, **otros):
    base = {"texto": texto, "palabras": len(texto.split()), "x": x, "y": y, "ancho": ancho, "alto": alto,
            "letra": letra, "color": "rgb(255, 255, 255)", "fondo": {"color": "rgb(0, 0, 0)"}, "opacidad": 1,
            "desborda": False, "subtitulo": False}
    base.update(otros)
    return base


def _tipos(hallazgos):
    return {h["tipo"] for h in hallazgos}


def test_zona_segura_vertical_y_horizontal():
    assert cv.zona_segura(1080, 1920) == {"izq": 65, "der": 65, "arriba": 230, "abajo": 346}
    assert cv.zona_segura(1920, 1080) == {"izq": 54, "der": 54, "arriba": 54, "abajo": 54}


def test_un_texto_bien_puesto_no_tiene_hallazgos():
    assert cv.evaluar([_el()], 1080, 1920) == []


def test_fuera_de_cuadro_y_fuera_de_zona_segura():
    h = cv.evaluar([_el(x=900, ancho=400)], 1080, 1920)
    assert "fuera_de_cuadro" in _tipos(h)
    h = cv.evaluar([_el(y=100)], 1080, 1920)
    assert _tipos(h) == {"zona_segura"} and "arriba" in h[0]["detalle"]


def test_el_subtitulo_puede_ir_en_la_franja_de_abajo():
    assert cv.evaluar([_el(y=1700, subtitulo=True)], 1080, 1920) == []
    assert "zona_segura" in _tipos(cv.evaluar([_el(y=1700)], 1080, 1920))


def test_contraste_bajo_es_error():
    gris = _el(color="rgb(60, 60, 60)", letra=20)
    assert "contraste" in _tipos(cv.evaluar([gris], 1080, 1920))
    assert cv.contraste("rgb(255, 255, 255)", "rgb(0, 0, 0)") == 21.0
    assert cv.contraste("rgba(255, 255, 255, 0)", "rgb(0, 0, 0)") == 1.0
    assert cv.contraste("no es color", "rgb(0,0,0)") is None


def test_dos_textos_que_se_pisan_pero_no_dos_renglones_juntos():
    a, b = _el("Uno", y=600, alto=100), _el("Dos", y=620, alto=100)
    assert "se_pisan" in _tipos(cv.evaluar([a, b], 1080, 1920))
    # Dos renglones de un titular con interlineado 0,9: las cajas se tocan 10 px, las letras no.
    r1, r2 = _el("Tú pides,", y=600, alto=110), _el("yo reparto", y=700, alto=110)
    assert "se_pisan" not in _tipos(cv.evaluar([r1, r2], 1080, 1920))


def test_demasiado_texto_niveles_y_rotulos():
    h = cv.evaluar([_el("una frase grande con muchas palabras de más", ancho=800)], 1080, 1920)
    assert "palabras" in _tipos(h)
    h = cv.evaluar([_el("A", y=300, letra=120), _el("B", y=600, letra=60), _el("C", y=900, letra=32),
                    _el("D", y=1200, letra=20)], 1080, 1920)
    assert "niveles" in _tipos(h)
    assert "rotulo_ppt" in _tipos(cv.evaluar([_el("03", letra=28)], 1080, 1920))


def test_desborde_es_error():
    assert "desborde" in _tipos(cv.evaluar([_el(desborda=True)], 1080, 1920))


def test_agrupar_une_el_mismo_problema_en_varios_instantes():
    h = cv.evaluar([_el(y=100)], 1080, 1920, t=1.0) + cv.evaluar([_el(y=100)], 1080, 1920, t=1.5)
    g = cv.agrupar(h)
    assert len(g) == 1 and g[0]["desde"] == 1.0 and g[0]["hasta"] == 1.5 and g[0]["veces"] == 2


def test_revisar_fuente_detecta_lo_que_rompe_el_contrato():
    bueno = "<script>window.neutronDuracion=3;window.neutronSeek=function(t){}</script>"
    assert cv.revisar_fuente(bueno) == []
    malo = bueno + "<style>@keyframes x{} .a{transition: all 1s}</style><script>setTimeout(f,1);Math.random()</script>"
    errores = " ".join(cv.revisar_fuente(malo))
    for palabra in ("@keyframes", "transition", "timers", "Math.random"):
        assert palabra in errores
    assert "contrato" in " ".join(cv.revisar_fuente("<p>hola</p>"))
    assert "internet" in " ".join(cv.revisar_fuente(bueno + '<link href="https://fonts.googleapis.com/x">'))
    assert cv.avisos_fuente("<section></section>" * 3)


def test_instantes():
    ts = cv.instantes(2.0, paso=0.5)
    assert ts[0] == 0.0 and ts[-1] == pytest.approx(2.0 - 1 / 30, abs=1e-3)
    assert len(cv.instantes(1000, paso=0.25, tope=400)) <= 402
    assert cv.instantes(0) == [0.0]


def test_revisar_con_el_navegador(tmp_path):
    pytest.importorskip("playwright.sync_api")
    pagina = tmp_path / "p.html"
    pagina.write_text("""<!doctype html><html><body style="margin:0;background:#000">
<h1 id="a" style="position:absolute;left:100px;top:700px;margin:0;font:700 96px Segoe UI;color:#fff">Hola</h1>
<script>window.neutronDuracion=1;window.neutronSeek=function(t){
document.getElementById('a').style.left=(100+t*1600)+'px'};</script></body></html>""", encoding="utf-8")
    try:
        r = cv.revisar(pagina, paso=0.5)
    except Exception as e:  # sin Chromium instalado en este equipo
        pytest.skip(f"sin navegador: {e}")
    assert r["instantes"] >= 2
    tipos = {g["tipo"] for g in r["errores"] if isinstance(g, dict)}
    assert "fuera_de_cuadro" in tipos  # en t=0,5 el texto se sale por la derecha
    assert "BIEN" not in cv.texto(r).split(":")[0]


def test_frase_encima_del_dibujo_y_con_su_velo(tmp_path):
    pytest.importorskip("playwright.sync_api")

    def pagina(velo: str) -> str:
        return f"""<!doctype html><html><body style="margin:0;background:#13305C">
<svg style="position:absolute;left:0;top:0" width="1080" height="1920"><path d="M100 330 L1000 330"
 stroke="#EAF2FF" stroke-width="3" fill="none"/></svg>{velo}
<h1 style="position:absolute;left:100px;top:260px;margin:0;font:700 132px Bahnschrift;color:#EAF2FF">Lo pruebo</h1>
<script>window.neutronDuracion=0.2;window.neutronSeek=function(t){{}};</script></body></html>"""

    sin, con = tmp_path / "sin.html", tmp_path / "con.html"
    sin.write_text(pagina(""), encoding="utf-8")
    con.write_text(pagina('<div style="position:absolute;left:0;right:0;top:0;height:640px;background:#13305C"></div>'),
                   encoding="utf-8")
    try:
        r_sin = cv.revisar(sin, paso=0.1)
    except Exception as e:  # sin Chromium instalado en este equipo
        pytest.skip(f"sin navegador: {e}")
    assert "sobre_dibujo" in {g["tipo"] for g in r_sin["avisos"] if isinstance(g, dict)}
    r_con = cv.revisar(con, paso=0.1)
    assert "sobre_dibujo" not in {g["tipo"] for g in r_con["avisos"] if isinstance(g, dict)}


def test_request_animation_frame_vale_solo_en_la_vista_previa_play():
    base = "window.neutronDuracion = 2; window.neutronSeek = function (t) {};"
    assert "requestAnimationFrame" in " ".join(cv.revisar_fuente(base + " requestAnimationFrame(f);"))
    con_play = base + " if (/[?&]play\b/.test(location.search)) { requestAnimationFrame(f); }"
    assert cv.revisar_fuente(con_play) == []
    otro_orden = base + ' if (window.location.search.indexOf("play") !== -1) { requestAnimationFrame(f); }'
    assert cv.revisar_fuente(otro_orden) == []
