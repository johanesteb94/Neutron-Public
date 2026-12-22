"""Voces propias (puente/voz_referencia.py, #179): permiso obligatorio, audio útil y narración marcada como sintética."""

import base64
import math
import wave
from array import array
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from puente import voz_local, voz_referencia as vr
from tests import test_voz_local as base

_qwen_falso, local, voz_instalada = base._qwen_falso, base.local, base.voz_instalada   # las mismas fixtures

TEXTO = "Esta es una frase de prueba que dura unos diez segundos y dice exactamente lo que se oye en el audio."


def _wav(ruta, segundos=10.0, volumen=0.3):
    n = int(24000 * segundos)
    with wave.open(str(ruta), "wb") as w:
        w.setparams((1, 2, 24000, n, "NONE", ""))
        w.writeframes(array("h", (int(32767 * max(-1, min(1, volumen * math.sin(i / 20)))) for i in range(n))).tobytes())


def _copia(argv, **_):
    """FFmpeg de mentira: deja la entrada tal cual en la salida."""
    Path(argv[-1]).write_bytes(Path(argv[argv.index("-i") + 1]).read_bytes())
    return SimpleNamespace(returncode=0, stdout="", stderr="")


def _audio(tmp_path, **k):
    _wav(tmp_path / "a.wav", **k)
    return (tmp_path / "a.wav").read_bytes()


def test_agregar_listar_y_borrar(tmp_path):
    r = vr.agregar("Mi Voz Ñandú", _audio(tmp_path), TEXTO, "propia", confirmo=True, correr=_copia)
    assert r == {"id": "ref-mi-voz-nandu", "nombre": "Mi Voz Ñandú", "segundos": 10.0}
    assert voz_local.todas_las_voces()["ref-mi-voz-nandu"]["motor"] == "qwen"
    with pytest.raises(ValueError, match="Ya hay una voz"):
        vr.agregar("mi voz ñandu", _audio(tmp_path), TEXTO, "propia", confirmo=True, correr=_copia)
    assert vr.borrar(r["id"]) and vr.listar() == {} and not vr.borrar(r["id"])
    assert not vr.borrar("../..") and not vr.borrar("")


@pytest.mark.parametrize("cambio, dice", [
    ({"confirmo": False}, "permiso"), ({"permiso": "otra"}, "de quién"), ({"permiso": "autorizada"}, "de quién"),
    ({"texto": "corto"}, "exactamente"), ({"nombre": "¿?"}, "letras o números"), ({"audio": b""}, "vacío"),
    ({"segundos": 2}, "se necesitan"), ({"volumen": 0.005}, "Casi no se oye"), ({"volumen": 3}, "saturado"),
    ({"texto": TEXTO * 5}, "no parece"),
])
def test_rechaza_lo_que_no_sirve_y_no_deja_nada(tmp_path, cambio, dice):
    sonido = {k: cambio.pop(k) for k in ("segundos", "volumen") if k in cambio}
    datos = {"nombre": "Ana", "audio": _audio(tmp_path, **sonido), "texto": TEXTO, "permiso": "propia", "confirmo": True}
    with pytest.raises(ValueError, match=dice):
        vr.agregar(**(datos | cambio), correr=_copia)
    assert vr.listar() == {}


def test_hablar_imita_su_audio_y_queda_marcada_como_sintetica(voz_instalada, tmp_path, monkeypatch):
    _qwen_falso(voz_instalada)
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: 3.5)
    vid = vr.agregar("Ana", _audio(tmp_path), TEXTO, "autorizada", "Ana Ruiz", True, correr=_copia)["id"]
    assert vid in voz_local.estado()["voces"] and voz_local.estado()["por_omision"] == "lola"
    vistos = []

    def correr(argv, **_):
        vistos.append(argv)
        Path(argv[argv.index("--salida") + 1] if "--salida" in argv else argv[-1]).write_bytes(b"x")
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    r = voz_local.hablar("Hola a todos.", tmp_path / "n.wav", voz=vid, correr=correr)
    assert r["ok"] and "sintética" in r["credito"] and "Ana Ruiz" in r["credito"]
    assert vistos[0][vistos[0].index("--referencia") + 1] == str(vr.CARPETA / vid / "voz.wav")
    assert f"comment={r['credito']}" in vistos[1] and "sintética" in (tmp_path / "n.wav.json").read_text("utf-8")


def test_con_la_tarjeta_ocupada_no_habla_otra_voz(voz_instalada, tmp_path, monkeypatch):
    _qwen_falso(voz_instalada)
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: 0.6)
    vid = vr.agregar("Ana", _audio(tmp_path), TEXTO, "propia", confirmo=True, correr=_copia)["id"]
    r = voz_local.hablar("Hola.", tmp_path / "n.wav", voz=vid, correr=lambda *a, **k: pytest.fail("no debía correr"))
    assert not r["ok"] and "no la cambio por otra voz" in r["error"]


def test_rutas_del_estudio(tmp_path, monkeypatch):
    from puente.panel import app
    monkeypatch.setattr(vr, "_ffmpeg", lambda origen, destino, filtro, correr: destino.write_bytes(origen.read_bytes()))
    c, x = TestClient(app, base_url="http://127.0.0.1"), {"X-Orq": "1"}
    cuerpo = {"nombre": "Ana", "audio": base64.b64encode(_audio(tmp_path)).decode(), "texto": TEXTO,
              "permiso": "propia", "confirmo": True}
    assert c.post("/api/estudio/voz/propia", json=cuerpo).status_code == 403
    assert "permiso" in c.post("/api/estudio/voz/propia", json=cuerpo | {"confirmo": "true"}, headers=x).json()["detail"]
    assert c.post("/api/estudio/voz/propia", json=cuerpo, headers=x).json()["id"] == "ref-ana"
    datos = c.get("/api/estudio/voz", headers=x).json()
    assert datos["propias"][0]["nombre"] == "Ana" and "Autorizo" in datos["frase"]
    assert c.post("/api/estudio/voz/propia/borrar", json={"id": "ref-ana"}, headers=x).json() == {"ok": True}
    assert c.post("/api/estudio/voz/propia/borrar", json={"id": "ref-ana"}, headers=x).status_code == 404


def test_el_mcp_usa_las_voces_pero_no_las_agrega():
    import asyncio

    import servidor_mcp
    r = asyncio.run(servidor_mcp.voz_local(accion="agregar"))
    assert "accion" in r and vr.listar() == {}
