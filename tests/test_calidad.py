"""calidad.py: señales de mantenimiento sin modelo (Thermos y Anti-Slop, MIT) y su lugar en el veredicto."""

import subprocess

import pytest

from puente import calidad, veredicto


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "prueba@ejemplo.invalid")
    _git(tmp_path, "config", "user.name", "Prueba")
    cuerpo = "".join(f"    x{i} = {i}\n" for i in range(6))
    (tmp_path / "util.py").write_text(f"def sumar(a, b):\n    \"\"\"Suma.\"\"\"\n{cuerpo}    return a + b\n",
                                      encoding="utf-8")
    (tmp_path / "grande.py").write_text("x = 1\n" * 990, encoding="utf-8")
    _git(tmp_path, "add", ".")
    _git(tmp_path, "commit", "-q", "-m", "base")
    return tmp_path


def _textos(r, nivel=None):
    return [h["texto"] for h in r["hallazgos"] if nivel is None or h["nivel"] == nivel]


def test_sin_cambios_no_dice_nada(repo):
    assert calidad.revisar(repo, "HEAD")["hallazgos"] == []


def test_archivo_que_cruza_las_mil_lineas(repo):
    (repo / "grande.py").write_text("x = 1\n" * 1005, encoding="utf-8")
    (repo / "nuevo.py").write_text("y = 2\n" * 1200, encoding="utf-8")
    r = calidad.revisar(repo, "HEAD")
    revisar = _textos(r, "revisar")
    assert any("grande.py pasa de 990 a 1005" in t for t in revisar)
    assert any("nuevo.py nace con 1200" in t for t in revisar)


def test_archivo_que_ya_pasaba_las_mil_no_se_repite(repo):
    (repo / "grande.py").write_text("x = 1\n" * 1100, encoding="utf-8")
    _git(repo, "commit", "-qam", "ya grande")
    (repo / "grande.py").write_text("x = 1\n" * 1150, encoding="utf-8")
    assert _textos(calidad.revisar(repo, "HEAD"), "revisar") == []


def test_funcion_copiada_con_otro_nombre(repo):
    cuerpo = "".join(f"    x{i} = {i}\n" for i in range(6))
    (repo / "otro.py").write_text(f"def total(a, b):\n{cuerpo}    return a + b\n", encoding="utf-8")
    textos = _textos(calidad.revisar(repo, "HEAD"), "revisar")
    assert len(textos) == 1 and "«total»" in textos[0] and "«sumar» (util.py" in textos[0]


def test_funcion_corta_repetida_no_cuenta(repo):
    (repo / "otro.py").write_text("def valida(x):\n    return x > 0\n\ndef positivo(y):\n    return y > 0\n",
                                  encoding="utf-8")
    assert _textos(calidad.revisar(repo, "HEAD"), "revisar") == []


def test_funcion_larga_y_adornos_son_solo_nota(repo):
    lineas = "".join(f"    v{i} = {i}\n" for i in range(160))
    (repo / "largo.py").write_text(
        f"def enorme():\n{lineas}    return 0\n\n"
        "# Paso 1: validar\n"
        "# ✅ Validación\n"
        "# Añadido soporte de modo oscuro\n"
        "# En una app real esto iría a la base de datos\n"
        "# Reintenta solo con errores 5xx\n"
        "texto = 'no # ✅ es comentario'\n", encoding="utf-8")
    r = calidad.revisar(repo, "HEAD")
    assert _textos(r, "revisar") == []
    notas = _textos(r, "bien")
    assert any("«enorme»" in t and "162 líneas" in t for t in notas)
    adornos = next(t for t in notas if "adornos de IA" in t)
    assert adornos.startswith("4 comentario(s)")  # el comentario útil y el # dentro del texto no cuentan
    assert "narra el paso a paso" in adornos and "emojis" in adornos


def test_las_pruebas_no_cuentan(repo):
    (repo / "tests").mkdir()
    (repo / "tests" / "test_x.py").write_text("x = 1\n" * 1300, encoding="utf-8")
    assert calidad.revisar(repo, "HEAD")["hallazgos"] == []


def test_en_el_veredicto_la_nota_no_cambia_la_cabeza(repo):
    (repo / "otro.py").write_text("# 🚀 rápido\ny = 1\n", encoding="utf-8")
    v = veredicto.juntar(veredicto._de_calidad(repo, "HEAD"), "listo.")
    assert v["nivel"] == "bien" and v["cabeza"] == "Puedes traerlo: listo."
    assert veredicto._de_calidad(repo, "no-existe") == []  # si no se puede medir, no estorba
