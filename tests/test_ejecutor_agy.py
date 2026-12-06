"""Antigravity CLI como ejecutor (puente/ejecutor_agy.py, 2026-12-05). Sin el agy.exe real: un subprocess falso."""

import json
import subprocess
from pathlib import Path

from puente import ejecutor_agy, laboratorio


def _repo(tmp_path) -> Path:
    repo = tmp_path / "copia"
    repo.mkdir()
    for args in (["init", "-q"], ["config", "user.email", "prueba@ejemplo.invalid"], ["config", "user.name", "prueba"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    (repo / "a.txt").write_text("hola\n", encoding="utf-8")
    (repo / ".git" / "info" / "exclude").write_text(".neutron/\n", encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "base"], cwd=repo, check=True)
    return repo


REAL = subprocess.run


def _solo_agy(falso):
    """Intercepta solo la llamada a agy.exe; los git de opencode.cambios corren de verdad."""
    def run(argv, *a, **k):
        if str(argv[0]).endswith("agy.exe"):
            return falso(argv, **k)
        return REAL(argv, *a, **k)
    return run


def _exe_falso(monkeypatch, tmp_path):
    exe = tmp_path / "agy.exe"
    exe.write_text("", encoding="utf-8")
    monkeypatch.setitem(laboratorio.CONFIG, "agy", {"ruta": str(exe)})
    return exe


def test_lee_el_cupo_y_la_salida_json():
    assert ejecutor_agy.leer_uso("Gemini Models\tWeekly Limit Remaining\t82%\t2026-12-13T00:20:37Z") == 82
    assert ejecutor_agy.leer_uso("Error: Please sign in") is None
    salida = ejecutor_agy.leer_salida('{"status":"SUCCESS","response":"Hecho.","usage":{"input_tokens":10}}')
    assert salida["status"] == "SUCCESS" and salida["usage"]["input_tokens"] == 10
    assert ejecutor_agy.leer_salida("") == {}


def test_argv_fijo_sin_shell_y_el_encargo_en_un_archivo(monkeypatch, tmp_path):
    exe = _exe_falso(monkeypatch, tmp_path)
    linea = ejecutor_agy.argv("agy/gemini-4-hydrogen-high", 600)
    assert linea[0] == str(exe) and "-p" in linea and ".neutron/encargo-agy.md" in linea[2]
    assert linea[linea.index("--mode") + 1] == "accept-edits"       # edita, no corre comandos
    assert linea[-2:] == ["--model", "gemini-4-hydrogen-high"] and "600s" in linea
    assert "--model" not in ejecutor_agy.argv("agy/auto", 600)


def test_ejecutar_escribe_el_encargo_y_devuelve_lo_que_cambio(monkeypatch, tmp_path):
    _exe_falso(monkeypatch, tmp_path)
    repo = _repo(tmp_path)
    vistos = {}

    def correr(argv, cwd=None, env=None, **k):
        vistos["encargo"] = (Path(cwd) / ".neutron" / "encargo-agy.md").read_text(encoding="utf-8")
        vistos["env"] = env
        (Path(cwd) / "a.txt").write_text("hola mundo\n", encoding="utf-8")
        cuerpo = {"status": "SUCCESS", "response": "Cambié a.txt.", "conversation_id": "c1",
                  "usage": {"input_tokens": 1200, "output_tokens": 300}}
        return subprocess.CompletedProcess(argv, 0, stdout=json.dumps(cuerpo), stderr="")
    monkeypatch.setattr(ejecutor_agy.subprocess, "run", _solo_agy(correr))
    monkeypatch.setenv("OPENAI_API_KEY", "no-debe-pasar")
    eventos = []
    r = ejecutor_agy.ejecutar(str(repo), "OBJETIVO: saludar al mundo", "agy/gemini-4-hydrogen-high",
                              al_evento=eventos.append)
    assert "OBJETIVO: saludar al mundo" in vistos["encargo"] and "No corras comandos" in vistos["encargo"]
    assert "OPENAI_API_KEY" not in vistos["env"]
    assert r["error"] is None and r["archivos"] == ["a.txt"] and r["tokens_entrada"] == 1200
    assert r["resumen_ejecutor"] == "Cambié a.txt." and r["sesion"] == "c1"
    assert any("terminó en" in e and "1 archivo" in e for e in eventos)


def test_salida_vacia_o_sin_cambios_es_un_error_con_nombre(monkeypatch, tmp_path):
    _exe_falso(monkeypatch, tmp_path)
    repo = _repo(tmp_path)
    monkeypatch.setattr(ejecutor_agy.subprocess, "run",
                        _solo_agy(lambda argv, **k: subprocess.CompletedProcess(argv, 0, stdout="", stderr="")))
    assert "salida vacía" in ejecutor_agy.ejecutar(str(repo), "x", "agy/auto")["error"]
    monkeypatch.setattr(ejecutor_agy.subprocess, "run", _solo_agy(lambda argv, **k: subprocess.CompletedProcess(
        argv, 0, stdout='{"status":"SUCCESS","response":"Listo."}', stderr="")))
    assert ejecutor_agy.ejecutar(str(repo), "x", "agy/auto")["error"] == "Antigravity no cambió ningún archivo"


def test_la_escalera_lo_salta_sin_cupo_o_bajo_la_reserva(monkeypatch, tmp_path):
    _exe_falso(monkeypatch, tmp_path)
    monkeypatch.setitem(laboratorio.CONFIG["opencode"], "escalera", ["go/x", "agy/gemini-4-hydrogen-high", "deepseek/pago"])
    monkeypatch.setattr(laboratorio, "_tiene_llave", lambda m: True)
    monkeypatch.setattr(laboratorio.opencode, "hay_v2", lambda: True)
    monkeypatch.setattr(laboratorio.apis_extra, "escalones", lambda: [])
    monkeypatch.setattr(ejecutor_agy, "cupo_restante", lambda forzar=False: 82)
    assert "agy/gemini-4-hydrogen-high" in laboratorio.escalera()
    monkeypatch.setattr(ejecutor_agy, "cupo_restante", lambda forzar=False: 10)   # bajo la reserva (15 %)
    assert "agy/gemini-4-hydrogen-high" not in laboratorio.escalera()
    monkeypatch.setattr(ejecutor_agy, "cupo_restante", lambda forzar=False: None)  # sin sesión
    assert "agy/gemini-4-hydrogen-high" not in laboratorio.escalera()


def test_no_es_de_pago():
    from puente import gasto
    assert not gasto.es_pago("agy/gemini-4-hydrogen-high")
