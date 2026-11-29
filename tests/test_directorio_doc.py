"""El directorio se pone al día con un modelo local: hechos del código, redacción del modelo, validación del código."""

import subprocess
from pathlib import Path

import pytest

from puente import directorio_doc as dd


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "p"
    (r / "puente").mkdir(parents=True)
    (r / "directorio").mkdir()
    (r / "skill" / "x" / "data").mkdir(parents=True)
    (r / "puente" / "viejo.py").write_text('"""Lo viejo."""\n', encoding="utf-8")
    (r / "puente" / "nuevo.py").write_text('"""Habla con Ollama."""\nfrom . import viejo\n\ndef hola():\n    pass\n',
                                           encoding="utf-8")
    (r / "notas.md").write_text("# Notas del día\n", encoding="utf-8")
    for n in ("a.csv", "b.csv"):
        (r / "skill" / "x" / "data" / n).write_text("x\n", encoding="utf-8")
    (r / "directorio" / "README.md").write_text("La lista de archivos cubiertos está en `archivos.txt` (2026-11-04).\n",
                                                encoding="utf-8")
    (r / "directorio" / "archivos.txt").write_text("puente/viejo.py\npuente/borrado.py\n", encoding="utf-8")
    (r / "directorio" / "puente.md").write_text("# puente\n\n- `puente/viejo.py` — lo viejo.\n- `puente/borrado.py` — ya no.\n",
                                                encoding="utf-8")
    (r / "directorio" / "documentos-y-configuracion.md").write_text("# docs\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=r, check=True)
    return r


def test_pendientes(repo):
    p = dd.pendientes(repo)
    assert set(p["nuevos"]) == {"puente/nuevo.py", "notas.md", "skill/x/data/a.csv", "skill/x/data/b.csv"}
    assert p["quitados"] == ["puente/borrado.py"]


def test_actualizar_con_el_modelo_y_sin_el(repo):
    def chat(prompt):
        assert "Habla con Ollama" in prompt and "puente/viejo.py" in prompt   # los hechos: propósito y qué usa
        return '{"linea": "Habla con Ollama y usa `puente/viejo.py` para lo de antes."}'
    r = dd.actualizar(repo, chat=chat, hoy_fecha="2026-11-23")
    assert r["del_modelo"] == 1 and r["carpetas_de_datos"] == 1 and r["quitadas"] == 1
    puente = (repo / "directorio" / "puente.md").read_text(encoding="utf-8")
    assert "`puente/borrado.py`" not in puente and "## Agregado el 2026-11-23" in puente
    assert "- `puente/nuevo.py` — Habla con Ollama y usa `puente/viejo.py` para lo de antes. [m]" in puente
    docs = (repo / "directorio" / "documentos-y-configuracion.md").read_text(encoding="utf-8")
    assert "- `notas.md` — Notas del día" in docs and "`skill/x/data/` — 2 archivos" in docs
    assert "puente/nuevo.py" in (repo / "directorio" / "archivos.txt").read_text(encoding="utf-8")
    assert "(2026-11-23)" in (repo / "directorio" / "README.md").read_text(encoding="utf-8")


def test_si_el_modelo_inventa_un_archivo_se_usa_el_proposito(repo):
    r = dd.actualizar(repo, chat=lambda p: '{"linea": "Usa `puente/fantasma.py` para todo lo importante."}')
    puente = (repo / "directorio" / "puente.md").read_text(encoding="utf-8")
    assert r["del_modelo"] == 0 and "- `puente/nuevo.py` — Habla con Ollama." in puente and "fantasma" not in puente


def test_sin_directorio_no_hace_nada(tmp_path):
    with pytest.raises(ValueError):
        dd.actualizar(Path(tmp_path))


def test_solo_quita_la_linea_del_archivo_no_las_que_lo_mencionan(repo):
    (repo / "directorio" / "puente.md").write_text(
        "# puente\n\n- `puente/borrado.py` — ya no.\n- `puente/viejo.py` — lee `puente/borrado.py` al arrancar.\n",
        encoding="utf-8")
    dd.actualizar(repo, chat=lambda p: "no es json")
    puente = (repo / "directorio" / "puente.md").read_text(encoding="utf-8")
    assert "- `puente/borrado.py` — ya no." not in puente
    assert "- `puente/viejo.py` — lee `puente/borrado.py` al arrancar." in puente
