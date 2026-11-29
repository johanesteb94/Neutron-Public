"""La plantilla juego-web se copia a una carpeta limpia y sus pruebas pasan ahí.

Así se comprueba que la plantilla funciona recién creada (sin node ni navegador):
se copia a tmp_path, se corre su propio pytest con subprocess y se exige que pase.
También se comprueba que checks.yaml protege las pruebas y tiene un check crítico.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import yaml

PLANTILLA = Path(__file__).resolve().parent.parent / "plantillas" / "juego-web"


def test_la_plantilla_pasa_sus_pruebas_en_una_copia_limpia(tmp_path):
    copia = tmp_path / "juego-web"
    shutil.copytree(PLANTILLA, copia)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=copia,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_checks_yaml_tiene_un_check_critico_y_protege_tests():
    checks = yaml.safe_load((PLANTILLA / "checks.yaml").read_text(encoding="utf-8"))
    assert any(c.get("critico") for c in checks["checks"])
    assert "tests/" in checks["protegidos"]
