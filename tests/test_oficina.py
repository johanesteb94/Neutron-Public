"""La oficinita (tablero #109): el panel la sirve, va en Resumen y no carga nada de fuera."""

import re
from pathlib import Path

from fastapi.testclient import TestClient

from puente import panel

RAIZ = Path(__file__).resolve().parent.parent


def test_el_panel_sirve_la_oficina_sin_nada_externo():
    r = TestClient(panel.app).get("/oficina")
    assert r.status_code == 200 and "no-store" in r.headers.get("cache-control", "")
    html = r.text
    assert "<canvas" in html and "/api/agentes" in html
    # Neutron funciona sin internet y la skill diseno lo exige: ni CDN, ni fuentes, ni imágenes de fuera.
    assert not re.search(r"""(src|href)\s*=\s*["']https?://""", html)
    assert "@import" not in html and "fonts.googleapis" not in html


def test_resumen_trae_la_oficina_con_ver_en_grande():
    indice = (RAIZ / "puente" / "panel" / "index.html").read_text(encoding="utf-8")
    assert 'src="/oficina?incrustada=1"' in indice and 'id="oficinaGrande"' in indice
    assert ".oficina-card.grande" in indice          # armar_panel.py puso sus estilos


def test_el_exe_lleva_la_oficina():
    spec = (RAIZ / "scripts" / "neutron.spec").read_text(encoding="utf-8")
    assert '"oficina.html"' in spec


def test_respeta_menos_movimiento_y_usa_el_estado_activo():
    html = (RAIZ / "puente" / "panel" / "oficina.html").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in html
    assert '"activo" in a' in html              # «trabajando» = activo en los últimos minutos (agentes.py)


def test_la_oficina_se_mueve_con_los_llamados_reales():
    """Tablero #113: la oficina lee la bitácora de llamados (con X-Orq) y muestra quién llamó a quién."""
    html = (RAIZ / "puente" / "panel" / "oficina.html").read_text(encoding="utf-8")
    assert '"/api/llamados?limite=30", {headers: {"X-Orq": "1"}' in html
    assert 'id="llamados"' in html and 'id="ticker"' in html          # la tira y la línea sobre el dibujo
    assert '"convocar"' in html                                        # el que llama camina al escritorio del llamado
    assert "hayTrabajo()" in html                                      # con trabajo real, el ocio se queda quieto


def test_los_que_no_tienen_escritorio_salen_en_la_pantalla():
    """Ollama y NVIDIA sueltos, o una IA nueva, van a la pantalla de la sala de juntas; el Consejo se reúne en la mesa."""
    html = (RAIZ / "puente" / "panel" / "oficina.html").read_text(encoding="utf-8")
    assert '"Ollama": "OLLAMA"' in html and '"Consejo de IAs": "CONSEJO"' in html
    assert "function irAPantalla" in html and "function reunirConsejo" in html
