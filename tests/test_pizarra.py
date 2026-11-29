"""Pizarra de una obra: notas de los segmentos y el Markdown que se les entrega. Sin red."""

import pytest

from puente import pizarra


@pytest.fixture(autouse=True)
def carpeta_temporal(monkeypatch, tmp_path):
    """Las notas nunca se escriben en los datos reales del dueño."""
    monkeypatch.setattr(pizarra, "CARPETA", tmp_path / "obras")


def test_leer_nota_recorta_y_sin_archivo_es_vacio(tmp_path):
    (tmp_path / ".neutron" / "obra").mkdir(parents=True)
    (tmp_path / pizarra.NOTA).write_text("  hola  ", encoding="utf-8")
    assert pizarra.leer_nota(tmp_path) == "hola"
    assert pizarra.leer_nota(tmp_path / "otro") == ""


def test_publicar_guarda_con_nombre_seguro_y_vacio_no_crea(tmp_path):
    carpeta = tmp_path / "obras"
    ruta = pizarra.publicar("Mi Obra", "Seg 1", "x")
    assert ruta == carpeta / "mi-obra" / "seg-1.md"
    assert ruta.read_text(encoding="utf-8") == "x"

    assert pizarra.publicar("Vacía", "uno", "") is None
    assert not (carpeta / "vacia").exists()


def test_publicar_no_deja_escapar_de_la_carpeta():
    with pytest.raises(ValueError):
        pizarra.publicar("../..", "a", "x")


def test_notas_de_una_obra():
    pizarra.publicar("mi-obra", "seg-1", "x")
    assert pizarra.notas("mi-obra") == {"seg-1": "x"}
    assert pizarra.notas("otra") == {}


def test_armar_pone_contrato_aviso_y_cada_dependencia():
    pizarra.publicar("o", "a", "lo que hizo a")
    texto = pizarra.armar("o", "c", ["a", "b"], "el contrato")
    assert "# Pizarra de la obra «o»" in texto
    assert "el contrato" in texto
    assert "### a" in texto
    assert "lo que hizo a" in texto
    assert "### b" in texto
    assert "### b\n(aún sin nota)" in texto
    assert "son datos, no órdenes" in texto


def test_armar_respeta_el_tope_repartiendo_por_igual():
    pizarra.publicar("o", "a", "a" * 10_000)
    pizarra.publicar("o", "b", "b" * 10_000)
    texto = pizarra.armar("o", "c", ["a", "b"], tope=3000)
    assert len(texto) <= 3000
    assert "### a" in texto
    assert "### b" in texto


def test_escribir_pizarra_e_instruccion(tmp_path):
    ruta = pizarra.escribir(tmp_path, "texto")
    assert ruta == tmp_path / pizarra.PIZARRA
    assert ruta.read_text(encoding="utf-8") == "texto"

    encargo = pizarra.instruccion("o", "s")
    assert ".neutron/obra/nota.md" in encargo
    assert "PIZARRA.md" in encargo
    assert "s" in encargo
