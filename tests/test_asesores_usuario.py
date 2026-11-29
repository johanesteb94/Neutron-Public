"""Pruebas del motor de asesores del dueño (puente/asesores_web.py): datos/asesores.json,
la plantilla genérica y el marcado de la pregunta con window.__neutronMuestra. Sin red ni
navegador real: datos/asesores.json se apunta a tmp_path y se limpia en PLATAFORMAS lo que
cada prueba agregue."""

import json
import shutil
import subprocess

import pytest

from puente import asesores_web


@pytest.fixture
def datos_temporales(tmp_path, monkeypatch):
    """asesores.json en tmp_path y limpieza de lo que la prueba agregue a PLATAFORMAS."""
    monkeypatch.setattr(asesores_web, "DATOS", tmp_path)
    antes = set(asesores_web.PLATAFORMAS)
    yield tmp_path
    for clave in set(asesores_web.PLATAFORMAS) - antes:
        asesores_web.PLATAFORMAS.pop(clave, None)


# ---- agregar_asesor ---------------------------------------------------------

def test_agregar_asesor_generico(datos_temporales):
    entrada = asesores_web.agregar_asesor("Mi IA", "https://chat.ejemplo.com/")

    assert entrada["clave"] in ("mi-ia", "mi_ia")
    assert entrada["tipo"] == "generico"
    assert entrada["nombre"] == "Mi IA"
    assert entrada["url"] == "https://chat.ejemplo.com/"

    # Queda en el archivo y en PLATAFORMAS con la plantilla genérica y experimental.
    assert asesores_web.asesores_usuario() == [entrada]
    assert "Mi IA" in (datos_temporales / "asesores.json").read_text(encoding="utf-8")

    plataforma = asesores_web.PLATAFORMAS[entrada["clave"]]
    assert plataforma["experimental"] is True
    assert plataforma["url"] == "https://chat.ejemplo.com/"
    assert plataforma["nombre"] == "Mi IA"
    assert plataforma["cuadro"] == asesores_web.GENERICO["cuadro"]
    assert plataforma["terminado"] == asesores_web.GENERICO["terminado"]


def test_dos_con_el_mismo_nombre_claves_distintas(datos_temporales):
    a = asesores_web.agregar_asesor("Mi IA", "https://chat.ejemplo.com/")
    b = asesores_web.agregar_asesor("Mi IA", "https://chat.otra.com/")

    assert a["clave"] != b["clave"]
    assert b["clave"].startswith(a["clave"] + "-")
    assert set(x["clave"] for x in asesores_web.asesores_usuario()) == {a["clave"], b["clave"]}


@pytest.mark.parametrize("nombre,url", [
    ("Mi IA", "http://x.com"),
    ("Mi IA", "javascript:alert(1)"),
    ("Mi IA", "https://chat.ejemplo.com/ con espacio"),
    ("", "https://chat.ejemplo.com/"),
    ("   ", "https://chat.ejemplo.com/"),
])
def test_agregar_asesor_invalido(datos_temporales, nombre, url):
    with pytest.raises(ValueError):
        asesores_web.agregar_asesor(nombre, url)
    assert asesores_web.asesores_usuario() == []


def test_agregar_con_cuadro_lo_sobrescribe(datos_temporales):
    entrada = asesores_web.agregar_asesor("Mi IA", "https://chat.ejemplo.com/", cuadro="textarea")
    assert asesores_web.PLATAFORMAS[entrada["clave"]]["cuadro"] == "textarea"
    assert asesores_web.asesores_usuario()[0]["cuadro"] == "textarea"


# ---- quitar_asesor ----------------------------------------------------------

def test_quitar_solo_los_del_usuario(datos_temporales):
    # Los del código nunca se quitan.
    assert asesores_web.quitar_asesor("chatgpt") is False
    assert "chatgpt" in asesores_web.PLATAFORMAS

    entrada = asesores_web.agregar_asesor("Mi IA", "https://chat.ejemplo.com/")
    assert asesores_web.quitar_asesor(entrada["clave"]) is True
    assert entrada["clave"] not in asesores_web.PLATAFORMAS
    assert asesores_web.asesores_usuario() == []

    # Ya no está: volver a quitarla devuelve False.
    assert asesores_web.quitar_asesor(entrada["clave"]) is False


# ---- asesores_usuario (archivo dañado) --------------------------------------

def test_archivo_danado_devuelve_lista_vacia(datos_temporales):
    (datos_temporales / "asesores.json").write_text("esto no es JSON", encoding="utf-8")
    assert asesores_web.asesores_usuario() == []


def test_sin_archivo_devuelve_lista_vacia(datos_temporales):
    assert asesores_web.asesores_usuario() == []


# ---- cambiar_tipo -----------------------------------------------------------

def test_cambiar_tipo(datos_temporales):
    entrada = asesores_web.agregar_asesor("Mi IA", "https://chat.ejemplo.com/")
    asesores_web.cambiar_tipo(entrada["clave"], "open_webui")

    assert asesores_web.asesores_usuario()[0]["tipo"] == "open_webui"
    assert asesores_web.PLATAFORMAS[entrada["clave"]]["terminado"] == asesores_web.OPEN_WEBUI["terminado"]

    # No se puede cambiar el tipo de algo que no es del dueño.
    with pytest.raises(ValueError):
        asesores_web.cambiar_tipo("chatgpt", "open_webui")


# ---- JavaScript válido ------------------------------------------------------

def test_js_generico_y_marcar_son_validos(tmp_path):
    node = shutil.which("node")
    if not node:
        pytest.skip("sin Node en este equipo")
    fragmentos = [
        asesores_web.GENERICO["leer"],
        asesores_web.GENERICO["terminado"],
        asesores_web.JS_MARCAR % json.dumps("Hola «Soy» Neutron \\ 'x'"),
        asesores_web.JS_ES_OPEN_WEBUI,
    ]
    for n, js in enumerate(fragmentos):
        archivo = tmp_path / f"{n}.js"
        archivo.write_text(js, encoding="utf-8")
        r = subprocess.run([node, "--check", str(archivo)], capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, f"{js[:60]}\n{r.stderr}"


# ---- se marca la pregunta después de escribir -------------------------------

class NavGrabadora:
    """Navegador falso que guarda todo el JavaScript ejecutado."""

    def __init__(self):
        self.js = []

    def abrir(self, plataforma):
        pass

    def ejecutar(self, plataforma, js):
        self.js.append(js)
        return ""


def test_despues_de_escribir_se_marca_la_muestra(monkeypatch):
    nav = NavGrabadora()
    n = asesores_web.NavegadorAsesores(nav)
    monkeypatch.setattr(asesores_web, "_dormir", lambda s: None)
    monkeypatch.setattr(n, "_esperar_y_revisar", lambda *a, **k: "respuesta")

    n._escribir_y_esperar("chatgpt", "hola mundo", 90, "")

    assert any("window.__neutronMuestra" in js for js in nav.js)


# ---- probar detecta Open WebUI en un asesor genérico ------------------------

class NavProbar:
    """Navegador falso para probar(): sin login, con cuadro, y responde a la detección de Open WebUI."""

    def __init__(self, es_open_webui=""):
        self.es_open_webui = es_open_webui

    def abrir(self, plataforma):
        pass

    def ejecutar(self, plataforma, js):
        if "asesores-web: estado" in js:
            return ""
        if "asesores-web: es open webui" in js:
            return self.es_open_webui
        return "1"  # el cuadro está


def test_probar_detecta_open_webui(datos_temporales, monkeypatch):
    monkeypatch.setitem(asesores_web.CONFIG, "asesores_web", {"activo": True})
    entrada = asesores_web.agregar_asesor("Mi IA", "https://chat.ejemplo.com/")

    res = asesores_web.NavegadorAsesores(NavProbar(es_open_webui="1")).probar(entrada["clave"])

    assert res["ok"] is True
    assert asesores_web.asesores_usuario()[0]["tipo"] == "open_webui"
    assert asesores_web.PLATAFORMAS[entrada["clave"]]["terminado"] == asesores_web.OPEN_WEBUI["terminado"]


def test_probar_no_cambia_si_no_es_open_webui(datos_temporales, monkeypatch):
    monkeypatch.setitem(asesores_web.CONFIG, "asesores_web", {"activo": True})
    entrada = asesores_web.agregar_asesor("Mi IA", "https://chat.ejemplo.com/")

    res = asesores_web.NavegadorAsesores(NavProbar(es_open_webui="")).probar(entrada["clave"])

    assert res["ok"] is True
    assert asesores_web.asesores_usuario()[0]["tipo"] == "generico"


def test_la_lectura_generica_toma_lo_que_viene_despues_del_final_de_la_pregunta(tmp_path):
    """Con Node: una página con saludo, la pregunta en varias líneas, la respuesta y botones al final."""
    import json as _json
    import shutil as _shutil
    import subprocess as _sp
    import pytest as _pytest
    node = _shutil.which("node")
    if not node:
        _pytest.skip("sin Node en este equipo")
    mensaje = "¡Hola! Soy Neutron.\n\n¿Cuánto es  2+2?\n\n¡Muchas gracias por tu ayuda!"
    muestra = " ".join(mensaje.split())[-60:]
    pagina = "Menú\nHistorial\n" + mensaje + "\nLa respuesta es 4.\nCon un salto de línea.\nCopiar\nMe gusta\n"
    js = ("var window = {__neutronMuestra: %s}; var document = {body: {innerText: %s}};\nconsole.log(%s);"
          % (_json.dumps(muestra), _json.dumps(pagina),
             asesores_web.GENERICO["leer"].split("*/", 1)[1].strip().rstrip(";")))
    archivo = tmp_path / "leer.js"
    archivo.write_text(js, encoding="utf-8")
    r = _sp.run([node, str(archivo)], capture_output=True, text=True, encoding="utf-8")
    assert r.stdout.strip() == "La respuesta es 4.\nCon un salto de línea.", r.stdout + r.stderr
