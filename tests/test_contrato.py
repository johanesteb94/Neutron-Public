"""contrato.py: ¿el ejecutor cumplió su contrato? Repos de git en tmp_path, sin modelo ni red."""

import shutil
import subprocess

import pytest

from puente import contrato

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="sin git")

ENCARGO = """OBJETIVO: algo.

ARCHIVOS PERMITIDOS: puente/uno.py, tests/test_uno.py (nuevo)
NO TOCAR: todo lo demás.

VERIFICACIÓN: python -m pytest -q tests/test_uno.py
"""


def _git(repo, *args):
    r = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return r.stdout.strip()


def _repo(tmp_path):
    repo = tmp_path / "r"
    (repo / "puente").mkdir(parents=True)
    (repo / "puente" / "uno.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "puente" / "dos.py").write_text("y = 1\n", encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=t", "add", ".")
    _git(repo, "-c", "user.email=a@b", "-c", "user.name=t", "commit", "-qm", "base")
    return repo, _git(repo, "rev-parse", "HEAD")


def _tarea(repo, base, especificacion=ENCARGO, **otros):
    t = {"especificacion": especificacion, "directorio": str(repo), "base": base, "estado": "por_revisar",
         "modo": "desarrollo", "rama": "neutron/tarea-1"}
    t.update(otros)
    return t


def test_permitidos():
    assert contrato.permitidos(ENCARGO) == ["puente/uno.py", "tests/test_uno.py"]
    assert contrato.permitidos("**ARCHIVOS PERMITIDOS:** `a.py`; b/*.js y c.md.") == ["a.py", "b/*.js", "c.md"]
    assert contrato.permitidos("haz algo bonito") is None
    # Lo de los intentos anteriores no cuenta.
    assert contrato.permitidos("ARCHIVOS PERMITIDOS: a.py\n\n## Intento anterior\nARCHIVOS PERMITIDOS: z.py") == ["a.py"]


def test_dentro_de_lo_permitido_es_bien(tmp_path):
    repo, base = _repo(tmp_path)
    (repo / "puente" / "uno.py").write_text("x = 2\n", encoding="utf-8")
    (repo / "tests").mkdir()
    (repo / "tests" / "test_uno.py").write_text("def test_x():\n    pass\n", encoding="utf-8")
    (repo / ".neutron").mkdir()
    (repo / ".neutron" / "paquete.md").write_text("contexto\n", encoding="utf-8")
    r = contrato.revisar(_tarea(repo, base))
    assert r["nivel"] == "bien" and sorted(r["cambiados"]) == ["puente/uno.py", "tests/test_uno.py"]
    assert contrato.texto(r).startswith("Cumplió su contrato: tocó 2 archivo(s)")


def test_tocar_otro_archivo_pide_revisar(tmp_path):
    repo, base = _repo(tmp_path)
    (repo / "puente" / "uno.py").write_text("x = 2\n", encoding="utf-8")
    (repo / "puente" / "dos.py").write_text("y = 2\n", encoding="utf-8")
    r = contrato.revisar(_tarea(repo, base))
    assert r["nivel"] == "revisar"
    assert contrato.texto(r) == "Revisa esto antes: Tocó puente/dos.py, que no estaba entre sus archivos permitidos."


def test_tocar_el_archivo_de_otro_segmento_de_la_obra_rompe(tmp_path):
    repo, base = _repo(tmp_path)
    (repo / "puente" / "uno.py").write_text("x = 2\n", encoding="utf-8")
    (repo / "puente" / "dos.py").write_text("y = 2\n", encoding="utf-8")
    obra = {"nombre": "o", "segmentos": [{"id": "a", "archivos": ["puente/uno.py"]},
                                         {"id": "b", "archivos": ["puente/dos.py"]}]}
    r = contrato.revisar(_tarea(repo, base), obra=obra, segmento="a", nota="hice uno.py")
    assert r["nivel"] == "rompe"
    assert contrato.texto(r).startswith("No lo traigas: Tocó puente/dos.py, que es del segmento «b»")


def test_segmento_sin_nota_cortado_y_sin_verificacion(tmp_path):
    repo, base = _repo(tmp_path)
    (repo / "puente" / "uno.py").write_text("x = 2\n", encoding="utf-8")
    sin_verif = "ARCHIVOS PERMITIDOS: puente/uno.py\n"
    eventos = [{"texto": "⛔ presupuesto agotado: se pasó del máximo de 15 turnos"}]
    obra = {"nombre": "o", "segmentos": [{"id": "a", "archivos": ["puente/uno.py"]}]}
    r = contrato.revisar(_tarea(repo, base, sin_verif), eventos, obra, "a", nota="")
    textos = " ".join(h["texto"] for h in r["hallazgos"])
    assert r["nivel"] == "revisar"
    assert "VERIFICACIÓN" in textos and "presupuesto" in textos and "no dejó su nota" in textos


def test_sin_cambios_y_sin_contrato(tmp_path):
    repo, base = _repo(tmp_path)
    r = contrato.revisar(_tarea(repo, base, "arregla el botón"))
    assert r["nivel"] == "revisar" and "No entregó cambios" in contrato.texto(r)
    (repo / "puente" / "dos.py").write_text("y = 2\n", encoding="utf-8")
    r = contrato.revisar(_tarea(repo, base, "arregla el botón"))
    assert r["nivel"] == "bien" and r["permitidos"] is None
    assert "no declara archivos permitidos" in contrato.texto(r)
    # Una tarea de «información» no tiene por qué cambiar nada.
    (repo / "puente" / "dos.py").write_text("y = 1\n", encoding="utf-8")
    assert contrato.revisar(_tarea(repo, base, "explícame", modo="informacion"))["nivel"] == "bien"


def test_de_tarea_sin_copia_de_trabajo_se_dice(monkeypatch):
    from puente import registro
    monkeypatch.setattr(registro, "conectar", lambda: None)
    monkeypatch.setattr(registro, "tarea", lambda con, tid: {"id": tid, "rama": None, "especificacion": ""})
    with pytest.raises(ValueError, match="ya no tiene su copia de trabajo"):
        contrato.de_tarea(7)
    monkeypatch.setattr(registro, "tarea", lambda con, tid: None)
    with pytest.raises(ValueError, match="No encuentro la tarea 7"):
        contrato.de_tarea(7)
