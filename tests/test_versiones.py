import subprocess

import pytest

from puente import versiones


def _git(repo, *args) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    assert r.returncode == 0, (r.stderr or r.stdout)
    return r.stdout


@pytest.fixture
def repo(tmp_path):
    """Un repo git en tmp_path con identidad configurada localmente y un .venv/salida ignorados."""
    repo = tmp_path / "proyecto"
    repo.mkdir()
    (repo / ".gitignore").write_text(".venv/\nsalida/\n", encoding="utf-8")
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Prueba")
    _git(repo, "config", "user.email", "prueba@localhost")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "inicial")
    return repo


def test_aceptar_dos_veces_historial_de_mas_nueva_a_mas_vieja(repo):
    (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
    v1 = versiones.aceptar(repo, "primera versión")
    assert v1["version"] == 1 and v1["titulo"] == "primera versión"
    (repo / "a.py").write_text("x = 3\n", encoding="utf-8")
    v2 = versiones.aceptar(repo, "segunda versión")
    assert v2["version"] == 2
    h = versiones.historial(repo)
    assert [v["version"] for v in h] == [2, 1]
    assert h[0]["titulo"] == "segunda versión" and h[1]["titulo"] == "primera versión"
    assert all(v["fecha"] and v["commit"] for v in h)
    assert versiones.ultima(repo)["version"] == 2


def test_volver_atras_restaura_y_guarda_lo_descartado(repo):
    (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
    versiones.aceptar(repo, "primera")
    (repo / "a.py").write_text("x = 3\n", encoding="utf-8")
    versiones.aceptar(repo, "segunda")
    (repo / "a.py").write_text("x = 99\n", encoding="utf-8")  # cambio sin guardar
    (repo / "nuevo.py").write_text("y = 1\n", encoding="utf-8")  # archivo nuevo
    r = versiones.volver_atras(repo)
    assert r["version"] == 2
    assert r["guardado_en"].startswith("neutron/descartado/")
    assert (repo / "a.py").read_text(encoding="utf-8") == "x = 3\n"  # idéntico a la versión 2
    assert not (repo / "nuevo.py").exists()
    assert _git(repo, "show", f"{r['guardado_en']}:a.py") == "x = 99\n"  # nada se pierde
    assert _git(repo, "show", f"{r['guardado_en']}:nuevo.py") == "y = 1\n"


def test_volver_atras_a_una_version_concreta(repo):
    (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
    versiones.aceptar(repo, "primera")
    (repo / "a.py").write_text("x = 3\n", encoding="utf-8")
    versiones.aceptar(repo, "segunda")
    r = versiones.volver_atras(repo, a=1)
    assert r["version"] == 1 and r["guardado_en"].startswith("neutron/descartado/")
    assert (repo / "a.py").read_text(encoding="utf-8") == "x = 2\n"
    assert _git(repo, "rev-parse", "HEAD").strip() == versiones.historial(repo)[1]["commit"]


def test_aceptar_sin_cambios_no_falla(repo):
    (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
    v1 = versiones.aceptar(repo, "primera")
    v2 = versiones.aceptar(repo, "segunda")  # sin cambios: marca el commit actual
    assert v2["version"] == 2 and v2["commit"] == v1["commit"]


def test_el_venv_ignorado_sobrevive_a_volver_atras(repo):
    (repo / "a.py").write_text("x = 2\n", encoding="utf-8")
    versiones.aceptar(repo, "primera")
    (repo / ".venv").mkdir()
    (repo / ".venv" / "marca.txt").write_text("no borrar", encoding="utf-8")
    (repo / "a.py").write_text("x = 3\n", encoding="utf-8")
    versiones.aceptar(repo, "segunda")
    versiones.volver_atras(repo, a=1)
    assert (repo / ".venv" / "marca.txt").read_text(encoding="utf-8") == "no borrar"


def test_errores_claros(repo):
    sin_git = repo.parent / "sin-git"
    with pytest.raises(ValueError, match="no es un repositorio de git"):
        versiones.aceptar(sin_git, "t")
    with pytest.raises(ValueError, match="no es un repositorio de git"):
        versiones.volver_atras(sin_git)
    assert versiones.ultima(repo) is None  # hay git, pero ninguna versión aceptada
    with pytest.raises(ValueError, match="No hay versiones aceptadas"):
        versiones.volver_atras(repo)
    with pytest.raises(ValueError, match="No existe la versión"):
        versiones.volver_atras(repo, a=99)
