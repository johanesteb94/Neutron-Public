"""Varias IAs con el mismo encargo y su comparación local (2026-12-03, #161)."""

import json

import pytest

from puente import propuestas, registro


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setattr(propuestas, "CARPETA", tmp_path / "propuestas")
    con = registro.conectar(tmp_path / "tareas.db")
    monkeypatch.setattr(registro, "conectar", lambda ruta=None: con)
    return tmp_path, con


def test_ejecutores_pide_entre_dos_y_cuatro():
    assert propuestas.ejecutores("web/chatgpt, web/gemini web/chatgpt") == ["web/chatgpt", "web/gemini"]
    with pytest.raises(ValueError, match="al menos dos"):
        propuestas.ejecutores("web/chatgpt")
    with pytest.raises(ValueError, match="Como mucho"):
        propuestas.ejecutores("a b c d e")


def test_etiqueta_dice_quien():
    assert propuestas.etiqueta("web/chatgpt") == "ChatGPT (web)"
    assert propuestas.etiqueta("go/deepseek-v4-pro") == "go/deepseek-v4-pro"


def test_lanzar_encola_una_por_ejecutor_y_no_baja_de_escalon(entorno, monkeypatch):
    tmp, con = entorno
    from puente import cola, laboratorio
    encoladas = []

    def delegar(ruta, espec, titulo, modelo):
        return registro.nueva_tarea(con, proyecto="demo", tipo="codigo", titulo=titulo, ejecutor="x", modelo=modelo,
                                    especificacion=espec, directorio=str(tmp))
    monkeypatch.setattr(laboratorio, "delegar_inicio", delegar)
    monkeypatch.setattr(cola, "encolar", lambda tid, proyecto, con=None, grupo=None: encoladas.append(tid))
    p = propuestas.lanzar(str(tmp), "OBJETIVO: un boceto", "Boceto", ["web/chatgpt", "web/gemini"])
    assert [x["modelo"] for x in p["propuestas"]] == ["web/chatgpt", "web/gemini"] and len(encoladas) == 2
    assert propuestas.de_tarea(encoladas[0]) == p["id"] and propuestas.de_tarea(9999) == ""
    t = registro.tarea(con, encoladas[1])
    assert "Gemini (web)" in t["titulo"]
    monkeypatch.setattr(laboratorio, "siguiente", lambda modelo: "go/otro")
    assert laboratorio._con_respaldo(t) is False                          # una propuesta no baja de escalón
    otra = registro.tarea(con, registro.nueva_tarea(con, proyecto="demo", tipo="codigo", titulo="normal",
                                                    ejecutor="x", modelo="web/chatgpt"))
    assert laboratorio._con_respaldo(otra) is True


def test_comparar_junta_verificacion_cambios_y_captura(entorno, monkeypatch):
    tmp, con = entorno
    carpeta = tmp / "copia"
    carpeta.mkdir()
    (carpeta / "boceto.html").write_text("<h1>hola</h1>", encoding="utf-8")
    t1 = registro.nueva_tarea(con, proyecto="demo", tipo="codigo", titulo="a", ejecutor="web", modelo="web/chatgpt")
    t2 = registro.nueva_tarea(con, proyecto="demo", tipo="codigo", titulo="b", ejecutor="web", modelo="web/gemini")
    registro.actualizar_tarea(con, t1, directorio=str(carpeta))
    registro.actualizar_tarea(con, t1, estado="por_revisar", diff="+++ b\n+uno\n+dos\n-tres\n",
                              archivos=json.dumps(["boceto.html"]), resumen="Hice el boceto")
    registro.actualizar_tarea(con, t2, estado="fallida", notas="se pasó del tiempo")
    c = registro.nueva_corrida(con, t1, "pytest")
    registro.actualizar_corrida(con, c, estado="paso", segundos=3)
    registro.guardar_artefacto(con, tarea_id=t1, tipo="html", nombre="boceto.html", ruta="boceto.html",
                               base="tarea", sha256="0" * 64, tamano=13, origen="tarea")
    propuestas.CARPETA.mkdir(parents=True)
    pid = "p20261203-220000"
    (propuestas.CARPETA / f"{pid}.json").write_text(json.dumps({
        "id": pid, "titulo": "Boceto", "propuestas": [{"tarea": t1, "pedido": "web/chatgpt", "modelo": "web/chatgpt"},
                                                      {"tarea": t2, "pedido": "web/gemini", "modelo": "web/gemini"}]}),
        encoding="utf-8")
    from puente import revisor_web
    png = tmp / "c.png"
    png.write_bytes(b"\x89PNG-de-prueba")
    monkeypatch.setattr(revisor_web, "revisar", lambda html, salida, tiempo_max_s=30: {"captura": str(png)})
    r = propuestas.comparar(pid)
    a, b = r["filas"]
    assert a["verificacion"] == "paso" and (a["mas"], a["menos"]) == (2, 1) and a["captura"] and a["quien"] == "ChatGPT (web)"
    assert b["verificacion"] == "sin correr" and b["dijo"] == "se pasó del tiempo" and not b["captura"]
    pagina = open(r["html"], encoding="utf-8").read()
    assert "pasó su verificación" in pagina and "integrar_tarea(" in pagina and "data:image/png;base64," in pagina
    assert "<script" not in pagina
    assert "ChatGPT (web) · tarea" in propuestas.texto(r)


def test_id_invalido_no_sale_de_la_carpeta():
    with pytest.raises(ValueError, match="no es una comparación"):
        propuestas.leer("../../secreto")


def test_usa_la_captura_que_neutron_ya_tomo(entorno, monkeypatch):
    import base64

    from puente import artefactos, revisor_web
    tmp, con = entorno
    carpeta = tmp / "copia"
    carpeta.mkdir()
    (carpeta / "boceto.html").write_text("<h1>hola</h1>", encoding="utf-8")
    tid = registro.nueva_tarea(con, proyecto="demo", tipo="codigo", titulo="a", ejecutor="web", modelo="web/gemini")
    registro.actualizar_tarea(con, tid, directorio=str(carpeta))
    monkeypatch.setattr(artefactos, "CARPETA_NEUTRON", tmp / "lab")
    (tmp / "lab" / str(tid)).mkdir(parents=True)
    (tmp / "lab" / str(tid) / "boceto-dia.png").write_bytes(b"PNG-ya-tomada")
    for ruta, tipo, base in (("boceto.html", "html", "tarea"), ("boceto-dia.png", "imagen", "neutron")):
        registro.guardar_artefacto(con, tarea_id=tid, tipo=tipo, nombre=ruta, ruta=ruta, base=base,
                                   sha256="0" * 64, tamano=1, origen="tarea")
    monkeypatch.setattr(revisor_web, "revisar", lambda *a, **k: pytest.fail("no debía capturar otra vez"))
    html, png = propuestas._captura(registro.tarea(con, tid), con, True)
    assert html.endswith("boceto.html") and base64.b64decode(png) == b"PNG-ya-tomada"
