"""pytest dentro de la jaula sin los enlaces «...current» que daban WinError 448 (tareas 291 y 297, 2026-11-29)."""

import subprocess
import sys

from puente import jaula


def test_pytest_en_la_jaula_no_deja_enlaces(tmp_path, monkeypatch):
    monkeypatch.setattr(jaula, "DATOS", tmp_path / "datos")
    env = jaula.entorno("prueba")
    assert f"-p {jaula.PLUGIN_PYTEST}" in env["PYTEST_ADDOPTS"] and "--basetemp=" in env["PYTEST_ADDOPTS"]
    proyecto = tmp_path / "proyecto"
    proyecto.mkdir()
    (proyecto / "test_x.py").write_text("def test_a(tmp_path):\n    (tmp_path / 'f').write_text('x')\n",
                                        encoding="utf-8")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(proyecto)], env=env,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    base = jaula.carpeta("prueba") / "tmp" / "pytest"
    assert base.is_dir() and not any(p.is_symlink() for p in base.iterdir())
