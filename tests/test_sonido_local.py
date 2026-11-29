"""sonido_local.py (tablero #146): Earshot como programa aparte, con argv fijo y validado, y el pedido en español
traducido por un modelo local que el código valida. Earshot y el modelo se reemplazan por respuestas guionadas; la
prueba real corre solo si Earshot está instalado en este equipo."""

import json
import subprocess

import pytest

from puente import sonido_local as sl


class _Modelo:
    def __init__(self, ingles):
        self.ingles, self.prompts = ingles, []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return json.dumps({"ingles": self.ingles})


@pytest.fixture
def instalado(tmp_path, monkeypatch):
    exe = tmp_path / "earshot.exe"
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(sl, "estado", lambda: {"instalado": True, "carpeta": str(tmp_path), "earshot": str(exe)})
    return exe


def test_ingles_pasa_tal_cual_y_espanol_se_traduce():
    m = _Modelo("a soft success chime")
    assert sl.a_ingles("a soft whoosh", m) == {"texto": "a soft whoosh", "traducido": False, "error": ""}
    assert sl.a_ingles("whoosh/long", m)["texto"] == "whoosh/long" and not m.prompts
    r = sl.a_ingles("un sonido suave de éxito", m)
    assert r == {"texto": "a soft success chime", "traducido": True, "error": ""}
    assert "<<<\nun sonido suave de éxito\n>>>" in m.prompts[0]


def test_traduccion_que_no_sirve_se_descarta():
    assert "no sirve" in sl.a_ingles("pasos en grava", _Modelo("pasos; rm -rf /"))["error"]
    assert "no sirve" in sl.a_ingles("pasos en grava", _Modelo("-o C:/Windows/x.wav"))["error"]
    assert "no sirve" in sl.a_ingles("pasos en grava", _Modelo(" ".join(["step"] * 25)))["error"]
    assert "no tradujo" in sl.a_ingles("pasos", lambda p: "nada de json")["error"]
    assert "1 a 300" in sl.a_ingles("", _Modelo("x"))["error"]


def test_argv_fijo_y_validado(instalado, tmp_path):
    salida = tmp_path / "out" / "paso.wav"
    argv = sl.argv_efecto("a footstep on gravel", salida, duracion=2, variantes=3, semilla=5)
    assert argv == [str(instalado), "make", "a footstep on gravel", "-o", str(salida), "--json", "--seed", "5",
                    "--n", "3", "--dur", "2"]
    assert sl.argv_efecto("whoosh/long", salida)[2:5] == ["whoosh", "--sound", "whoosh/long"]
    with pytest.raises(ValueError, match="frase corta en inglés"):
        sl.argv_efecto("--spec x.json", salida)
    with pytest.raises(ValueError, match="ruta completa"):
        sl.argv_efecto("a click", "paso.wav")
    with pytest.raises(ValueError, match="terminar en"):
        sl.argv_efecto("a click", tmp_path / "x.exe")
    with pytest.raises(ValueError, match="variantes"):
        sl.argv_efecto("a click", salida, variantes=9)
    with pytest.raises(ValueError, match="duración"):
        sl.argv_efecto("a click", salida, duracion=500)


def test_sin_instalar_lo_dice(monkeypatch, tmp_path):
    monkeypatch.setattr(sl, "estado", lambda: {"instalado": False, "carpeta": None, "earshot": None})
    with pytest.raises(RuntimeError, match="no están instalados"):
        sl.argv_efecto("a click", tmp_path / "c.wav")


def test_efecto_lee_el_json_y_marca_lo_aproximado(instalado, tmp_path):
    salida = tmp_path / "s" / "alarma.wav"
    vistos = {}

    def correr(argv, **kw):
        vistos.update(argv=argv, env=kw["env"], cwd=kw["cwd"])
        salida.write_bytes(b"RIFF")
        datos = {"summary": "alarma.wav: timer/done (0.8 s)\nalso (the pick is a guess: earshot makes no fire alarm; "
                            "timer/done is only the nearest sound it has): beep/a, beep/b", "sound": "timer/done",
                 "files": ["alarma.wav"], "also": ["beep/a", "beep/b"], "unknown": [],
                 "takes": [{"checks": {"warnings": ["clip at 0.2 s"]}}]}
        return subprocess.CompletedProcess(argv, 0, "aviso previo\n" + json.dumps(datos), "")

    r = sl.efecto("una alarma de incendio", salida, correr=correr, modelo_chat=_Modelo("a fire alarm"))
    assert r["ok"] and r["archivos"] == [str(salida.resolve())] and r["sonido"] == "timer/done"
    assert r["aproximado"] and r["traducido"] and r["pedido_en"] == "a fire alarm" and r["avisos"] == ["clip at 0.2 s"]
    assert vistos["env"]["EARSHOT_OFFLINE"] == "1" and vistos["cwd"] == str(salida.parent)
    t = sl.texto(r)
    assert "Lo pedí como: «a fire alarm»" in t and "más parecido" in t and "beep/a" in t


def test_efecto_que_falla_lo_dice(instalado, tmp_path):
    def correr(argv, **kw):
        return subprocess.CompletedProcess(argv, 1, "", "Traceback ... boom")
    r = sl.efecto("a click", tmp_path / "c.wav", correr=correr)
    assert not r["ok"] and "boom" in r["error"]
    assert sl.texto(r).startswith("No salió el sonido")


def test_instalar_fija_commit_y_versiones(tmp_path, monkeypatch):
    guardado = {}
    monkeypatch.setattr(sl, "_uv", lambda: "uv")
    monkeypatch.setattr(sl, "guardar_paquete", lambda n, d: guardado.update({n: d}))
    llamadas = []

    def correr(argv, **kw):
        llamadas.append((argv, kw["env"]["UV_CACHE_DIR"]))
        return subprocess.CompletedProcess(argv, 0, "", "")

    destino = tmp_path / "sonido"
    r = sl.instalar(destino, correr=correr)
    assert r["ok"], r
    instalar = llamadas[-1][0]
    assert f"earshot @ git+{sl.REPO}@{sl.COMMIT}" in instalar and all(d in instalar for d in sl.DEPENDENCIAS)
    assert all("==" in d for d in sl.DEPENDENCIAS) and llamadas[0][1] == str(destino / "uv-cache")
    assert guardado["sonido"]["commit"] == sl.COMMIT


@pytest.mark.skipif(not sl.estado()["instalado"], reason="Earshot no está instalado en este equipo")
def test_earshot_de_verdad(tmp_path):
    r = sl.efecto("a soft whoosh", tmp_path / "w.wav")
    assert r["ok"], r
    assert r["sonido"].startswith(("whoosh", "swoosh")) and (tmp_path / "w.wav").stat().st_size > 1000
