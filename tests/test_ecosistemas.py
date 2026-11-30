"""Adaptadores de ecosistema (puente/ecosistemas, tablero #130): detectar por archivos, preparar sin scripts de
terceros, comando de pruebas solo declarado y dependencias nuevas de cualquier ecosistema."""

import subprocess

from puente import aislamiento, ecosistemas


def _git(carpeta, *args):
    subprocess.run(["git", "-C", str(carpeta), *args], check=True, capture_output=True)


def _repo(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
    return tmp_path


def test_detecta_python_por_archivos(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    (tmp_path / "uv.lock").write_text("")
    (d,) = ecosistemas.detectar(tmp_path)
    assert (d.ecosistema, d.carpeta, d.lockfile, d.gestor) == ("python", ".", "uv.lock", "uv")


def test_estatico_solo_si_no_hay_otro(tmp_path):
    (tmp_path / "index.html").write_text("<h1>hola</h1>")
    assert [d.ecosistema for d in ecosistemas.detectar(tmp_path)] == ["estatico"]
    (tmp_path / "requirements.txt").write_text("httpx==0.28.1\n")
    assert [d.ecosistema for d in ecosistemas.detectar(tmp_path)] == ["python"]


def test_requirements_dev_solo_es_python(tmp_path):
    """La plantilla «juego web» del modo simple: index.html + requirements-dev.txt (pytest). Antes salía «estático»,
    dev quedaba sin .venv y la verificación al integrar fallaba (tarea 272)."""
    (tmp_path / "index.html").write_text("<h1>gastos</h1>")
    (tmp_path / "requirements-dev.txt").write_text("pytest==8.3.4\n")
    assert [d.ecosistema for d in ecosistemas.detectar(tmp_path)] == ["python"]
    assert aislamiento._es_python(tmp_path)
    (tmp_path / "requirements-dev.txt").unlink()
    assert not aislamiento._es_python(tmp_path)


def test_monorepo_mira_subcarpetas_y_no_entra_a_lo_ignorado(tmp_path):
    (tmp_path / "api").mkdir()
    (tmp_path / "api" / "pyproject.toml").write_text("[project]\nname='api'\n")
    (tmp_path / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "node_modules" / "x" / "pyproject.toml").write_text("")
    assert [(d.ecosistema, d.carpeta) for d in ecosistemas.detectar(tmp_path)] == [("python", "api")]
    assert "python en api/" in ecosistemas.resumen(tmp_path)


def test_sin_ecosistema(tmp_path):
    assert ecosistemas.detectar(tmp_path) == []
    assert ecosistemas.resumen(tmp_path) == "sin ecosistema reconocido"
    assert ecosistemas.preparar(tmp_path, tmp_path)["modo"] == "ninguno"


def test_comando_de_pruebas_solo_declarado(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project]\nname='x'\n")
    (tmp_path / "tests").mkdir()
    assert ecosistemas.comando_pruebas(tmp_path) == ("", "")  # pytest sería adivinar: no se adivina
    assert ecosistemas.comando_pruebas(tmp_path, {"verificacion": "make test"}) == ("make test", "perfil")


def test_el_perfil_manda_al_preparar(tmp_path, monkeypatch):
    llamadas = []
    monkeypatch.setattr(aislamiento, "preparar_entorno",
                        lambda repo, destino, comando="": llamadas.append(comando) or {"modo": "perfil", "segundos": 1})
    (tmp_path / "pyproject.toml").write_text("")
    r = ecosistemas.preparar(tmp_path, tmp_path, {"entorno": "cobc -x prog.cob"})
    assert llamadas == ["cobc -x prog.cob"] and r["modo"] == "perfil"
    assert r["ecosistemas"][0]["ecosistema"] == "generico"


def test_python_prepara_como_siempre(tmp_path, monkeypatch):
    monkeypatch.setattr(aislamiento, "preparar_entorno",
                        lambda repo, destino, comando="": {"modo": "propio", "segundos": 2, "detalle": ""})
    (tmp_path / "requirements.txt").write_text("")
    r = ecosistemas.preparar(tmp_path, tmp_path)
    assert r["modo"] == "propio" and r["ecosistemas"][0]["ecosistema"] == "python"


def test_un_ecosistema_que_falla_no_tumba_a_los_demas(tmp_path, monkeypatch):
    def roto(repo, destino, comando=""):
        raise OSError("disco lleno")
    monkeypatch.setattr(aislamiento, "preparar_entorno", roto)
    (tmp_path / "requirements.txt").write_text("")
    r = ecosistemas.preparar(tmp_path, tmp_path)
    assert r["modo"] == "fallo" and "disco lleno" in r["detalle"]


def test_dependencias_nuevas_de_python_y_del_generico(tmp_path):
    repo = _repo(tmp_path)
    (repo / "requirements.txt").write_text("httpx==0.28.1\n")
    (repo / "pom.xml").write_text("<project>\n</project>\n")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "deps")
    base = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    (repo / "requirements.txt").write_text("httpx==0.28.1\nrequests==2.32.3\n")
    (repo / "pom.xml").write_text("<project>\n<dependency>junit</dependency>\n</project>\n")
    nuevas = ecosistemas.dependencias_nuevas(repo, base, {"dependencias": ["pom.xml"]})
    assert "requests==2.32.3" in nuevas and "<dependency>junit</dependency>" in nuevas
    assert ecosistemas.dependencias_nuevas(repo, "") == []
