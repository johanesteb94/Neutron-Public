"""El resumen del proyecto (memoria compartida): hechos del código, redacción local, archivos inventados fuera."""

import json
import subprocess

import pytest

from puente import resumen_proyecto as rp


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "p"
    r.mkdir()
    (r / "README.md").write_text("# Mi app\nUna app para que los tenderos lleven sus cuentas.\n", encoding="utf-8")
    (r / "app.py").write_text("import util\nif __name__ == '__main__':\n    pass\n", encoding="utf-8")
    (r / "util.py").write_text("X = 1\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=r, check=True)
    return r


def _chat(prompt):
    assert "tenderos" in prompt and "app.py" in prompt          # los hechos: documentos y mapa
    secciones = {s: f"Texto de {s}." for s in rp.SECCIONES}
    secciones["como_esta_armado"] = "Arranca en `app.py` y usa `inventado.py`."
    return json.dumps({**secciones, "corto": "Una app de cuentas para tenderos."})


def test_escribe_en_neutron_si_no_hay_directorio_y_quita_lo_inventado(repo):
    r = rp.escribir(repo, chat=_chat, hoy="2026-11-23", nombre="tienda")
    texto = (repo / ".neutron" / "PROYECTO.md").read_text(encoding="utf-8")
    assert r["ruta"].endswith("PROYECTO.md") and texto.startswith("# tienda: resumen del proyecto")
    assert "> Una app de cuentas para tenderos." in texto and "## Qué se quiere lograr" in texto
    assert "`app.py`" in texto and "inventado.py" not in texto and "«no consta»" in texto


def test_con_directorio_va_a_directorio(repo):
    (repo / "directorio").mkdir()
    (repo / "directorio" / "README.md").write_text("# Directorio\n", encoding="utf-8")
    rp.escribir(repo, chat=_chat)
    assert (repo / "directorio" / "PROYECTO.md").is_file()


def test_el_corto_para_los_encargos(repo):
    rp.escribir(repo, chat=_chat)
    corto = rp.corto(repo)
    assert corto.startswith("Una app de cuentas para tenderos.") and "Objetivo: Texto de objetivo." in corto
    assert "Estilo: Texto de estilo." in corto and ".neutron/PROYECTO.md" in corto and len(corto) < 1100


def test_sin_resumen_el_corto_es_vacio(repo):
    assert rp.corto(repo) == ""


def test_si_el_modelo_no_da_json_avisa(repo):
    with pytest.raises(RuntimeError):
        rp.redactar(repo, chat=lambda p: "no sé")
