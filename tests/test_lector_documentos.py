"""lector_documentos.py (tablero #116): leer por capas con procedencia y clasificar con cita comprobada. El modelo se
reemplaza por respuestas guionadas; el OCR de Windows y Edge se usan de verdad solo si están (Windows)."""

import json
import sys
import zipfile
import zlib

import pytest

from puente import lector_documentos as ld

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
S = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'


def _zip(ruta, archivos: dict):
    with zipfile.ZipFile(ruta, "w") as z:
        for nombre, texto in archivos.items():
            z.writestr(nombre, texto)
    return ruta


def test_word_powerpoint_y_excel(tmp_path):
    docx = _zip(tmp_path / "a.docx", {"word/document.xml": f'<w:document {W}><w:body><w:p><w:r><w:t>Contrato de '
                                      f'</w:t></w:r><w:r><w:t>arriendo</w:t></w:r></w:p><w:p><w:r><w:t>Cláusula '
                                      f'primera</w:t></w:r></w:p></w:body></w:document>'})
    assert ld.leer(docx)["texto"] == "Contrato de arriendo\nCláusula primera"
    pptx = _zip(tmp_path / "b.pptx", {
        "ppt/slides/slide2.xml": f'<p:sld xmlns:p="x" {A}><a:p><a:r><a:t>Segunda</a:t></a:r></a:p></p:sld>',
        "ppt/slides/slide1.xml": f'<p:sld xmlns:p="x" {A}><a:p><a:r><a:t>Portada</a:t></a:r></a:p></p:sld>',
        "ppt/slides/slide10.xml": f'<p:sld xmlns:p="x" {A}><a:p><a:r><a:t>Décima</a:t></a:r></a:p></p:sld>'})
    d = ld.leer(pptx)
    assert [p["texto"] for p in d["paginas"]] == ["Portada", "Segunda", "Décima"]
    xlsx = _zip(tmp_path / "c.xlsx", {
        "xl/sharedStrings.xml": f'<sst {S}><si><t>Producto</t></si><si><t>Precio</t></si><si><t>Café</t></si></sst>',
        "xl/worksheets/sheet1.xml": f'<worksheet {S}><sheetData><row><c t="s"><v>0</v></c><c t="s"><v>1</v></c>'
                                    f'</row><row><c t="s"><v>2</v></c><c><v>4500</v></c></row></sheetData></worksheet>'})
    assert ld.leer(xlsx)["texto"] == "Producto\tPrecio\nCafé\t4500"


def test_texto_html_y_lo_que_no_se_lee(tmp_path):
    (tmp_path / "n.txt").write_text("Hola, Marta", encoding="utf-8")
    assert ld.leer(tmp_path / "n.txt")["texto"] == "Hola, Marta"
    (tmp_path / "p.html").write_text("<html><head><style>p{}</style><script>var x=1</script></head><body>"
                                     "<h1>Informe</h1><p>Ventas de octubre</p></body></html>", encoding="utf-8")
    texto = ld.leer(tmp_path / "p.html")["texto"]
    assert "Informe" in texto and "Ventas de octubre" in texto and "var x" not in texto
    (tmp_path / "v.doc").write_bytes(b"\xd0\xcf")
    with pytest.raises(ValueError, match="Word 97-2003"):
        ld.leer(tmp_path / "v.doc")
    (tmp_path / "x.zzz").write_text("?", encoding="utf-8")
    with pytest.raises(ValueError, match="No sé leer"):
        ld.leer(tmp_path / "x.zzz")


def test_png_en_gris_valido():
    # 2×1 píxeles BGRA: blanco y negro, con relleno al final de la fila (paso 12).
    png = ld._png(2, 1, 12, 4, bytes([255, 255, 255, 255, 0, 0, 0, 255, 9, 9, 9, 9]))
    assert png.startswith(b"\x89PNG\r\n\x1a\n") and b"IHDR" in png and png.endswith(b"IEND\xaeB`\x82")
    idat = png.index(b"IDAT")
    largo = int.from_bytes(png[idat - 4:idat], "big")
    assert zlib.decompress(png[idat + 4:idat + 4 + largo]) == b"\x00\xff\x00"


class _Modelo:
    def __init__(self, respuesta):
        self.respuesta = respuesta

    def __call__(self, prompt):
        return json.dumps(self.respuesta)


TEXTO = "ACTA No. 14\nSiendo las 9:00 se reunió el comité de mercadeo y se aprobó el presupuesto de 2027."


def test_clasificar_con_cita_comprobada():
    c = ld.clasificar(TEXTO, modelo_chat=_Modelo({"categoria": "Acta", "cita": "se reunió el comité de mercadeo"}))
    assert c == {"categoria": "acta", "cita": "se reunió el comité de mercadeo", "comprobada": True, "motivo": ""}


def test_clasificar_descarta_lo_inventado():
    c = ld.clasificar(TEXTO, modelo_chat=_Modelo({"categoria": "acta", "cita": "firmado por el rector y el notario"}))
    assert not c["comprobada"] and c["categoria"] == "" and "no está en el documento" in c["motivo"]
    c = ld.clasificar(TEXTO, modelo_chat=_Modelo({"categoria": "memorando", "cita": "se reunió el comité de mercadeo"}))
    assert not c["comprobada"] and "no está en la lista" in c["motivo"]
    c = ld.clasificar(TEXTO, ["reunión", "venta"], _Modelo({"categoria": "reunión", "cita": "se reunió el comité"}))
    assert c["categoria"] == "reunión"
    assert "casi no tiene texto" in ld.clasificar("hola", modelo_chat=_Modelo({}))["motivo"]


def test_clasificar_carpeta_solo_lee(tmp_path):
    (tmp_path / "acta.txt").write_text(TEXTO, encoding="utf-8")
    (tmp_path / "viejo.doc").write_bytes(b"\xd0\xcf")
    (tmp_path / "foto.zzz").write_text("x", encoding="utf-8")
    filas = ld.clasificar_carpeta(tmp_path, modelo_chat=_Modelo({"categoria": "acta",
                                                                  "cita": "se aprobó el presupuesto de 2027"}))
    assert [(f["archivo"], f["categoria"]) for f in filas] == [("acta.txt", "acta")]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["acta.txt", "foto.zzz", "viejo.doc"]


@pytest.mark.skipif(sys.platform != "win32", reason="OCR de Windows y Edge")
def test_pdf_mixto_texto_y_escaneado(tmp_path):
    pytest.importorskip("pypdfium2")
    sync = pytest.importorskip("playwright.sync_api")
    try:
        with sync.sync_playwright() as p:
            b = p.chromium.launch(channel="msedge")
            pg = b.new_page(viewport={"width": 900, "height": 300})
            pg.set_content('<body style="margin:0;background:#fff;font:32px Segoe UI;padding:30px">'
                           "Certificado de asistencia número 77</body>")
            imagen = pg.screenshot()
            import base64
            pg.set_content("<p>Página con texto: informe trimestral</p><div style='page-break-before:always'>"
                           f"<img src='data:image/png;base64,{base64.b64encode(imagen).decode()}' width='600'></div>")
            pg.pdf(path=str(tmp_path / "m.pdf"))
            b.close()
    except Exception as e:  # sin Edge en este equipo
        pytest.skip(f"sin navegador: {e}")
    d = ld.leer(tmp_path / "m.pdf")
    assert [p["origen"] for p in d["paginas"]] == ["texto", "ocr"]
    if not d["paginas"][1]["texto"]:
        pytest.skip("este Windows no tiene un idioma de OCR instalado")
    assert "informe trimestral" in d["paginas"][0]["texto"]
    assert "asistencia" in d["paginas"][1]["texto"].lower() and d["paginas"][1]["lineas"][0]["w"] > 0
    assert any("OCR" in a for a in d["avisos"])
