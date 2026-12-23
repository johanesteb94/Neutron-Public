"""Pruebas de flujo, nivel 1 (puente/flujo): el motor, las manos web, bocetos y videos.

El «modelo» de estas pruebas es fijo (responde siempre lo mismo), así no dependen de Ollama ni de la tarjeta; la
prueba con bonsai de verdad corre solo con NEUTRON_PRUEBA_MODELO=1. Todo va a carpetas temporales: nada a datos/."""

import os
import shutil
import subprocess

import pytest

from puente import flujo, jaula
from puente.flujo import correr, web
from puente.flujo import leer_criterios, leer_pasos, recorrer, texto_receta, validar

APP = """<!doctype html><html><head><title>Clientes</title></head><body>
<h1>Clientes</h1>
<form id="f" onsubmit="return guardar(event)">
  <label>Nombre <input id="nombre" name="nombre"></label>
  <label>Sede <select id="sede"><option>Elige</option><option>Norte</option><option>Sur</option></select></label>
  <label><input type="checkbox" id="acepto"> Acepto</label>
  <button type="submit">Guardar</button>
  <button type="button" onclick="document.getElementById('lista').innerHTML=''">Borrar lista</button>
  <button type="button">Pagar ahora</button>
</form>
<p id="aviso"></p><ul id="lista"></ul>
<script>
function guardar(ev) { ev.preventDefault();
  const n = document.getElementById('nombre').value, s = document.getElementById('sede').value;
  if (!n || s === 'Elige') { document.getElementById('aviso').textContent = 'Falta el nombre o la sede'; return false; }
  if (ROTA) return false;
  const li = document.createElement('li'); li.textContent = n + ' (' + s + ')';
  document.getElementById('lista').appendChild(li);
  document.getElementById('aviso').textContent = 'Guardado'; return false; }
const ROTA = __ROTA__;
</script></body></html>"""

CRITERIOS = "texto: Guardado\nelemento: Ana Prueba (Norte)\nsin errores"


@pytest.fixture(autouse=True)
def _aparte(tmp_path, monkeypatch):
    monkeypatch.setattr(flujo, "CARPETA", tmp_path / "flujos")
    monkeypatch.setattr(jaula, "carpeta", lambda tid: tmp_path / "lab" / str(tid))


def _app(tmp_path, rota=False):
    carpeta = tmp_path / "app"
    carpeta.mkdir(exist_ok=True)
    (carpeta / "index.html").write_text(APP.replace("__ROTA__", "true" if rota else "false"), encoding="utf-8")
    return carpeta


def _por_nombre(plan):
    """Un modelo falso: sigue `plan` (acción, nombre, texto) buscando la ref por el nombre en la pantalla."""
    vuelta = iter(plan + [("fin", "", "")])

    def proponer(objetivo, criterios, obs, historial):
        accion, nombre, texto = next(vuelta)
        if accion == "fin":
            return {"accion": "fin"}
        e = flujo.buscar(obs["elementos"], nombre, accion) if nombre else None
        return {"accion": accion, "ref": e["ref"] if e else nombre, "texto": texto}
    return proponer


PLAN = [("escribir", "Nombre", "Ana Prueba"), ("elegir", "Sede", "Norte"), ("clic", "Guardar", "")]


# ---- Lo que no necesita navegador ---------------------------------------------------------------------------

def test_pasos_y_criterios_en_palabras_y_la_receta_va_y_vuelve():
    pasos = leer_pasos("1. clic: Nuevo\nescribir: Nombre = Ana\nelegir: Sede = Norte\nmarcar: Acepto\n"
                       "tecla: Enter\nesperar: Guardado")
    assert [p["accion"] for p in pasos] == ["clic", "escribir", "elegir", "marcar", "tecla", "esperar"]
    assert pasos[1] == {"accion": "escribir", "nombre": "Nombre", "texto": "Ana"}
    assert leer_pasos(texto_receta(pasos)) == pasos
    assert [c["tipo"] for c in leer_criterios("- texto: Listo\nno texto: Error\nurl: /lista\nsin errores")] == \
        ["texto", "no_texto", "url", "sin_errores"]
    with pytest.raises(ValueError):
        leer_pasos("saltar: por la ventana")
    with pytest.raises(ValueError):
        leer_criterios("adivina: algo")


def test_el_validador_frena_lo_inventado_y_lo_peligroso():
    els = [{"ref": "e1", "rol": "textbox", "nombre": "Nombre", "habilitado": True},
           {"ref": "e2", "rol": "button", "nombre": "Pagar ahora", "habilitado": True},
           {"ref": "e3", "rol": "button", "nombre": "Borrar lista", "habilitado": True},
           {"ref": "e4", "rol": "button", "nombre": "Guardar", "habilitado": False}]
    assert "no está en la pantalla" in validar({"accion": "clic", "ref": "e9"}, els, "x")
    assert "no se toca" in validar({"accion": "clic", "ref": "e2"}, els, "pagar el pedido")
    assert "no lo pide" in validar({"accion": "clic", "ref": "e3"}, els, "crear un cliente")
    assert validar({"accion": "clic", "ref": "e3"}, els, "borrar la lista") == ""
    assert "deshabilitado" in validar({"accion": "clic", "ref": "e4"}, els, "x")
    assert "no sirve" in validar({"accion": "escribir", "ref": "e3", "texto": "a"}, els, "borrar")
    assert "no es una acción" in validar({"accion": "volar"}, els, "x")
    assert validar({"accion": "tecla", "texto": "Enter"}, els, "x") == ""


def test_clic_en_una_lista_con_una_de_sus_opciones_es_elegir():
    els = [{"ref": "e1", "rol": "combobox", "nombre": "Sede", "opciones": ["Elige", "Norte", "Sur"],
            "habilitado": True}]
    paso = {"accion": "clic", "ref": "e1", "texto": "norte"}
    assert "se eligió" in flujo.corregir(paso, els) and paso["accion"] == "elegir"
    otro = {"accion": "clic", "ref": "e1", "texto": "Oeste"}
    assert flujo.corregir(otro, els) == "" and otro["accion"] == "clic"


def test_sin_objetivo_ni_pasos_no_arranca():
    with pytest.raises(ValueError):
        recorrer(object(), "", "", "")


# ---- Nivel 1 con el navegador -------------------------------------------------------------------------------

def test_el_modelo_propone_el_codigo_juzga_y_queda_la_receta(tmp_path):
    app = _app(tmp_path)
    with web.servir(app) as base, web.ManosWeb(f"{base}/index.html") as manos:
        r = recorrer(manos, "crear un cliente y verlo en la lista", CRITERIOS, proponer=_por_nombre(PLAN),
                     carpeta=tmp_path / "ev")
    assert r.veredicto == "pasó", r.dict()
    assert [p["accion"] for p in r.receta] == ["escribir", "elegir", "clic"]
    assert all(c["ok"] for c in r.criterios)
    assert (tmp_path / "ev" / "paso-01.png").is_file() and (tmp_path / "ev" / "paso-99.png").is_file()
    # La receta se repite sin modelo y da lo mismo.
    with web.servir(app) as base, web.ManosWeb(f"{base}/index.html") as manos:
        otra = recorrer(manos, "", CRITERIOS, pasos=texto_receta(r.receta))
    assert otra.veredicto == "pasó" and otra.modelo == ""
    assert "Receta" in flujo.informe(r, "demo", "crear un cliente")


def test_una_app_rota_no_pasa_aunque_el_modelo_diga_fin(tmp_path):
    app = _app(tmp_path, rota=True)
    with web.servir(app) as base, web.ManosWeb(f"{base}/index.html") as manos:
        r = recorrer(manos, "crear un cliente", CRITERIOS, proponer=_por_nombre(PLAN))
    assert r.veredicto == "falló"
    assert [c["ok"] for c in r.criterios][:2] == [False, False]


def test_refs_inventadas_y_botones_peligrosos_se_rechazan(tmp_path):
    app = _app(tmp_path)
    inventa = lambda o, c, ob, h: {"accion": "clic", "ref": "e999"}  # noqa: E731
    with web.servir(app) as base, web.ManosWeb(f"{base}/index.html") as manos:
        r = recorrer(manos, "crear un cliente", CRITERIOS, proponer=inventa)
        assert r.rechazados == 3 and "3 pasos no válidos" in r.motivo and r.veredicto == "falló"
        paga = _por_nombre([("clic", "Pagar ahora", "")] * 3)
        r2 = recorrer(manos, "pagar el pedido", "texto: Pagado", proponer=paga)
    assert r2.rechazados == 3 and all("no se toca" in p["motivo"] for p in r2.pasos if p["estado"] == "rechazado")


def test_sin_criterios_no_hay_juez(tmp_path):
    app = _app(tmp_path)
    with web.servir(app) as base, web.ManosWeb(f"{base}/index.html") as manos:
        r = recorrer(manos, "crear un cliente", "", proponer=_por_nombre(PLAN))
    assert r.veredicto == "sin juez"


def test_un_paso_de_la_receta_que_ya_no_existe_falla_claro(tmp_path):
    app = _app(tmp_path)
    with web.servir(app) as base, web.ManosWeb(f"{base}/index.html") as manos:
        r = recorrer(manos, "", CRITERIOS, pasos="clic: Botón que no existe")
    assert r.veredicto == "falló" and "no encontré" in r.motivo


def test_nada_sale_a_internet(tmp_path):
    (tmp_path / "w").mkdir()
    (tmp_path / "w" / "index.html").write_text(
        '<h1>Hola</h1><script src="https://example.com/x.js"></script><img src="https://example.com/a.png">',
        encoding="utf-8")
    with web.servir(tmp_path / "w") as base, web.ManosWeb(f"{base}/index.html") as manos:
        # Solo lo que pidió la página (lo que inyecta el antivirus del equipo se corta igual, sin contarse).
        assert sorted(manos.cortadas) == ["https://example.com/a.png", "https://example.com/x.js"]
    with pytest.raises(ValueError):
        web.ManosWeb("https://example.com/")


# ---- Bocetos y videos ---------------------------------------------------------------------------------------

def test_boceto_con_problemas_y_boceto_sano(tmp_path):
    malo = tmp_path / "b" / "malo.html"
    malo.parent.mkdir()
    malo.write_text('<meta name="viewport" content="width=device-width">'
                    '<div style="width:900px;height:40px;background:#c33" id="ancha">x</div>'
                    '<img src="no-esta.png"><a href="otra.html">otra</a><script>noExiste()</script>', encoding="utf-8")
    r = web.revisar_html(malo, tmp_path / "ev")
    textos = " | ".join(h["texto"] for h in r["hallazgos"])
    assert r["veredicto"] == "falló"
    assert "se sale" in textos and "div#ancha" in textos and "Imagen rota" in textos
    assert "otra.html" in textos and "consola" in textos
    assert (tmp_path / "ev" / "celular.png").is_file()
    bueno = tmp_path / "b" / "bueno.html"
    bueno.write_text('<meta name="viewport" content="width=device-width"><h1>Hola</h1><p>Todo bien.</p>',
                     encoding="utf-8")
    assert web.revisar_html(bueno)["veredicto"] == "pasó"
    quieta = web.revisar_html(bueno, animada=True)
    assert quieta["veredicto"] == "falló" and "no se mueve" in quieta["hallazgos"][0]["texto"]
    diminuta = tmp_path / "b" / "sin_viewport.html"
    diminuta.write_text("<h1>Hola</h1>", encoding="utf-8")
    avisos = [h for h in web.revisar_html(diminuta)["hallazgos"] if h["nivel"] == "aviso"]
    assert any("viewport" in h["texto"] for h in avisos)


@pytest.mark.skipif(not (shutil.which("ffmpeg") or __import__("puente.ffmpeg", fromlist=["ruta"]).ruta()),
                    reason="sin FFmpeg")
def test_video_que_se_ve_y_video_negro(tmp_path):
    from puente import ffmpeg
    bueno, negro = tmp_path / "bueno.mp4", tmp_path / "negro.mp4"
    comun = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709",
             "-colorspace", "bt709", "-t", "2", "-y"]
    subprocess.run([ffmpeg.exe(), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=15", *comun, str(bueno)],
                   check=True)
    subprocess.run([ffmpeg.exe(), "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=320x180:r=15", *comun,
                    str(negro)], check=True)
    r = web.revisar_video(bueno, tmp_path / "ev", muestras=4, ancho=320, alto=180)
    assert r["veredicto"] == "pasó", r["hallazgos"]
    assert r["navegador"]["ancho"] == 320 and (tmp_path / "ev" / "cuadro-01.png").is_file()
    assert "320×180" in web.informe_revision(r, "bueno.mp4")
    n = web.revisar_video(negro, muestras=4)
    assert n["veredicto"] == "falló" and any("negros" in h["texto"] for h in n["hallazgos"])
    mal_tamano = web.revisar_video(bueno, muestras=2, ancho=1080, alto=1920)
    assert any("se esperaba 1080×1920" in h["texto"] for h in mal_tamano["hallazgos"])


# ---- De punta a punta, como lo pide el MCP ------------------------------------------------------------------

def test_probar_una_tarea_corre_sobre_una_copia(tmp_path, monkeypatch):
    app = _app(tmp_path)
    (app / "neutron.yaml").write_text("arranque: {tipo: estatico}", encoding="utf-8")
    monkeypatch.setattr(correr, "destino", lambda tarea, proyecto: (app, {}, "demo", "tarea-7"))
    out = correr.probar(tarea=7, objetivo="crear un cliente", criterios=CRITERIOS, proponer=_por_nombre(PLAN))
    assert out["resultado"]["veredicto"] == "pasó"
    assert "Funciona" in out["texto"] and (flujo.carpeta_de("tarea-7") / "informe.md").is_file()
    assert sorted(x.name for x in app.iterdir()) == ["index.html", "neutron.yaml"]  # el original no se tocó
    assert not list((tmp_path / "lab").glob("flujo-*"))                           # la copia se borró
    boceto = correr.probar(tarea=7, archivo="index.html")
    assert boceto["resultado"]["tipo"] == "html"
    with pytest.raises(ValueError):
        correr.probar(tarea=7, archivo=str(tmp_path / "fuera.html"))


@pytest.mark.skipif(os.environ.get("NEUTRON_PRUEBA_MODELO") != "1", reason="con el modelo local de verdad: a pedido")
def test_bonsai_de_verdad(tmp_path):
    app = _app(tmp_path)
    with web.servir(app) as base, web.ManosWeb(f"{base}/index.html") as manos:
        r = recorrer(manos, "Crear el cliente «Ana Prueba» en la sede Norte y guardarlo", CRITERIOS)
    print(flujo.informe(r, "bonsai"))
    assert r.veredicto == "pasó"


# ---- Las rutas del panel ------------------------------------------------------------------------------------

def test_rutas_del_panel_lanzan_siguen_y_sirven_solo_capturas(tmp_path, monkeypatch):
    import time
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from puente import registro
    from puente.rutas import experto
    monkeypatch.setattr(flujo, "_vivos", {})
    monkeypatch.setattr(registro, "tarea", lambda con, tid: {"id": tid, "directorio": str(tmp_path)})
    monkeypatch.setattr(registro, "conectar", lambda: None)
    monkeypatch.setattr(registro, "evento", lambda *a, **k: None)
    monkeypatch.setattr(correr, "probar", lambda **kw: {"resultado": {"veredicto": "pasó", "pasos": []}})
    app = FastAPI()
    app.include_router(experto.router)
    c = TestClient(app)
    h = {"X-Orq": "1"}
    assert c.post("/api/experto/tareas/5/flujo", json={}, headers=h).status_code == 400   # sin objetivo ni pasos
    assert c.post("/api/experto/tareas/5/flujo", json={"objetivo": "x"}).status_code == 403  # sin X-Orq
    assert c.post("/api/experto/tareas/5/flujo", json={"objetivo": "x"}, headers=h).status_code == 200
    for _ in range(50):
        e = c.get("/api/experto/tareas/5/flujo").json()
        if e["estado"] != "corriendo":
            break
        time.sleep(0.05)
    assert e["estado"] == "listo" and e["resultado"]["veredicto"] == "pasó"
    (flujo.carpeta_de("tarea-5") / "paso-01.png").write_bytes(b"\x89PNG")
    assert c.get("/api/experto/tareas/5/flujo/captura/paso-01.png").status_code == 200
    assert c.get("/api/experto/tareas/5/flujo/captura/resultado.json").status_code == 404
    assert c.get("/api/experto/tareas/5/flujo/captura/..%2Finforme.md").status_code == 404
