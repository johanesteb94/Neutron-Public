"""imagen_libre.py: Openverse (imágenes) con la red simulada. El código vuelve a comprobar la licencia, reconoce el
archivo por sus bytes y rechaza el SVG que trae código."""

import json

import httpx
import pytest

from puente import imagen_libre as il

ID1 = "eab8a6e2-0ac8-4615-9e0d-ebde30523783"
ID2 = "11111111-2222-3333-4444-555555555555"
ID3 = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 4000
SVG_BIEN = (b'<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10">'
            b'<rect width="5" height="5"/></svg>')


def _item(ident, licencia="cc0", url="https://live.staticflickr.com/x.png", filetype="png", **extra):
    return {"id": ident, "title": "Montaña al amanecer", "creator": "Ana", "license": licencia,
            "license_version": "1.0", "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
            "attribution": f"Montaña by Ana ({licencia})", "foreign_landing_url": "https://flickr.com/p/1",
            "url": url, "filetype": filetype, "provider": "flickr", "category": "photograph", "width": 1024,
            "height": 682, "thumbnail": f"https://api.openverse.org/v1/images/{ident}/thumb/", "tags": [{"name": "m"}],
            "mature": False, **extra}


def _cliente(manejador):
    return httpx.Client(transport=httpx.MockTransport(manejador), follow_redirects=True)


def test_buscar_filtra_y_pasa_los_filtros_que_si_sirven():
    pedidos = []

    def manejador(req):
        pedidos.append(dict(req.url.params))
        return httpx.Response(200, json={"result_count": 5, "results": [
            _item(ID1), _item(ID2, licencia="by-nd"), _item(ID3, url="http://inseguro/x.png"),
            _item("b" * 8 + "-1111-2222-3333-444444444444", unstable__sensitivity=["sensitive_text"]),
            _item("c" * 8 + "-1111-2222-3333-444444444444", filetype="tiff")]})

    r = il.buscar("montaña", tipo="foto", forma="vertical", cliente=_cliente(manejador),
                  modelo_chat=lambda p: json.dumps({"ingles": "mountain"}))
    assert [f["id"] for f in r["resultados"]] == [ID1] and r["descartados"] == 4
    assert pedidos[0]["category"] == "photograph" and pedidos[0]["aspect_ratio"] == "tall"
    assert pedidos[0]["license"] == "cc0,pdm,by" and pedidos[0]["q"] == "mountain"
    texto = il.texto_busqueda(r)
    assert "PNG 1024×682" in texto and ID1 in texto


def test_buscar_rechaza_filtros_y_licencias():
    with pytest.raises(ValueError, match="tipo"):
        il.buscar("x", tipo="video")
    with pytest.raises(ValueError, match="forma"):
        il.buscar("x", forma="redonda")
    with pytest.raises(ValueError, match="nunca NC"):
        il.buscar("x", licencias=("by-nc",))


def test_formato_real_por_bytes():
    assert il.formato_real(PNG) == "png"
    assert il.formato_real(b"\xff\xd8\xff\xe0abc") == "jpg"
    assert il.formato_real(b"GIF89a....") == "gif"
    assert il.formato_real(b"RIFF\0\0\0\0WEBPVP8 ") == "webp"
    assert il.formato_real(SVG_BIEN) == "svg"
    assert il.formato_real(b"<html><body>no</body></html>") == ""


@pytest.mark.parametrize("svg,motivo", [
    (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "script"),
    (b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', "onload"),
    (b'<svg xmlns="http://www.w3.org/2000/svg"><foreignObject/></svg>', "foreignobject"),
    (b'<!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg"/>', "DOCTYPE"),
    (b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:x="http://www.w3.org/1999/xlink">'
     b'<image x:href="https://otro.sitio/a.png"/></svg>', "otro sitio"),
    (b'<svg xmlns="http://www.w3.org/2000/svg"><style>@import url(https://x/y.css);</style></svg>', "fuera"),
    (b'<svg xmlns="http://www.w3.org/2000/svg"><a href="javascript:alert(1)"/></svg>', "otro sitio"),
])
def test_svg_con_codigo_se_rechaza(svg, motivo):
    assert motivo.lower() in il.svg_seguro(svg).lower()


def test_svg_limpio_pasa():
    assert il.svg_seguro(SVG_BIEN) == ""
    assert il.svg_seguro(b'<svg xmlns="http://www.w3.org/2000/svg"><use href="#a"/></svg>') == ""


def test_descargar_por_id_con_ficha_y_credito(tmp_path):
    vistos = []

    def manejador(req):
        vistos.append(str(req.url))
        if req.url.host == "api.openverse.org":
            return httpx.Response(200, json=_item(ID1))
        return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})

    d = il.descargar(ID1, tmp_path, cliente=_cliente(manejador))
    archivo = tmp_path / "montana-al-amanecer-eab8a6e2.png"
    assert d["archivo"] == str(archivo) and d["formato"] == "png" and archivo.read_bytes() == PNG
    assert vistos == [f"{il.API}{ID1}/", "https://live.staticflickr.com/x.png"]
    lado = json.loads((tmp_path / (archivo.name + ".json")).read_text(encoding="utf-8"))
    assert lado["licencia"] == "cc0" and lado["openverse_id"] == ID1 and lado["ancho"] == 1024
    il.descargar(ID1, tmp_path, cliente=_cliente(manejador))
    creditos = (tmp_path / "CREDITOS.md").read_text(encoding="utf-8")
    assert creditos.startswith("# Créditos de imágenes") and creditos.count(ID1) == 1


def test_la_extension_sale_de_los_bytes(tmp_path):
    """Openverse dice png pero llega un JPG: se guarda como .jpg."""
    def manejador(req):
        if req.url.host == "api.openverse.org":
            return httpx.Response(200, json=_item(ID1))
        return httpx.Response(200, content=b"\xff\xd8\xff\xe0" + b"\0" * 4000)

    d = il.descargar(ID1, tmp_path, cliente=_cliente(manejador))
    assert d["archivo"].endswith(".jpg")


def test_descargar_rechaza(tmp_path):
    with pytest.raises(ValueError, match="8-4-4-4-12"):
        il.descargar("../../etc", tmp_path)
    with pytest.raises(ValueError, match="ruta completa"):
        il.descargar(ID1, "relativa")
    nd = _cliente(lambda r: httpx.Response(200, json=_item(ID1, licencia="by-nc-nd")))
    with pytest.raises(il.ErrorOpenverse, match="no cumple"):
        il.descargar(ID1, tmp_path, cliente=nd)

    def fuente(contenido, filetype="png"):
        def manejador(req):
            if req.url.host == "api.openverse.org":
                return httpx.Response(200, json=_item(ID1, filetype=filetype))
            return httpx.Response(200, content=contenido)
        return _cliente(manejador)

    with pytest.raises(il.ErrorOpenverse, match="no entregó una imagen"):
        il.descargar(ID1, tmp_path, cliente=fuente(b"<html>" * 500))
    with pytest.raises(il.ErrorOpenverse, match="SVG no se usa"):
        il.descargar(ID1, tmp_path, cliente=fuente(
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>x</script></svg>', "svg"))
    assert not list(tmp_path.iterdir())
