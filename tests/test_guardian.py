"""Tests del guardián determinista de Neutron v2 (DISENO_NEUTRON_V2.md, 5.3 y 5.4).

Cada prueba monta un repositorio git temporal a partir de la plantilla
«programa-archivos»: se copia con copytree, se hace el commit base y se tocan
archivos para comprobar las reglas del guardián. No se depende del repositorio
real ni se toca nada de fuera de tmp_path.
"""

import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from puente import guardian

PLANTILLA = Path(__file__).resolve().parent.parent / "plantillas" / "programa-archivos"
PROTEGIDOS = ["tests/", "checks.yaml", "neutron.yaml"]


def _git(carpeta: Path, *args) -> None:
    subprocess.run(["git", "-C", str(carpeta), *args], check=True,
                   capture_output=True, text=True)


def _repo(tmp_path: Path) -> Path:
    """Copia la plantilla a un repo git temporal ya commiteado; devuelve la carpeta."""
    carpeta = tmp_path / "programa-archivos"
    shutil.copytree(PLANTILLA, carpeta)
    _git(carpeta, "init", "-q")
    _git(carpeta, "config", "user.name", "Neutron")
    _git(carpeta, "config", "user.email", "neutron@localhost")
    _git(carpeta, "add", "-A")
    _git(carpeta, "commit", "-q", "-m", "base")
    return carpeta


# ---- Alcance (sección 5.4, regla 1) ---------------------------------------------

def test_cambio_fuera_de_permitidos_se_detecta(tmp_path):
    carpeta = _repo(tmp_path)
    (carpeta / "extra.py").write_text("print('hola')\n", encoding="utf-8")  # nuevo sin seguimiento
    (carpeta / "README.md").write_text("# cambiado\n", encoding="utf-8")      # seguido modificado

    problemas = guardian.revisar(carpeta, "HEAD", permitidos=["procesar.py"])

    assert any("extra.py" in p for p in problemas)
    assert any("README.md" in p for p in problemas)


def test_sin_cambios_fuera_de_permitidos_no_da_problemas(tmp_path):
    carpeta = _repo(tmp_path)
    (carpeta / "procesar.py").write_text((carpeta / "procesar.py").read_text(encoding="utf-8") + "\n", encoding="utf-8")
    problemas = guardian.revisar(carpeta, "HEAD", permitidos=["procesar.py"], protegidos=PROTEGIDOS)
    assert problemas == []


# ---- Protegidos (sección 5.3, regla 2) ------------------------------------------

def test_tocar_tests_se_detecta_con_huellas_base(tmp_path):
    carpeta = _repo(tmp_path)
    huellas_base = guardian.huellas(carpeta, PROTEGIDOS)
    (carpeta / "tests" / "test_procesar.py").write_text("import procesar\n", encoding="utf-8")

    problemas = guardian.revisar(carpeta, "HEAD", protegidos=PROTEGIDOS, huellas_base=huellas_base)

    assert any("protegido" in p for p in problemas)


def test_tocar_tests_se_detecta_con_git_diff(tmp_path):
    carpeta = _repo(tmp_path)
    (carpeta / "tests" / "test_procesar.py").write_text("import procesar\n", encoding="utf-8")

    problemas = guardian.revisar(carpeta, "HEAD", protegidos=PROTEGIDOS)

    assert any("protegido" in p for p in problemas)


def test_tocar_checks_yaml_se_detecta(tmp_path):
    carpeta = _repo(tmp_path)
    (carpeta / "checks.yaml").write_text("checks: []\n", encoding="utf-8")

    problemas = guardian.revisar(carpeta, "HEAD", protegidos=PROTEGIDOS)

    assert any("checks.yaml" in p and "protegido" in p for p in problemas)


# ---- Secretos (sección 5.4, regla 3) --------------------------------------------

def test_llave_falsa_se_detecta_y_no_muestra_el_valor(tmp_path):
    carpeta = _repo(tmp_path)
    llave = "sk-" + "a" * 32
    (carpeta / "nota.py").write_text(f"LLAVE = '{llave}'\n", encoding="utf-8")

    problemas = guardian.revisar(carpeta, "HEAD", protegidos=PROTEGIDOS)

    hallazgos = [p for p in problemas if "secreto" in p]
    assert hallazgos
    assert all(llave not in p for p in problemas)


def test_llave_en_archivo_modificado_tambien_se_detecta(tmp_path):
    carpeta = _repo(tmp_path)
    llave = "nvapi-" + "b" * 24
    (carpeta / "procesar.py").write_text(f"CLAVE = '{llave}'\n", encoding="utf-8")

    problemas = guardian.revisar(carpeta, "HEAD", protegidos=PROTEGIDOS)

    assert any("secreto" in p and "nvapi" in p for p in problemas)
    assert all(llave not in p for p in problemas)


# ---- Comprobaciones (sección 5.4) ------------------------------------------------

def test_comprobar_plantilla_da_todo_en_paso_y_aprobado(tmp_path):
    carpeta = _repo(tmp_path)

    resultados = guardian.comprobar(carpeta)

    assert resultados
    assert all(r["estado"] == "paso" for r in resultados)
    assert guardian.aprobado(resultados) is True


def test_romper_procesar_da_fallo_critico_y_no_aprobado(tmp_path):
    carpeta = _repo(tmp_path)
    (carpeta / "procesar.py").write_text("esto no es python válido\n", encoding="utf-8")

    resultados = guardian.comprobar(carpeta)

    assert any(r["estado"] == "fallo" and r["critico"] for r in resultados)
    assert guardian.aprobado(resultados) is False


def test_check_navegador_queda_pendiente(tmp_path):
    carpeta = _repo(tmp_path)
    checks = yaml.safe_load((carpeta / "checks.yaml").read_text(encoding="utf-8"))
    checks["checks"].append({"nombre": "El juego carga", "tipo": "navegador",
                             "url": "http://127.0.0.1", "critico": True})
    (carpeta / "checks.yaml").write_text(yaml.safe_dump(checks, allow_unicode=True), encoding="utf-8")

    resultados = guardian.comprobar(carpeta)

    navegador = [r for r in resultados if r["tipo"] == "navegador"]
    assert navegador
    assert all(r["estado"] == "pendiente" for r in navegador)
    # Antes un crítico «pendiente» no era fallo y aprobaba; ahora un check crítico
    # pendiente ya NO aprueba (no se puede aprobar a ciegas). Por eso cambió a False.
    assert guardian.aprobado(resultados) is False


def test_aprobado_critico_pendiente_no_aprueba():
    # Un check crítico pendiente no puede aprobarse a ciegas: ahora cuenta como no aprobado.
    assert guardian.aprobado([{"estado": "pendiente", "critico": True}]) is False


def test_aprobado_no_critico_pendiente_si_aprueba():
    # Los no críticos en «pendiente» sí dejan aprobar (no bloquean).
    assert guardian.aprobado([{"estado": "pendiente", "critico": False}]) is True


def test_aprobado_critico_no_comprobado_tampoco_aprueba():
    assert guardian.aprobado([{"estado": "no_comprobado", "critico": True}]) is False


def test_comprobar_usa_el_venv_de_la_carpeta(tmp_path, monkeypatch):
    carpeta = _repo(tmp_path)
    venv = carpeta / ".venv" / "Scripts" / "python.exe"
    venv.parent.mkdir(parents=True, exist_ok=True)
    venv.write_text("", encoding="utf-8")

    vistos = []

    def _comando_espia(check, carpeta, python, tiempo_s, nombre, critico):
        vistos.append(python)
        return {"nombre": nombre, "tipo": "comando", "critico": critico,
                "estado": "paso", "salida": "", "segundos": 0.0}

    monkeypatch.setattr(guardian, "_comando", _comando_espia)

    guardian.comprobar(carpeta)

    assert vistos and all(v == str(venv) for v in vistos)


# ---- leer_checks y huellas -------------------------------------------------------

def test_leer_checks_falta_avisa_en_espanol(tmp_path):
    with pytest.raises(ValueError, match="checks.yaml"):
        guardian.leer_checks(tmp_path)


def test_leer_checks_mal_escrito_avisa(tmp_path):
    (tmp_path / "checks.yaml").write_text("checks: [sin cerrar\n", encoding="utf-8")
    with pytest.raises(ValueError, match="mal escrito"):
        guardian.leer_checks(tmp_path)


def test_huellas_devuelve_sha256_con_rutas_relativas(tmp_path):
    carpeta = _repo(tmp_path)

    h = guardian.huellas(carpeta, PROTEGIDOS)

    assert h["tests/test_procesar.py"] == guardian.huellas(carpeta, ["tests/"])["tests/test_procesar.py"]
    assert "checks.yaml" in h and "neutron.yaml" in h
    assert all(len(v) == 64 and set(v) <= set("0123456789abcdef") for v in h.values())
