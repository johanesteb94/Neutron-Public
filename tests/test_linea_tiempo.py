"""La línea de tiempo (2026-12-03): commits, tareas de Neutron, vueltas atrás con su «qué falló» y áreas del grafo."""

import subprocess

from puente import linea_tiempo as lt


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=prueba", "-c", "user.email=prueba@ejemplo.invalid",
                    *args], check=True, capture_output=True)


def _repo(tmp_path):
    repo = tmp_path / "demo"
    repo.mkdir()
    _git(repo, "init", "-q")
    (repo / "nucleo.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Primera versión")
    (repo / "nucleo.py").write_text("def f():\n    return 2\n", encoding="utf-8")
    _git(repo, "commit", "-qam", "Cambia el valor")
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    _git(repo, "revert", "--no-commit", "HEAD")
    _git(repo, "commit", "-q", "-m", f"Neutron: vuelve a la versión anterior (deshace {sha[:7]}, «Cambia el valor»)"
         "\n\nQué falló en la nueva: el total salía en cero\n")
    return repo, sha


def test_commits_en_orden_y_la_vuelta_atras_marca_lo_deshecho(tmp_path, monkeypatch):
    repo, sha = _repo(tmp_path)
    monkeypatch.setattr(lt, "_tareas_por_commit", lambda proyecto: {})
    monkeypatch.setattr(lt, "_areas", lambda repo: {"nucleo.py": {"area": "núcleo", "dependen": 9}})
    r = lt.armar(repo, "demo")
    titulos = [p["titulo"] for p in r["pasos"]]
    assert titulos[0] == "Primera versión" and titulos[1] == "Cambia el valor"
    cambio, vuelta = r["pasos"][1], r["pasos"][2]
    assert vuelta["tipo"] == "vuelta" and vuelta["que_fallo"] == "el total salía en cero"
    assert cambio["sha"] == sha and cambio["deshecha"] and cambio["que_fallo"] == "el total salía en cero"
    assert cambio["alcance"] == "alto" and cambio["nucleo"] == ["nucleo.py"]
    texto = lt.texto(r)
    assert "↩" in texto and "qué falló: el total salía en cero" in texto


def test_la_tarea_de_neutron_dice_quien_la_pidio(tmp_path, monkeypatch):
    repo, sha = _repo(tmp_path)
    monkeypatch.setattr(lt, "_tareas_por_commit", lambda proyecto: {
        sha: {"tareas": [41], "titulo": "x", "quien": "chatgpt", "deshecha": False, "que_fallo": ""}})
    monkeypatch.setattr(lt, "_areas", lambda repo: {})
    r = lt.armar(repo, "demo")
    paso = next(p for p in r["pasos"] if p["sha"] == sha)
    assert paso["tipo"] == "neutron" and paso["tareas"] == [41] and not r["con_grafo"]
    assert "pidió 🟩 ChatGPT · tarea 41" in lt.texto(r)


def test_la_pagina_se_escribe_en_la_carpeta_del_mapa(tmp_path, monkeypatch):
    repo, _ = _repo(tmp_path)
    monkeypatch.setattr(lt, "_tareas_por_commit", lambda proyecto: {})
    monkeypatch.setattr(lt, "_areas", lambda repo: {"nucleo.py": {"area": "núcleo", "dependen": 9}})
    r = lt.escribir(repo, "demo")
    pagina = (repo / ".neutron" / "mapa" / "LINEA.html").read_text(encoding="utf-8")
    assert r["html"].endswith("LINEA.html")
    assert "Línea de tiempo de demo" in pagina and "Qué falló:" in pagina and "nucleo.py" in pagina
    assert "<script" not in pagina   # página estática: nada que ejecutar


def test_las_pruebas_no_cuentan_como_entrada():
    assert lt.es_prueba("tests/test_x.py") and lt.es_prueba("src/test_y.py") and not lt.es_prueba("puente/x.py")


def test_explicar_usa_cache_y_sin_modelo_no_rompe(tmp_path, monkeypatch):
    repo, sha = _repo(tmp_path)
    monkeypatch.setattr(lt, "CACHE", tmp_path / "cache")
    from puente import modelos

    def sin_ollama(*a, **k):
        raise ConnectionError("sin Ollama")
    monkeypatch.setattr(modelos, "ollama_chat", sin_ollama)
    assert lt.explicar_paso(repo, {"sha": sha}) == ""
    monkeypatch.setattr(modelos, "ollama_chat", lambda *a, **k: "  Ahora el total  cambia.  ")
    assert lt.explicar_paso(repo, {"sha": sha}) == "Ahora el total cambia."
    monkeypatch.setattr(modelos, "ollama_chat", sin_ollama)
    assert lt.explicar_paso(repo, {"sha": sha}) == "Ahora el total cambia."   # de la caché
