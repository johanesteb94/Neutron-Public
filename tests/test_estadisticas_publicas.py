"""Estadísticas del repositorio público: una toma con datos guionados (sin red), guardar, cada cuánto y el texto."""

import json
from datetime import datetime, timedelta

import pytest

from puente import estadisticas_publicas as ep

RESPUESTAS = {
    "repos/ana/demo": {"stargazers_count": 8, "forks_count": 1, "subscribers_count": 0, "open_issues_count": 0},
    "repos/ana/demo/releases": [
        {"tag_name": "v2", "published_at": "2026-11-30T15:59:00Z",
         "assets": [{"name": "Setup.exe", "download_count": 4}, {"name": "video.mp4", "download_count": 3}]}],
    "repos/ana/demo/traffic/views": {"count": 12, "uniques": 5,
                                     "views": [{"timestamp": "2026-11-29T00:00:00Z", "count": 12, "uniques": 5}]},
    "repos/ana/demo/traffic/clones": {"count": 30, "uniques": 19, "clones": []},
    "repos/ana/demo/traffic/popular/referrers": [{"referrer": "github.com", "count": 7, "uniques": 3}],
}


def test_toma_completa():
    t = ep.tomar("ana/demo", pedir=RESPUESTAS.get)
    assert (t["estrellas"], t["forks"]) == (8, 1)
    assert t["releases"] == [{"tag": "v2", "publicada": "2026-11-30", "descargas": {"Setup.exe": 4, "video.mp4": 3}}]
    assert t["visitas"]["por_dia"] == {"2026-11-29": [12, 5]} and t["clones"]["unicos_14_dias"] == 19
    assert t["llegan_desde"] == {"github.com": 7}


def test_sin_sesion_solo_lo_publico():
    publico = {k: v for k, v in RESPUESTAS.items() if "traffic" not in k}
    t = ep.tomar("ana/demo", pedir=publico.get)
    assert "visitas" not in t and t["releases"][0]["descargas"]["Setup.exe"] == 4


def test_repo_invalido_o_sin_respuesta():
    with pytest.raises(ValueError):
        ep.tomar("no es un repo", pedir=RESPUESTAS.get)
    with pytest.raises(RuntimeError):
        ep.tomar("ana/otro", pedir=RESPUESTAS.get)


def test_guardar_toca_y_texto(tmp_path, monkeypatch):
    archivo = tmp_path / "publico.jsonl"
    assert ep.toca(archivo)
    vieja = ep.tomar("ana/demo", pedir=RESPUESTAS.get)
    vieja["fecha"] = (datetime.now() - timedelta(days=8)).isoformat(timespec="seconds")
    vieja["estrellas"], vieja["releases"][0]["descargas"]["Setup.exe"] = 5, 1
    ep.guardar(vieja, archivo)
    assert ep.toca(archivo)
    ep.guardar(ep.tomar("ana/demo", pedir=RESPUESTAS.get), archivo)
    assert not ep.toca(archivo)
    assert len(archivo.read_text(encoding="utf-8").splitlines()) == 2
    txt = ep.texto(ep.tomas(archivo))
    assert "Estrellas 8 (+3)" in txt and "v2 · Setup.exe: 4 descargas (+3)" in txt and "Clones (14 días): 30" in txt
    json.loads(archivo.read_text(encoding="utf-8").splitlines()[0])


def test_sin_configurar_no_hace_nada(monkeypatch):
    monkeypatch.setattr(ep, "conf", lambda: {})
    assert ep.repo() == "" and ep.tomar_si_toca() == ""
    assert "No está configurado" in ep.texto([])


def test_resumen_para_el_panel_junta_los_dias_sin_repetir(monkeypatch):
    monkeypatch.setattr(ep, "conf", lambda: {"repo": "ana/demo"})
    vieja, nueva = ep.tomar("ana/demo", pedir=RESPUESTAS.get), ep.tomar("ana/demo", pedir=RESPUESTAS.get)
    vieja["releases"] = [{"tag": "v2", "publicada": "2026-11-30", "descargas": {"Setup.exe": 1}}]
    vieja["visitas"]["por_dia"] = {"2026-11-28": [5, 2], "2026-11-29": [3, 1]}   # el 29 estaba a medias
    r = ep.resumen([vieja, nueva])
    assert (r["instalador"], r["otras"], r["cambio"]["instalador"]) == (4, 3, 3)
    assert r["visitas"] == {"dias14": 12, "unicos14": 5, "acumulado": 17, "desde": "2026-11-28"}
    assert ep.resumen([]) == {"repo": "ana/demo", "fecha": ""}


def test_ruta_del_repositorio_exige_origen_local(monkeypatch):
    from fastapi.testclient import TestClient

    from puente.panel import app
    monkeypatch.setattr(ep, "resumen", lambda: {"repo": "", "fecha": ""})
    c = TestClient(app, base_url="http://127.0.0.1")
    assert c.get("/api/repositorio").status_code == 403
    assert c.get("/api/repositorio", headers={"X-Orq": "1"}).json()["repo"] == ""
