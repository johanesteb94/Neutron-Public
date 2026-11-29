"""audio_libre.py (tablero #147): Openverse con la red simulada (httpx.MockTransport). El código vuelve a comprobar la
licencia de cada resultado, filtra el largo con la duración real y descarga solo por id, con ficha y crédito."""

import json

import httpx
import pytest

from puente import audio_libre as al

ID1 = "eab8a6e2-0ac8-4615-9e0d-ebde30523783"
ID2 = "11111111-2222-3333-4444-555555555555"
ID3 = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"


def _item(ident, licencia="cc0", duracion=3200, url="https://cdn.freesound.org/x.mp3", **extra):
    return {"id": ident, "title": "Deep Whoosh #1", "creator": "Kinoton", "license": licencia,
            "license_version": "1.0", "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
            "attribution": f'"Deep Whoosh #1" by Kinoton ({licencia})', "foreign_landing_url": "https://freesound.org/s/1",
            "url": url, "filetype": "mp3", "provider": "freesound", "duration": duracion, "filesize": 69196,
            "tags": [{"name": "whoosh"}], "mature": False, **extra}


def _cliente(manejador):
    return httpx.Client(transport=httpx.MockTransport(manejador), follow_redirects=True)


def _sin_modelo(prompt):
    raise AssertionError("no debía traducir")


def test_buscar_vuelve_a_comprobar_licencias_y_filtra_largo():
    pedidos = []

    def manejador(req):
        pedidos.append(req.url)
        return httpx.Response(200, json={"result_count": 5, "results": [
            _item(ID1), _item(ID2, licencia="by-nc"), _item(ID3, url="http://inseguro/x.mp3"),
            _item("b" * 8 + "-1111-2222-3333-444444444444", duracion=95000),
            _item("c" * 8 + "-1111-2222-3333-444444444444", mature=True)]})

    r = al.buscar("a whoosh", largo="corto", cliente=_cliente(manejador), modelo_chat=_sin_modelo)
    assert [f["id"] for f in r["resultados"]] == [ID1] and r["descartados"] == 4
    q = dict(pedidos[0].params)
    assert q["license"] == "cc0,pdm,by" and q["page_size"] == "20" and "category" not in q and "length" not in q
    assert "1 de 5" in al.texto_busqueda(r) and ID1 in al.texto_busqueda(r)


def test_musica_y_traduccion():
    pedidos = []

    def manejador(req):
        pedidos.append(dict(req.url.params))
        return httpx.Response(200, json={"result_count": 0, "results": []})

    r = al.buscar("piano tranquilo", tipo="musica", cliente=_cliente(manejador),
                  modelo_chat=lambda p: json.dumps({"ingles": "calm piano"}))
    assert pedidos[0]["q"] == "calm piano music" and r["traducida"]
    assert "No encontré" in al.texto_busqueda(r)


def test_licencias_que_no_se_aceptan():
    with pytest.raises(ValueError, match="nunca NC"):
        al.buscar("a whoosh", licencias=("by-nc",), cliente=_cliente(lambda r: httpx.Response(200, json={})))
    with pytest.raises(ValueError, match="tipo"):
        al.buscar("a whoosh", tipo="video")


def test_limite_de_openverse():
    c = _cliente(lambda r: httpx.Response(429))
    with pytest.raises(al.ErrorOpenverse, match="1000 por día"):
        al.buscar("a whoosh", cliente=c)


def test_descargar_por_id_con_ficha_y_credito(tmp_path):
    vistos = []

    def manejador(req):
        vistos.append(str(req.url))
        if req.url.host == "api.openverse.org":
            return httpx.Response(200, json=_item(ID1))
        return httpx.Response(200, content=b"ID3" + b"\0" * 5000, headers={"content-type": "audio/mpeg"})

    d = al.descargar(ID1, tmp_path, cliente=_cliente(manejador))
    archivo = tmp_path / "deep-whoosh-1-eab8a6e2.mp3"
    assert d["archivo"] == str(archivo) and archivo.stat().st_size > 5000
    assert vistos == [f"{al.API}{ID1}/", "https://cdn.freesound.org/x.mp3"]
    lado = json.loads((tmp_path / (archivo.name + ".json")).read_text(encoding="utf-8"))
    assert lado["licencia"] == "cc0" and lado["openverse_id"] == ID1 and "Kinoton" in lado["atribucion"]
    al.descargar(ID1, tmp_path, cliente=_cliente(manejador))  # el crédito no se repite
    creditos = (tmp_path / "CREDITOS.md").read_text(encoding="utf-8")
    assert creditos.count(ID1) == 1 and "Kinoton" in creditos


def test_descargar_rechaza(tmp_path):
    with pytest.raises(ValueError, match="8-4-4-4-12"):
        al.descargar("../../etc", tmp_path)
    with pytest.raises(ValueError, match="ruta completa"):
        al.descargar(ID1, "relativa")
    nc = _cliente(lambda r: httpx.Response(200, json=_item(ID1, licencia="by-nc-nd")))
    with pytest.raises(al.ErrorOpenverse, match="no cumple"):
        al.descargar(ID1, tmp_path, cliente=nc)

    def html(req):
        if req.url.host == "api.openverse.org":
            return httpx.Response(200, json=_item(ID1))
        return httpx.Response(200, content=b"<html>" * 500, headers={"content-type": "text/html"})
    with pytest.raises(al.ErrorOpenverse, match="no entregó audio"):
        al.descargar(ID1, tmp_path, cliente=_cliente(html))
    assert not list(tmp_path.glob("*.mp3")) and not list(tmp_path.glob("*.parcial"))
