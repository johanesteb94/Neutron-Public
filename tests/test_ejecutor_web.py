"""Una IA web como peldaño de la escalera (2026-11-10): cuando se acaban los cupos, ellas siguen.
No tiene herramientas: Neutron le manda el encargo con sus archivos y aplica lo que devuelve."""

import json
import subprocess

import pytest

from puente import cupos, ejecutor_web, gasto, laboratorio


class Navegador:
    """Falso Navegador de asesores: devuelve el texto de la respuesta, como lo lee de la página."""

    def __init__(self, respuesta):
        self.respuesta = respuesta
        self.preguntas = []

    def preguntar(self, plataforma, pregunta, proyecto, tiempo_max_s=90):
        self.preguntas.append((plataforma, pregunta, proyecto, tiempo_max_s))
        return self.respuesta


@pytest.fixture
def tarea(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "puente").mkdir()
    (tmp_path / "puente" / "suma.py").write_text("def suma(a, b):\n    return a - b\n", encoding="utf-8")
    (tmp_path / ".env").write_text("LLAVE=1\n", encoding="utf-8")
    return tmp_path


ENCARGO = "Corrige suma en puente/suma.py y crea tests/test_suma.py.\nNO TOCAR: .env ni ../fuera.py"


def test_el_pedido_lleva_el_encargo_y_sus_archivos_pero_no_llaves_ni_lo_de_fuera(tarea):
    (tarea / "tests").mkdir()
    pedido, permitidos = ejecutor_web.armar_pedido(str(tarea), ENCARGO)
    assert permitidos == ["puente/suma.py", "tests/test_suma.py"]   # .env y ../fuera.py no
    assert "ARCHIVO ACTUAL: puente/suma.py" in pedido and "return a - b" in pedido and "LLAVE" not in pedido


def test_sin_archivos_o_si_no_cabe_o_con_un_secreto_no_se_pregunta(tarea, monkeypatch):
    with pytest.raises(ValueError, match="no nombra archivos"):
        ejecutor_web.armar_pedido(str(tarea), "mejora el proyecto")
    monkeypatch.setattr(ejecutor_web, "MAX_PEDIDO", 200)
    with pytest.raises(ValueError, match="caracteres"):
        ejecutor_web.armar_pedido(str(tarea), ENCARGO)
    monkeypatch.setattr(ejecutor_web, "MAX_PEDIDO", 24_000)
    (tarea / "puente" / "suma.py").write_text('OPENAI_API_KEY = "sk-' + "a" * 40 + '"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="llave"):
        ejecutor_web.armar_pedido(str(tarea), ENCARGO)


def test_aplica_solo_los_archivos_permitidos_y_devuelve_el_diff(tarea):
    (tarea / "tests").mkdir()
    # Así llega el innerText de ChatGPT (11/11): la etiqueta de cada bloque («Python», «Texto sin formato») queda
    # pegada antes, y las vallas ``` no se ven.
    nav = Navegador("Listo, aquí van.\nPython\nARCHIVO: puente/suma.py\ndef suma(a, b):\n    return a + b\nFIN DEL ARCHIVO\n"
                    "Python\nARCHIVO: tests/test_suma.py\nfrom puente.suma import suma\n\n\ndef test_suma():\n"
                    "    assert suma(2, 2) == 4\nFIN DEL ARCHIVO\n"
                    "Texto sin formato\nARCHIVO: otro/intruso.py\nprint('no pedido')\nFIN DEL ARCHIVO\n"
                    "Python\nARCHIVO: puente/cortado.py\nesto nunca cerró\n"
                    "RESUMEN: corregí la resta por suma y agregué su prueba.")
    eventos = []
    r = ejecutor_web.ejecutar(str(tarea), ENCARGO, "web/chatgpt", proyecto="p", al_evento=eventos.append, navegador=nav)
    assert (tarea / "puente" / "suma.py").read_text(encoding="utf-8") == "def suma(a, b):\n    return a + b\n"
    assert (tarea / "tests" / "test_suma.py").is_file() and not (tarea / "otro").exists()
    assert r["error"] is None and r["costo_usd"] == 0.0 and "corregí la resta" in r["resumen_ejecutor"]
    assert "otro/intruso.py (el encargo no lo nombraba)" in r["resumen_ejecutor"]
    assert sorted(r["archivos"]) == [".env", "puente/suma.py", "tests/test_suma.py"] or "puente/suma.py" in r["archivos"]
    assert nav.preguntas[0][0] == "chatgpt" and nav.preguntas[0][3] >= 200   # más tiempo que una consulta
    assert any("escribió suma.py" in e for e in eventos)


def test_si_no_devuelve_archivos_es_un_fallo_y_la_escalera_sigue(tarea):
    (tarea / "tests").mkdir()
    r = ejecutor_web.ejecutar(str(tarea), ENCARGO, "web/chatgpt", navegador=Navegador("No puedo ayudarte."))
    assert "no devolvió ningún archivo" in r["error"] and r["archivos"] == [] or r["error"]


def test_un_archivo_recortado_no_pisa_el_completo(tarea):
    largo = "x = 1\n" * 200
    (tarea / "puente" / "suma.py").write_text(largo, encoding="utf-8")
    escritos, rechazados = ejecutor_web.escribir(str(tarea), {"puente/suma.py": "x = 1\n# … el resto igual\n"},
                                                 ["puente/suma.py"])
    assert escritos == [] and "recortado" in rechazados[0]
    assert (tarea / "puente" / "suma.py").read_text(encoding="utf-8") == largo


def test_es_un_peldano_gratis_que_solo_existe_dentro_de_la_app(monkeypatch):
    assert not gasto.es_pago("web/chatgpt")
    monkeypatch.setitem(laboratorio.CONFIG["opencode"], "escalera", ["opencode/a-free", "web/chatgpt", "deepseek/pago"])
    monkeypatch.setattr(laboratorio.opencode, "hay_v2", lambda: True)
    monkeypatch.setattr(laboratorio, "_tiene_llave", lambda m: True)
    monkeypatch.setattr(ejecutor_web, "disponible", lambda: False)
    assert laboratorio.escalera() == ["opencode/a-free", "deepseek/pago"]
    monkeypatch.setattr(ejecutor_web, "disponible", lambda: True)
    assert laboratorio.escalera() == ["opencode/a-free", "web/chatgpt", "deepseek/pago"]


def test_la_escalera_salta_lo_que_no_tiene_cupo_tambien_si_se_eligio_a_mano(monkeypatch, tmp_path):
    """2026-11-06: Claude pidió go/… en cada tarea y la semana del plan se agotó en un día."""
    monkeypatch.setattr(laboratorio, "MUDOS", tmp_path / "mudos.json")
    monkeypatch.setattr(laboratorio, "escalera", lambda: ["opencode/a-free", "go/x", "go/y", "web/chatgpt", "deepseek/pago"])
    monkeypatch.setattr(laboratorio.broker, "llave", lambda v: "")
    monkeypatch.setattr(cupos, "disponible", lambda m, ahora=None: (not m.startswith("go/"), "ración de hoy"))
    assert laboratorio.siguiente("opencode/a-free") == "web/chatgpt"
    assert laboratorio.modelo_de_pedido("desarrollo", "go/x") == "opencode/a-free"
    monkeypatch.setattr(cupos, "disponible", lambda m, ahora=None: (True, ""))
    assert laboratorio.siguiente("opencode/a-free") == "go/x"
    assert laboratorio.modelo_de_pedido("desarrollo", "go/x") == "go/x"


def test_el_relevo_le_cuenta_al_siguiente_lo_que_hizo_el_anterior(monkeypatch):
    monkeypatch.setattr(laboratorio.registro, "eventos", lambda con, tid: [
        {"texto": "leyó encuentro.py"}, {"texto": "buscó texto x"}, {"texto": "editó viaje.py"}, {"texto": "leyó encuentro.py"}])
    t = {"id": 7, "archivos": json.dumps(["puente/viaje.py"]), "resumen": "Agregué la revisión del disco; falta la prueba."}
    texto = laboratorio._relevo(None, t)
    assert "Archivos que ya cambió: puente/viaje.py" in texto and "falta la prueba" in texto
    assert "encuentro.py, viaje.py" in texto
    assert laboratorio._relevo(None, {"id": 8, "archivos": None, "resumen": ""}) == "Relevo del intento anterior:\n" + \
        "Archivos que ya abrió (lo que buscas está ahí; no hace falta recorrer el proyecto): encuentro.py, viaje.py\n"


def test_el_pedido_no_trae_un_ejemplo_que_se_confunda_con_la_respuesta(tarea):
    """11/11, en vivo: el ejemplo «ARCHIVO: carpeta/nombre.py» del pedido se leía como si fuera la respuesta."""
    (tarea / "tests").mkdir()
    pedido, _ = ejecutor_web.armar_pedido(str(tarea), ENCARGO)
    assert "carpeta/nombre.py" not in pedido and "FIN DEL ARCHIVO" in pedido
    assert ejecutor_web.leer_texto(pedido) == {}   # lo que mandamos no se lee como archivos devueltos


def test_con_archivos_permitidos_solo_se_mandan_esos(tarea):
    """2026-12-03: «no dependas de index.html ni de juego.js» adjuntaba los dos y el boceto no cabía."""
    (tarea / "index.html").write_text("<p>" + "x" * 30_000 + "</p>", encoding="utf-8")
    encargo = ("OBJETIVO: un boceto nuevo. No dependas de index.html ni de puente/suma.py.\n\n"
               "ARCHIVOS PERMITIDOS: boceto-inicio.html (nuevo)\nNO TOCAR: todo lo demás.")
    pedido, permitidos = ejecutor_web.armar_pedido(str(tarea), encargo)
    assert permitidos == ["boceto-inicio.html"]
    assert "ARCHIVO ACTUAL" not in pedido and len(pedido) < 2_000


def test_la_etiqueta_del_bloque_y_un_titulo_repetido_no_entran_al_archivo():
    """2026-12-03: ChatGPT web dejó «HTML» y «ARCHIVO: boceto-inicio.html» como primeras líneas del boceto."""
    respuesta = ("ARCHIVO: boceto-inicio.html\nHTML\nARCHIVO: boceto-inicio.html\n<!DOCTYPE html>\n<p>hola</p>\n"
                 "FIN DEL ARCHIVO\nRESUMEN: listo")
    assert ejecutor_web.leer_texto(respuesta) == {"boceto-inicio.html": "<!DOCTYPE html>\n<p>hola</p>\n"}
    respuesta = "ARCHIVO: a.py\npython\nimport os\nFIN DEL ARCHIVO"
    assert ejecutor_web.leer_texto(respuesta) == {"a.py": "import os\n"}
    respuesta = "ARCHIVO: notas.md\nHola\nFIN DEL ARCHIVO"     # una palabra que no es etiqueta se queda
    assert ejecutor_web.leer_texto(respuesta) == {"notas.md": "Hola\n"}
