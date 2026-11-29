"""Pruebas de la página del modo simple: sirve las tres pantallas y no deja pasar
nada externo, ningún alert() ni las palabras técnicas que el modo simple traduce."""

import re

from fastapi.testclient import TestClient

from puente import panel

# Palabras que jamás deben aparecer en el texto visible (Anexo A del diseño).
PROHIBIDAS = ["worktree", "rama", "commit", "diff", "git", "venv", "seguro"]


def _pagina() -> str:
    return TestClient(panel.app).get("/simple").text


def _texto_visible(html: str) -> str:
    """Quita el contenido de <script> y <style> y después todas las etiquetas."""
    html = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.IGNORECASE)
    html = re.sub(r"<style[\s\S]*?</style>", " ", html, flags=re.IGNORECASE)
    return re.sub(r"<[^>]+>", " ", html)


def test_simple_sirve_las_tres_pantallas():
    c = TestClient(panel.app)
    r = c.get("/simple")
    assert r.status_code == 200
    assert "no-store" in r.headers.get("cache-control", "")
    html = r.text
    for pantalla in ("crear", "construyendo", "probar"):
        assert f'id="{pantalla}"' in html
    visible = _texto_visible(html)
    assert "Mis proyectos" in visible
    assert "El plan, en frases normales" in visible
    assert "¿Te sirve?" in visible


def test_simple_sin_urls_externas_ni_alert():
    html = _pagina()
    assert "http://" not in html
    assert "https://" not in html
    assert "alert(" not in html


def test_simple_sin_palabras_prohibidas_en_lo_visible():
    visible = _texto_visible(_pagina())
    for palabra in PROHIBIDAS:
        assert not re.search(rf"\b{re.escape(palabra)}\b", visible, re.IGNORECASE), palabra
