"""Pruebas del grafo de símbolos: espejo, esquema y validación de la guía."""

import subprocess
from pathlib import Path

from puente import grafo


def _git(repo, *args):
    return subprocess.run(
        ["git", *args],
        cwd=str(repo),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _repo(tmp_path):
    repo = tmp_path / "proyecto"
    repo.mkdir()
    _git(repo, "init")
    return repo


def _archivos(repo):
    return {
        ruta.relative_to(repo).as_posix()
        for ruta in repo.rglob("*")
        if ".git" not in ruta.parts and ruta.is_file()
    }


def test_sincronizar_copia_actualiza_y_borra_sin_tocar_el_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(grafo, "CARPETA", tmp_path / "grafos")
    repo = _repo(tmp_path)
    (repo / "a.py").write_text("def hola(x):\n    return x\n", encoding="utf-8")
    (repo / "sub").mkdir()
    (repo / "sub" / "b.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "add", "-A")

    espejo = grafo.sincronizar(repo)
    fuente = espejo / "fuente"
    assert espejo == grafo.espejo_de(repo)
    assert (fuente / "a.py").read_text(encoding="utf-8") == (
        repo / "a.py"
    ).read_text(encoding="utf-8")
    assert (fuente / "sub" / "b.py").is_file()
    antes = _archivos(repo)

    # Un archivo cambia y otro se quita del repo.
    (repo / "a.py").write_text("def hola(x):\n    return x + 1\n", encoding="utf-8")
    (repo / "sub" / "b.py").unlink()
    _git(repo, "add", "-A")
    grafo.sincronizar(repo)

    assert "x + 1" in (fuente / "a.py").read_text(encoding="utf-8")
    assert not (fuente / "sub" / "b.py").exists()
    # El repo no ganó carpetas ni archivos: el espejo vive fuera.
    assert _archivos(repo) <= antes
    assert not (repo / "graphify-out").exists()
    assert not (repo / "grafos").exists()


def _grafo_falso():
    return {
        "simbolos": {"a.py": [("hola", 3), ("adios", 4)]},
        "llamadas": [("b.py", 7, "llamar", "a.py", "hola")],
        "nodos": 3,
    }


def test_esquema_muestra_la_linea_real_y_quien_la_usa(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    (repo / "a.py").write_text(
        '"""Ejemplo."""\n\n'
        "def hola(x):\n"
        "    return x\n",
        encoding="utf-8",
    )
    texto = grafo.esquema(repo, ["a.py"], g=_grafo_falso())
    assert "L3 def hola(x):" in texto
    assert "lo usan: b.py:7 llamar" in texto


def test_esquema_corta_en_maximo(tmp_path):
    repo = tmp_path / "r"
    repo.mkdir()
    (repo / "a.py").write_text(
        '"""Ejemplo."""\n\n'
        "def hola(x):\n"
        "    return x\n",
        encoding="utf-8",
    )
    texto = grafo.esquema(repo, ["a.py"], maximo=80, g=_grafo_falso())
    assert texto.endswith("(…más en el grafo)")
    assert len(texto) < 140


def test_validar_guia_clasifica_las_entradas(tmp_path, monkeypatch):
    monkeypatch.setattr(grafo, "CARPETA", tmp_path / "grafos")
    repo = tmp_path / "r"
    repo.mkdir()
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    guia = repo / ".neutron" / "guia"
    guia.mkdir(parents=True)
    (guia / "GUIA.md").write_text(
        "# Guía del proyecto (commit abc1234)\n"
        "Como una guía de teléfono: nombre — qué hace — dónde.\n"
        "\n"
        "## A\n"
        "- hola — saluda — a.py:3\n"
        "- adios — se despide — a.py:9\n"
        "- fantasma — no está — a.py:12\n"
        "- pintar — dibuja — vista.html:5\n",
        encoding="utf-8",
    )

    r = grafo.validar_guia(repo, g=_grafo_falso())

    assert r["total"] == 4
    assert r["igual"] == 1
    assert r["movida"] == 1
    assert r["no_existe"] == 1
    assert r["sin_grafo"] == 1
    assert r["commit_guia"] == "abc1234"
    assert any("→ 4" in ejemplo for ejemplo in r["ejemplos"]["movida"])

    texto = grafo.texto_validacion(r)
    assert "guia_armar" in texto


def test_sin_uvx_armar_devuelve_none(tmp_path, monkeypatch):
    monkeypatch.setattr(grafo, "CARPETA", tmp_path / "grafos")
    monkeypatch.setattr(grafo, "_uvx", lambda: None)
    repo = _repo(tmp_path)
    (repo / "a.py").write_text("def hola(x):\n    return x\n", encoding="utf-8")
    _git(repo, "add", "-A")

    assert grafo.armar(repo) is None
    assert "uvx" in grafo.motivo().lower()
    assert grafo.esquema(repo, ["a.py"]) == ""


def test_mapa_ve_los_import_dentro_de_funciones_y_las_entradas(tmp_path, monkeypatch):
    """Agenda importa casi todo dentro de las funciones, y Graphify no lo ve (80 de 106): el AST sí."""
    import subprocess
    repo = tmp_path / "p"
    (repo / "pkg").mkdir(parents=True)
    (repo / "app.py").write_text("def correr():\n    import config\n    from pkg import datos\n\n"
                                 "if __name__ == '__main__':\n    correr()\n", encoding="utf-8")
    (repo / "config.py").write_text('"""config.py — Configuración y secretos"""\nX = 1\n', encoding="utf-8")
    (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "datos.py").write_text("from . import util\n", encoding="utf-8")
    (repo / "pkg" / "util.py").write_text("import config\n", encoding="utf-8")
    (repo / "viejo.py").write_text("print('nadie me usa')\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)   # sin commit: el mapa ve lo no versionado
    m = grafo.mapa(repo, g={"simbolos": {}, "llamadas": [], "nodos": 0})
    assert m["usa"]["app.py"] == ["config.py", "pkg/datos.py"]
    assert m["usa"]["pkg/datos.py"] == ["pkg/util.py"] and m["usado_por"]["config.py"] == ["app.py", "pkg/util.py"]
    assert m["entradas"] == ["app.py"] and m["sueltos"] == ["pkg/__init__.py", "viejo.py"]
    assert m["descripcion"]["config.py"] == "Configuración y secretos"     # sin el nombre repetido
    texto = grafo.texto_mapa(m)
    assert "- **app.py**" in texto and "  - **config.py** — Configuración y secretos" in texto
    hecho = grafo.escribir_mapa(repo, g={"simbolos": {}, "llamadas": [], "nodos": 0})
    assert Path(hecho["html"]).is_file() and "<details" in Path(hecho["html"]).read_text(encoding="utf-8")


def _mapa(repo):
    return grafo.mapa(repo, g={"simbolos": {}, "llamadas": [], "nodos": 0})


def test_mapa_marca_externa_una_ruta_absoluta(tmp_path):
    """«D:/.../Metas.xlsx» apunta fuera del proyecto aunque el archivo exista en la máquina."""
    repo = _repo(tmp_path)
    fuera = tmp_path / "fuera"
    fuera.mkdir()
    (fuera / "datos.xlsx").write_bytes(b"x")
    absoluta = (fuera / "datos.xlsx").as_posix()
    (repo / "a.py").write_text(f"RUTA = '{absoluta}'\n", encoding="utf-8")

    m = _mapa(repo)

    assert {"ruta": absoluta, "externo": True} in m["datos"]["a.py"]


def test_mapa_una_ruta_absoluta_dentro_del_repo_es_interna(tmp_path):
    repo = _repo(tmp_path)
    (repo / "datos.xlsx").write_bytes(b"x")
    absoluta = (repo / "datos.xlsx").as_posix()
    (repo / "a.py").write_text(f"RUTA = '{absoluta}'\n", encoding="utf-8")

    m = _mapa(repo)

    assert {"ruta": absoluta, "externo": False} in m["datos"]["a.py"]


def test_mapa_descarta_la_basura_de_fstrings(tmp_path):
    repo = _repo(tmp_path)
    (repo / "a.py").write_text(
        "PLANTILLA = f'{nombre}' + ')}.html'\n"
        "OTRA = ']}.xlsx'\n"
        "BUENA = 'datos/real.csv'\n",
        encoding="utf-8",
    )

    m = _mapa(repo)

    assert [d["ruta"] for d in m["datos"]["a.py"]] == ["datos/real.csv"]


def test_mapa_resuelve_un_dato_por_el_nombre_del_archivo(tmp_path):
    """render_template('index.html') -> templates/index.html (interno), sin escribir la carpeta."""
    repo = _repo(tmp_path)
    (repo / "templates").mkdir()
    (repo / "templates" / "index.html").write_text("<h1>hola</h1>\n", encoding="utf-8")
    (repo / "app.py").write_text("def vista():\n    return render_template('index.html')\n", encoding="utf-8")

    m = _mapa(repo)

    assert {"ruta": "templates/index.html", "externo": False} in m["datos"]["app.py"]


def test_mapa_de_una_frase_solo_conserva_el_nombre_del_archivo(tmp_path):
    repo = _repo(tmp_path)
    (repo / "usuarios.xlsx").write_bytes(b"x")
    (repo / "a.py").write_text("AVISO = 'NO está en usuarios.xlsx'\n", encoding="utf-8")

    m = _mapa(repo)

    assert m["datos"]["a.py"] == [{"ruta": "usuarios.xlsx", "externo": False}]


def test_mapa_lee_los_py_que_lanza_un_bat(tmp_path):
    """Un .bat es la entrada real: lo que lanza cuenta como entrada y se guarda por .bat."""
    repo = _repo(tmp_path)
    (repo / "x.bat").write_text('REM python viejo.py\r\npython "%~dp0app.py"\r\n', encoding="utf-8")
    (repo / "app.py").write_text("print('hola')\n", encoding="utf-8")
    (repo / "viejo.py").write_text("print('viejo')\n", encoding="utf-8")

    m = _mapa(repo)

    assert m["lanzados"] == {"x.bat": ["app.py"]}
    assert "app.py" in m["entradas"] and "viejo.py" not in m["entradas"]


def test_texto_mapa_lista_datos_internos_y_externos_por_archivo(tmp_path):
    repo = _repo(tmp_path)
    (repo / "datos").mkdir()
    (repo / "datos" / "interno.csv").write_text("a,b\n", encoding="utf-8")
    (repo / "a.py").write_text(
        "INTERNO = 'datos/interno.csv'\nEXTERNO = 'data/externo.csv'\n", encoding="utf-8")

    texto = grafo.texto_mapa(_mapa(repo))

    assert "## Datos y recursos que toca cada archivo" in texto
    assert "### a.py" in texto
    assert "Datos: datos/interno.csv (interno), data/externo.csv (externo)" in texto

    # escribir_mapa deja esa misma información en ARBOL.md.
    hecho = grafo.escribir_mapa(repo, g={"simbolos": {}, "llamadas": [], "nodos": 0})
    arbol = Path(hecho["md"]).read_text(encoding="utf-8")
    assert "data/externo.csv (externo)" in arbol

