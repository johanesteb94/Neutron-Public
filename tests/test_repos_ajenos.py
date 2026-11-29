"""Repositorios ajenos: clon fijado, índice liviano, grafo opcional y estructura revisada.

Sin red: el repo de prueba se arma con git init en tmp_path y `_clonar` copia esa carpeta
en vez de ir a GitHub. `_grafo` se sustituye donde no hace falta.
"""

import json
import shutil
import subprocess

import pytest

from puente import repos_ajenos


def _git(carpeta, *args):
    subprocess.run(["git", *args], cwd=str(carpeta), check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    origen = tmp_path / "origen"
    (origen / "src").mkdir(parents=True)
    (origen / "node_modules").mkdir()
    (origen / "README.md").write_text("# Demo\n\nUn repositorio de prueba.\n", encoding="utf-8")
    (origen / "src" / "app.py").write_text(
        "def hola():\n    return 'hola'\n\n\ndef adios():\n    return 'adios'\n", encoding="utf-8")
    (origen / "package.json").write_text('{"name": "demo"}', encoding="utf-8")
    (origen / "pnpm-lock.yaml").write_text("lockfileVersion: 9\n", encoding="utf-8")
    (origen / "node_modules" / "x.js").write_text("module.exports = 1;\n", encoding="utf-8")
    (origen / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 20)
    (origen / "grande.txt").write_text("x" * 600_000, encoding="utf-8")
    _git(origen, "init", "-b", "main")
    _git(origen, "add", "-A")
    _git(origen, "-c", "user.name=Prueba", "-c", "user.email=prueba@ejemplo.com",
         "commit", "-m", "inicio")

    monkeypatch.setattr(repos_ajenos, "CARPETA", tmp_path / "repos")
    monkeypatch.setattr(repos_ajenos, "_clonar",
                        lambda url, destino: shutil.copytree(origen, destino))
    monkeypatch.setattr(repos_ajenos, "_grafo", lambda carpeta: None)
    return origen


URL = "https://github.com/demo/proyecto"


def test_carpeta_de_valida_y_arma_la_ruta(tmp_path, monkeypatch):
    monkeypatch.setattr(repos_ajenos, "CARPETA", tmp_path / "repos")
    assert repos_ajenos.carpeta_de("https://github.com/a/b") == tmp_path / "repos" / "a__b"
    for mala in ("http://github.com/a/b", "https://gitlab.com/a/b",
                 "https://github.com/../b", "https://github.com/a/b/x", "file:///c"):
        with pytest.raises(ValueError):
            repos_ajenos.carpeta_de(mala)


def test_indice_filtra_basura_y_lee_manifiestos(repo):
    idx = repos_ajenos.indice(URL)

    assert [a["ruta"] for a in idx["archivos"]] == ["README.md", "package.json", "src/app.py"]
    assert idx["excluidos"] >= 4
    assert "package.json" in idx["manifiestos"]
    assert "Un repositorio de prueba." in idx["readme"]
    assert idx["repo"]["commit"]
    assert idx["grafo"] is None
    assert idx["aviso"]


def test_indice_reutiliza_el_clon_y_el_cache(repo):
    primero = repos_ajenos.indice(URL)
    segundo = repos_ajenos.indice(URL)
    assert primero["repo"] == segundo["repo"]
    assert segundo["archivos"] == primero["archivos"]


def test_leer_numera_lineas_y_rechaza_fuera_del_repo(repo):
    repos_ajenos.indice(URL)

    texto = repos_ajenos.leer(URL, "src/app.py", 1, 2)
    lineas = texto.splitlines()
    assert len(lineas) == 2
    assert lineas[0].endswith("def hola():")
    assert lineas[1].endswith("return 'hola'")
    assert lineas[0].lstrip().startswith("1|")

    for mala in ("../../secreto.txt", ".git/config"):
        with pytest.raises(ValueError):
            repos_ajenos.leer(URL, mala)


def test_buscar_encuentra_la_linea(repo):
    encontrados = repos_ajenos.buscar(URL, "def hola")
    assert {"ruta": "src/app.py", "linea": 1, "texto": "def hola():"} in encontrados


def test_buscar_usa_los_labels_del_grafo(repo, monkeypatch):
    monkeypatch.setattr(repos_ajenos, "_grafo", lambda carpeta: {
        "nodos": 1, "centrales": [],
        "por_archivo": {"src/app.py": ["hola()"]}})
    encontrados = repos_ajenos.buscar(URL, "hola")
    assert encontrados[0]["ruta"] == "src/app.py"
    assert encontrados[0]["texto"] == "hola()"
    assert encontrados[0]["linea"] == 1


def test_estructura_descarta_rutas_que_no_existen(repo):
    visto = {}

    def chat(prompt):
        visto["prompt"] = prompt
        return json.dumps({
            "resumen": "Un repo de prueba.",
            "partes": [{"ruta": "src", "para_que": "El código."},
                       {"ruta": "src/app.py", "para_que": "El arranque."},
                       {"ruta": "no/existe.py", "para_que": "Inventada."}],
            "entrada": ["src/app.py"],
            "como_se_arma": "Con Python.",
        })

    r = repos_ajenos.estructura(URL, "¿Dónde empieza?", chat=chat)

    assert [p["ruta"] for p in r["partes"]] == ["src", "src/app.py"]
    assert r["entrada"] == ["src/app.py"]
    assert r["descartadas"] == 1
    assert r["modelo"]

    prompt = visto["prompt"]
    assert "<datos>" in prompt
    assert prompt.index("<datos>") < prompt.index("Un repositorio de prueba.") < prompt.index("</datos>")
    assert prompt.index("</datos>") < prompt.index("¿Dónde empieza?")
    assert "2-4 frases" in prompt


def test_estructura_sin_json_da_error(repo):
    r = repos_ajenos.estructura(URL, chat=lambda prompt: "no es json")
    assert r["error"]
    assert r["partes"] == [] and r["entrada"] == [] and r["descartadas"] == 0


def test_estructura_en_texto_legible(repo):
    def chat(prompt):
        return json.dumps({
            "resumen": "Un repo de prueba.", "entrada": ["src/app.py"],
            "partes": [{"ruta": "src", "para_que": "El código."}],
            "como_se_arma": "Con Python."})

    r = repos_ajenos.estructura(URL, chat=chat)
    legible = repos_ajenos.texto(r)
    assert "Repositorio: https://github.com/demo/proyecto" in legible
    assert "- src: El código." in legible
    assert "Entrada: src/app.py" in legible
    assert "1 rutas descartadas por no existir" not in legible


def test_texto_cuenta_las_descartadas(repo):
    def chat(prompt):
        return json.dumps({"partes": [{"ruta": "no/existe.py", "para_que": "x"}]})

    legible = repos_ajenos.texto(repos_ajenos.estructura(URL, chat=chat))
    assert "1 rutas descartadas por no existir" in legible
