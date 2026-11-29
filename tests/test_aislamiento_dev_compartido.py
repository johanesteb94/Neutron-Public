"""La app instalada y la copia de desarrollo comparten el repo de Neutron: si neutron/dev ya está abierta en el
worktree de la otra instalación, ruta_dev la usa en vez de intentar abrirla otra vez (2026-11-20)."""
import subprocess

from puente import aislamiento


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def test_ruta_dev_usa_la_de_otra_instalacion(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git("init", "-q", cwd=repo)
    (repo / "a.txt").write_text("x")
    _git("add", ".", cwd=repo)
    _git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "uno", cwd=repo)
    otra = tmp_path / "otra-instalacion" / "worktrees" / "p-dev"
    _git("worktree", "add", "-q", "-b", aislamiento.DEV, str(otra), "HEAD", cwd=repo)

    mia = tmp_path / "mia" / "worktrees"
    monkeypatch.setattr(aislamiento, "WORKTREES", mia)
    assert aislamiento.ruta_dev("p", repo).resolve() == otra.resolve()
    # Sin repo conocido, la propia de siempre
    monkeypatch.setattr("puente.catalogo.listar", lambda: {})
    assert aislamiento.ruta_dev("p") == mia / "p-dev"
    # Si la propia existe, manda la propia
    (mia / "p-dev").mkdir(parents=True)
    (mia / "p-dev" / ".git").write_text("gitdir: x")
    assert aislamiento.ruta_dev("p", repo) == mia / "p-dev"


def test_freeze_con_paquete_repetido_queda_la_ultima_version():
    from puente.aislamiento import _sin_repetidos

    lineas = ["pydantic==2.14.1", "typing-inspection==0.4.4", "typing_inspection==0.4.5", "uv @ https://x"]
    assert _sin_repetidos(lineas) == ["pydantic==2.14.1", "typing_inspection==0.4.5", "uv @ https://x"]
