"""Prueba de la plantilla «programa que procesa archivos» (Neutron v2, sección 5.1).

Copia la plantilla a una carpeta temporal y comprueba que, tal cual sale del
repositorio: sus pruebas pasan, su comando de arranque deja salida/resumen.csv
con una fila por archivo de ejemplo, y su checks.yaml protege lo crítico.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent.parent
PLANTILLA = RAIZ / "plantillas" / "programa-archivos"


def _copiar(tmp_path: Path) -> Path:
    destino = tmp_path / "programa-archivos"
    shutil.copytree(PLANTILLA, destino)
    return destino


def test_las_pruebas_de_la_plantilla_pasan(tmp_path):
    destino = _copiar(tmp_path)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=destino,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_el_arranque_deja_un_resumen_por_archivo_de_ejemplo(tmp_path):
    destino = _copiar(tmp_path)
    cfg = yaml.safe_load((destino / "neutron.yaml").read_text(encoding="utf-8"))
    comando = cfg["arranque"]["comando"].split()
    assert comando[0] == "python"
    comando[0] = sys.executable  # se corre con el intérprete del proyecto, no con «python» del sistema

    r = subprocess.run(comando, cwd=destino, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr

    resumen = destino / "salida" / "resumen.csv"
    assert resumen.is_file()
    filas = resumen.read_text(encoding="utf-8").splitlines()
    # Una fila de cabecera más una por cada archivo de ejemplo (.txt y .csv).
    ejemplos = list((destino / "ejemplo" / "entrada").iterdir())
    assert len(filas) == 1 + len(ejemplos)


def test_el_checks_protege_lo_critico(tmp_path):
    destino = _copiar(tmp_path)
    checks = yaml.safe_load((destino / "checks.yaml").read_text(encoding="utf-8"))

    assert len(checks["checks"]) == 3
    assert all(c["critico"] for c in checks["checks"])
    assert "tests/" in checks["protegidos"]
