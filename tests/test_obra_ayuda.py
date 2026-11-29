"""Obra «Ayuda y revisor» (obras/ayuda-y-revisor/CONTRATO.md): las pruebas de los segmentos A y C.
El segmento B prueba lo suyo en tests/test_revisor_web.py."""

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def test_simple_tiene_ayuda_de_tres_pasos():
    texto = (RAIZ / "puente" / "panel" / "simple.html").read_text(encoding="utf-8")
    assert 'id="ayudaSimple"' in texto
    for paso in ("Crear", "Construyendo", "Probar"):
        assert paso in texto
    assert "/#ayuda" in texto, "debe enlazar la ayuda completa del panel"


def test_plantilla_de_obra_y_su_guia():
    plantilla = (RAIZ / "obras" / "PLANTILLA_CONTRATO.md").read_text(encoding="utf-8")
    for seccion in ("Segmentos", "Interfaz común", "Criterios", "Resumen de la obra", "VERIFICACIÓN"):
        assert seccion in plantilla, seccion
    guia = (RAIZ / "obras" / "README.md").read_text(encoding="utf-8")
    assert "PLANTILLA_CONTRATO.md" in guia and "modo-dia" in guia
