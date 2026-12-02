"""El sistema visual del panel (tablero #152, boceto borradores/sistema_neutron.html aprobado el 2026-12-01).

Vigila lo que lo desordenaba: colores sueltos por página, emojis como rótulo de títulos y botones, botones sin
nombre y una paleta distinta en cada página. Si una prueba falla, no se arregla la prueba: se usa el sistema.
"""

import re
from pathlib import Path

PANEL = Path(__file__).resolve().parent.parent / "puente" / "panel"
DOCE = ["fondo", "superficie", "superficie-2", "texto", "texto-suave", "borde", "acento", "sobre-acento", "ok",
        "aviso", "error", "foco"]
EMOJI = "[☀-➿⬀-⯿\U0001F000-\U0001FAFF]"
PAGINAS = ["plantilla", "simple", "estudio", "mirar", "oficina"]


def _leer(nombre: str) -> str:
    return (PANEL / f"{nombre}.html").read_text(encoding="utf-8")


def _paleta(texto: str) -> set[tuple[str, str]]:
    return {(k, v.lower()) for k, v in re.findall(r"--(" + "|".join(map(re.escape, DOCE)) + r"):(#[0-9a-fA-F]{6})\b", texto)}


def test_el_panel_define_los_doce_colores_en_cada_tema():
    estilos = _leer("estilos")
    bloques = re.findall(r":root(?:\[data-tema=\"dia\"\])?\{\s*(--fondo:[^}]*)\}", estilos)
    assert len(bloques) >= 2, "faltan los bloques de noche y de día"
    for bloque in bloques:
        nombres = re.findall(r"--([a-z0-9-]+):#", bloque)
        assert sorted(nombres) == sorted(DOCE), f"un tema define {nombres}, no los 12"


def test_las_demas_paginas_usan_la_misma_paleta_que_el_panel():
    del_panel = _paleta(_leer("estilos"))
    for nombre in ["simple", "estudio", "mirar", "oficina"]:
        ajenos = _paleta(_leer(nombre)) - del_panel
        assert not ajenos, f"{nombre}.html usa colores fuera del sistema: {sorted(ajenos)}"


def test_ni_titulos_ni_botones_empiezan_con_un_emoji():
    patron = re.compile(r"<(h[1234]|button|summary)\b[^>]*>\s*" + EMOJI)
    for nombre in ["plantilla", "simple", "estudio", "mirar"]:
        hallados = [m.group(0)[-40:] for m in patron.finditer(_leer(nombre))]
        assert not hallados, f"{nombre}.html: {hallados[:3]}"


def test_ningun_boton_queda_sin_nombre():
    vacio = re.compile(r"<button(?![^>]*aria-label)[^>]*>\s*</button>")
    for nombre in PAGINAS:
        assert not vacio.findall(_leer(nombre)), f"{nombre}.html tiene un botón vacío sin aria-label"


def test_primeros_pasos_existe_y_explica_las_llaves():
    plantilla = _leer("plantilla")
    assert 'data-tab="primeros"' in plantilla and 'id="primeros"' in plantilla
    assert "primeros:[" in plantilla, "falta su título en «titulos»"
    for frase in ("Agregar una IA con su llave", "la IA nunca la ve", "Otro servicio compatible", "/api/llaves"):
        assert frase in plantilla


def test_los_errores_crudos_se_explican_en_palabras():
    plantilla = _leer("plantilla")
    assert "function explicarError" in plantilla and 'id="labExplica"' in plantilla
    assert "\x08" not in plantilla, "una expresión regular perdió su barra invertida"
