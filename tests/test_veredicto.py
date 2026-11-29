"""veredicto.py: una sola voz (tablero #137). Sin red ni modelo."""

import pytest

from puente import veredicto as vd


def test_sin_hallazgos_es_una_linea():
    v = vd.juntar([], "la tarea 3 no rompe nada de lo que se puede comprobar.")
    assert v["nivel"] == "bien"
    assert vd.texto(v) == "Puedes traerlo: la tarea 3 no rompe nada de lo que se puede comprobar."


def test_una_dependencia_vulnerable_dice_no_lo_traigas_con_el_detalle_plegado():
    hallazgos = vd._de_dependencias(["npm: express@4.17.1"],
                                    ["express 4.17.1: 2 vulnerabilidades conocidas (GHSA-a, GHSA-b)"])
    hallazgos += vd._de_verificacion({"estado": "paso", "comando": "pytest"})
    v = vd.juntar(hallazgos)
    t = vd.texto(v)
    assert v["nivel"] == "rompe"
    assert t.startswith("No lo traigas: express 4.17.1: 2 vulnerabilidades conocidas (GHSA-a, GHSA-b) "
                        "(y 1 cosa(s) más en el detalle)")
    assert "Ver detalles:" in t and "⚠ [dependencias] Agrega dependencias que hay que aprobar" in t


def test_el_peor_gana_y_va_primero():
    imp = {"hallazgos": [
        {"archivo": "a.py", "simbolo": "f", "tipo": "cambiada", "antes": "def f(a)", "despues": "def f(a, b)",
         "usan": [{"archivo": "b.py", "linea": 3}]},
        {"archivo": "a.py", "simbolo": "g", "tipo": "quitada", "antes": "def g()", "despues": "",
         "usan": [{"archivo": "c.py", "linea": 9}]}]}
    v = vd.juntar(vd._de_impacto(imp) + vd._de_contrato({"hallazgos": [
        {"nivel": "revisar", "texto": "Tocó x.py, que no estaba entre sus archivos permitidos."}]}))
    assert v["nivel"] == "rompe" and v["hallazgos"][0]["pieza"] == "impacto"
    assert v["cabeza"].startswith("No lo traigas: «g» de a.py se quita y todavía lo usa c.py.")
    assert "(def f(a) → def f(a, b))" in vd.texto(v)


def test_pruebas_y_secretos():
    assert vd._de_verificacion(None)[0]["nivel"] == "revisar"
    assert vd._de_verificacion({"estado": "fallo", "comando": "pytest -q"})[0]["nivel"] == "rompe"
    assert vd._de_verificacion({"estado": "paso"}) == []
    s = vd._de_secretos([{"archivo": "app.py", "linea": 4, "tipo": "una llave «sk-…»"}])
    assert s[0]["nivel"] == "rompe" and "app.py:4" in s[0]["texto"] and ".env" in s[0]["texto"]
    assert vd._de_dependencias([], ["x"]) == []


def test_proyecto_sin_historia_comun_no_se_trae(monkeypatch, tmp_path):
    from puente import aislamiento, privacidad
    monkeypatch.setattr(privacidad, "proyectos", lambda: {"p": {"ruta_abs": str(tmp_path)}})
    monkeypatch.setattr(aislamiento, "ruta_dev", lambda proyecto, repo=None: tmp_path)

    def sin_base(repo):
        raise RuntimeError("git diff --name-only main...neutron/dev: fatal: main...neutron/dev: no merge base")

    monkeypatch.setattr(aislamiento, "pendiente_en_dev", sin_base)
    v = vd.de_proyecto("p")
    assert v["nivel"] == "rompe" and "ya no comparte historia" in v["cabeza"]
    monkeypatch.setattr(aislamiento, "pendiente_en_dev", lambda repo: {"archivos": [], "commits": []})
    assert vd.de_proyecto("p")["cabeza"] == "Puedes traerlo: la zona de pruebas no tiene nada nuevo para tu proyecto."
    with pytest.raises(ValueError, match="No conozco"):
        vd.de_proyecto("otro")


def test_equipo_sin_computername_pregunta_a_windows(monkeypatch):
    import platform

    from puente import privacidad
    monkeypatch.delenv("COMPUTERNAME", raising=False)
    monkeypatch.setattr(platform, "node", lambda: "oficina-1.uni.local")
    assert privacidad.equipo() == "OFICINA-1"
    monkeypatch.setenv("COMPUTERNAME", "PORTATIL")
    assert privacidad.equipo() == "PORTATIL"
