"""`buscar.buscar` junta lo exacto (git grep), el índice y la guía en una sola búsqueda.

Sin Ollama: la guía y el directorio se simulan donde hace falta, sobre un repo git temporal
de pocos archivos.
"""

import subprocess

import pytest

from puente import buscar, directorio, guia


def _git(carpeta, *args):
    return subprocess.run(["git", "-C", str(carpeta), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


MODULO = (
    "def encontrar_cosa():\n"          # 1
    "    return 1\n"                    # 2
    "\n"                                # 3
    "def otra():\n"                     # 4
    "    pass\n"                        # 5
    "\n"                                # 6
    'frase_completa = "hola mundo"\n'   # 7
    'solo_hola = "hola"\n'              # 8
    'solo_mundo = "mundo"\n'            # 9
    'especial = "a.b( [x] comilla"\n'   # 10
    "valor = 42\n"                      # 11
)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    (r / "modulo.py").write_text(MODULO, encoding="utf-8")
    _git(r, "init", "-q", "-b", "main")
    _git(r, "config", "user.name", "t")
    _git(r, "config", "user.email", "t@t")
    _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "inicial")
    return r


@pytest.fixture
def sin_indices(monkeypatch):
    """Sin directorio ni guía reales: queda solo lo exacto. Cada prueba puede sobrescribir."""
    monkeypatch.setattr(directorio, "buscar", lambda repo, texto="", limite=30: "")
    monkeypatch.setattr(guia, "buscar", lambda repo, texto, limite=15: "")
    return monkeypatch


def test_una_funcion_cuyo_nombre_contiene_el_texto_sale_primero(repo, sin_indices):
    resultado = buscar.buscar(repo, "encontrar_cosa", significado=False)
    assert resultado.splitlines()[0] == "modulo.py:1 — def encontrar_cosa(): [texto]"


def test_la_linea_con_todas_las_palabras_sale_antes_que_la_de_una(repo, sin_indices):
    resultado = buscar.buscar(repo, "hola mundo", significado=False)
    assert resultado.index("frase_completa") < resultado.index("solo_hola")
    assert resultado.index("frase_completa") < resultado.index("solo_mundo")


def test_lo_que_encuentran_varias_fuentes_sale_una_vez_con_todas(repo, sin_indices, monkeypatch):
    (repo / ".neutron" / "guia").mkdir(parents=True)
    (repo / ".neutron" / "guia" / "GUIA.md").write_text("", encoding="utf-8")
    monkeypatch.setattr(directorio, "buscar", lambda repo, texto="", limite=30: "modulo.py - 11: la constante valor")
    monkeypatch.setattr(guia, "buscar", lambda repo, texto, limite=15: "- valor — la constante valor — modulo.py:11")

    resultado = buscar.buscar(repo, "valor")

    assert resultado.count("modulo.py:11") == 1
    assert "modulo.py:11 — valor = 42 [texto, directorio, guía]" in resultado


def test_sin_guia_igual_devuelve_lo_exacto_y_lo_dice(repo, sin_indices):
    resultado = buscar.buscar(repo, "encontrar_cosa")
    assert "modulo.py:1" in resultado
    assert "(sin búsqueda por significado: no hay guía)" in resultado


def test_si_la_guia_falla_igual_devuelve_lo_exacto_y_lo_dice(repo, sin_indices, monkeypatch):
    (repo / ".neutron" / "guia").mkdir(parents=True)
    (repo / ".neutron" / "guia" / "GUIA.md").write_text("", encoding="utf-8")
    monkeypatch.setattr(guia, "buscar", lambda repo, texto, limite=15: (_ for _ in ()).throw(RuntimeError("sin modelo")))

    resultado = buscar.buscar(repo, "encontrar_cosa")

    assert "modulo.py:1" in resultado
    assert "(sin búsqueda por significado: sin modelo)" in resultado


def test_caracteres_especiales_son_literales(repo, sin_indices):
    for texto in ("a.b(", "[x]", 'comilla"'):
        resultado = buscar.buscar(repo, texto, significado=False)
        assert "modulo.py:10" in resultado, f"buscando «{texto}»"


def test_proyecto_desconocido_en_la_herramienta(repo, monkeypatch):
    import anyio
    import servidor_mcp
    from puente import privacidad

    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    monkeypatch.setattr(servidor_mcp, "proyectos", lambda: {})
    monkeypatch.setattr(privacidad, "proyectos", lambda: {})

    resultado = anyio.run(servidor_mcp.buscar_codigo, "no_existe", "algo")

    assert "No conozco el proyecto «no_existe»" in resultado
