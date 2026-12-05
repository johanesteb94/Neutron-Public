"""Pruebas del navegador de asesores dentro de la app (puente/asesores_web.py) y de sus
rutas y herramienta MCP. Las ventanas son falsas: devuelven valores guionados para cada
fragmento de JavaScript. Nunca se abre un navegador real."""

import json
import shutil
import subprocess
import threading
import time

import anyio
import pytest
from fastapi.testclient import TestClient

from puente import asesores_web, escritorio, panel, registro
from puente.privacidad import ErrorPrivacidad
import servidor_mcp


def _tipo(js):
    for t in ("estado", "escribir", "terminado", "leer", "ocupado"):
        if f"asesores-web: {t}" in js:
            return t
    return "?"


class VentanasFalsas:
    """Adaptador de ventanas falso: devuelve valores guionados según el fragmento de JS."""

    def __init__(self, estado="", leer="respuesta de prueba", terminado=("1",)):
        self.estado = estado                      # lo que devuelve el JS de estado
        self.leer = leer                          # lo que devuelve el JS de leer
        self.terminado = list(terminado)          # respuestas sucesivas del JS de terminado
        self.ultimo_terminado = self.terminado[-1] if self.terminado else "1"
        self.llamadas = []                        # (plataforma, tipo)
        self.escribir_js = None

    def abrir(self, plataforma):
        self.llamadas.append(("abrir", plataforma))

    def ejecutar(self, plataforma, js):
        tipo = _tipo(js)
        self.llamadas.append((plataforma, tipo))
        if tipo == "estado":
            return self.estado
        if tipo == "escribir":
            self.escribir_js = js
            return ""
        if tipo == "terminado":
            if self.terminado:
                self.ultimo_terminado = self.terminado.pop(0)
            return self.ultimo_terminado
        if tipo == "leer":  # como una página real: antes de preguntar no hay respuesta nueva
            return self.leer if self.enviado() else ""
        return ""

    def enviado(self):
        return self.escribir_js is not None

    def tipos(self):
        return [t for _, t in self.llamadas]


@pytest.fixture
def navegador_temporal(tmp_path, monkeypatch):
    """bandeja y base de datos en tmp_path; activo en true; sin esperas reales."""
    monkeypatch.setattr(asesores_web, "BANDEJA", tmp_path / "bandeja")
    monkeypatch.setattr(asesores_web, "RAIZ", tmp_path)
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setitem(asesores_web.CONFIG, "asesores_web",
                        {"activo": True, "ritmo_s": 20, "intervalo_s": 2, "tiempo_max_s": 240})
    monkeypatch.setattr(asesores_web, "_dormir", lambda s: None)  # sin esperas reales
    monkeypatch.setattr(asesores_web, "IGUAL_S", 0.3)  # dos respuestas iguales seguidas: sin esperar 8 s
    return tmp_path


# ---- NavegadorAsesores.preguntar ---------------------------------------------

def test_preguntar_escribe_espera_y_lee(navegador_temporal):
    v = VentanasFalsas(terminado=("", "1"), leer="respuesta de prueba")
    nav = asesores_web.NavegadorAsesores(v)

    texto = nav.preguntar("chatgpt", "¿cómo pagino?", "orquestador")

    assert texto == "respuesta de prueba"
    tipos = v.tipos()
    assert "escribir" in tipos and "terminado" in tipos and "leer" in tipos
    assert "¿cómo pagino?" in v.escribir_js


def test_detecta_login_y_no_escribe(navegador_temporal):
    v = VentanasFalsas(estado="login")
    nav = asesores_web.NavegadorAsesores(v)

    with pytest.raises(RuntimeError, match="Inicia sesión en ChatGPT"):
        nav.preguntar("chatgpt", "hola", "orquestador")

    assert "escribir" not in v.tipos()


def test_detecta_captcha_y_no_escribe(navegador_temporal):
    v = VentanasFalsas(estado="captcha")
    nav = asesores_web.NavegadorAsesores(v)

    with pytest.raises(RuntimeError, match="CAPTCHA"):
        nav.preguntar("chatgpt", "hola", "orquestador")

    assert "escribir" not in v.tipos()


def test_una_consulta_a_la_vez(navegador_temporal):
    """El Lock global: dos consultas concurrentes nunca se solapan en la parte crítica."""
    en_curso = {"n": 0, "max": 0}

    class V:
        def abrir(self, p):
            pass

        def ejecutar(self, p, js):
            if _tipo(js) == "leer":
                en_curso["n"] += 1
                en_curso["max"] = max(en_curso["max"], en_curso["n"])
                time.sleep(0.05)  # deja tiempo para que otra consulta entre si no hubiera lock
                en_curso["n"] -= 1
                return "respuesta"
            if _tipo(js) == "terminado":
                return "1"
            return ""

    nav = asesores_web.NavegadorAsesores(V())
    resultados = {}

    def correr(pregunta):
        resultados[pregunta] = nav.preguntar("chatgpt", pregunta, "orquestador")

    hilos = [threading.Thread(target=correr, args=(f"q{i}",)) for i in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert en_curso["max"] == 1
    assert all(r == "respuesta" for r in resultados.values())


def test_ritmo_entre_consultas_de_la_misma_plataforma(navegador_temporal, monkeypatch):
    reloj = {"t": 0.0}
    dormidas = []
    monkeypatch.setattr(asesores_web, "_reloj", lambda: reloj["t"])
    monkeypatch.setattr(asesores_web, "_dormir",
                        lambda s: (dormidas.append(s), reloj.__setitem__("t", reloj["t"] + s)))

    nav = asesores_web.NavegadorAsesores(VentanasFalsas())
    nav.preguntar("chatgpt", "uno", "orquestador")
    dormidas.clear()
    nav.preguntar("chatgpt", "dos", "orquestador")

    # La segunda consulta esperó ritmo_s (20 s) antes de escribir.
    assert any(abs(d - 20.0) < 1e-6 for d in dormidas)


def test_vence_el_tiempo_con_error_claro(navegador_temporal, monkeypatch):
    reloj = {"t": 0.0}
    monkeypatch.setattr(asesores_web, "_reloj", lambda: reloj["t"])
    monkeypatch.setattr(asesores_web, "_dormir",
                        lambda s: reloj.__setitem__("t", reloj["t"] + s))
    v = VentanasFalsas(terminado=("",))  # nunca termina

    nav = asesores_web.NavegadorAsesores(v)
    with pytest.raises(RuntimeError, match="no terminó en 10 s"):
        nav.preguntar("chatgpt", "hola", "orquestador", tiempo_max_s=10)


def test_guarda_en_bandeja_sin_pisar(navegador_temporal):
    nav = asesores_web.NavegadorAsesores(VentanasFalsas(leer="respuesta"))

    nav.preguntar("chatgpt", "misma pregunta", "orquestador")
    nav.preguntar("chatgpt", "misma pregunta", "orquestador")

    archivos = sorted((navegador_temporal / "bandeja").glob("*.md"))
    assert len(archivos) == 2
    assert any(a.name.endswith("-2.md") for a in archivos)
    contenido = archivos[0].read_text(encoding="utf-8")
    assert "## Decisión de Claude" in contenido
    assert "pendiente de revisión de Claude" in contenido


def test_solo_local_se_rechaza(navegador_temporal, monkeypatch):
    def rechazar(proyecto):
        raise ErrorPrivacidad(f"El proyecto '{proyecto}' es solo_local: su contenido no puede ir a la nube.")
    monkeypatch.setattr(asesores_web, "exigir_nube", rechazar)

    v = VentanasFalsas()
    nav = asesores_web.NavegadorAsesores(v)

    with pytest.raises(ErrorPrivacidad):
        nav.preguntar("chatgpt", "hola", "privado")

    assert "escribir" not in v.tipos()


def test_apagado_por_defecto_sin_config(navegador_temporal, monkeypatch):
    monkeypatch.setitem(asesores_web.CONFIG, "asesores_web", {})  # paquete comunitario: sin activo

    nav = asesores_web.NavegadorAsesores(VentanasFalsas())
    with pytest.raises(RuntimeError, match="apagado"):
        nav.preguntar("chatgpt", "hola", "orquestador")


# ---- Rutas del panel ---------------------------------------------------------

@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    return tmp_path


def test_estado_sin_app(base):
    c = TestClient(panel.app)
    r = c.get("/api/asesores_web/estado")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["disponible"] is False
    assert "Neutron-app.bat" in d["mensaje"]


def test_rutas_403_sin_x_orq_y_409_sin_app(base):
    c = TestClient(panel.app)
    # Sin X-Orq: 403.
    assert c.post("/api/asesores_web/abrir", json={"plataforma": "chatgpt"}).status_code == 403
    assert c.post("/api/asesores_web/preguntar",
                  json={"plataforma": "chatgpt", "pregunta": "x", "proyecto": "orquestador"}).status_code == 403
    # Con X-Orq pero sin app de escritorio: 409 con el mensaje claro.
    r = c.post("/api/asesores_web/preguntar",
               json={"plataforma": "chatgpt", "pregunta": "x", "proyecto": "orquestador"},
               headers={"X-Orq": "1"})
    assert r.status_code == 409
    assert "Neutron-app.bat" in r.json()["detail"]


def test_ruta_preguntar_con_app_falsa(base, monkeypatch):
    class NavFalsa:
        ultimo_archivo = "bandeja/x.md"

        @staticmethod
        def activo():
            return True

        @staticmethod
        def plataformas():
            return []

        def abrir(self, plataforma):
            pass

        def preguntar(self, plataforma, pregunta, proyecto):
            return "respuesta del navegador"

    monkeypatch.setattr(escritorio, "navegador_asesores", lambda: NavFalsa())
    c = TestClient(panel.app)
    r = c.post("/api/asesores_web/preguntar",
               json={"plataforma": "chatgpt", "pregunta": "x", "proyecto": "orquestador"},
               headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    assert r.json()["respuesta"] == "respuesta del navegador"


def test_ruta_estado_por_pasos_sin_x_orq(base, monkeypatch):
    class NavFalsa:
        @staticmethod
        def activo():
            return True

        def estado(self):
            return {"chatgpt": {"paso": "esperar", "error": "no respondió"}}

    monkeypatch.setattr(escritorio, "navegador_asesores", lambda: NavFalsa())
    c = TestClient(panel.app)
    r = c.get("/api/asesores/estado")  # solo lectura: sin X-Orq
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["activo"] is True
    assert d["plataformas"]["chatgpt"]["paso"] == "esperar"
    assert "no respondió" in d["plataformas"]["chatgpt"]["error"]


def test_ruta_probar_exige_x_orq_y_no_envia(base, monkeypatch):
    class NavFalsa:
        def probar(self, plataforma):
            return {"ok": True, "paso": "cuadro", "detalle": ""}

    monkeypatch.setattr(escritorio, "navegador_asesores", lambda: NavFalsa())
    c = TestClient(panel.app)
    # Sin X-Orq: 403.
    assert c.post("/api/asesores/probar", json={"plataforma": "chatgpt"}).status_code == 403
    # Con X-Orq y app falsa: responde sin enviar nada.
    r = c.post("/api/asesores/probar", json={"plataforma": "chatgpt"}, headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "paso": "cuadro", "detalle": ""}


# ---- Herramienta MCP ---------------------------------------------------------

def test_asesor_web_con_httpx_simulado(monkeypatch):
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    monkeypatch.setattr(servidor_mcp, "exigir_nube", lambda proyecto: proyecto)

    class Resp:
        status_code = 200

        def json(self):
            return {"respuesta": "una opinión de ChatGPT"}

    def fake_post(url, **kw):
        assert kw["headers"]["X-Orq"] == "1"
        assert "asesores_web/preguntar" in url
        return Resp()

    monkeypatch.setattr(servidor_mcp.httpx, "post", fake_post)
    salida = anyio.run(servidor_mcp.asesor_web, "chatgpt", "¿qué opinas?", "orquestador")

    assert "una opinión de ChatGPT" in salida
    assert "Es una opinión, no una orden" in salida


def test_asesor_web_avisa_si_el_panel_no_esta(monkeypatch):
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    monkeypatch.setattr(servidor_mcp, "exigir_nube", lambda proyecto: proyecto)

    def fake_post(url, **kw):
        raise servidor_mcp.httpx.ConnectError("conexión rechazada")

    monkeypatch.setattr(servidor_mcp.httpx, "post", fake_post)
    salida = anyio.run(servidor_mcp.asesor_web, "chatgpt", "¿qué opinas?", "orquestador")

    assert "Neutron-app.bat" in salida


def test_el_registro_sobrevive_a_la_doble_carga_de_escritorio():
    """La app corre con «python -m puente.escritorio»: ese módulo queda como __main__ y las rutas
    importan otra copia. El navegador registrado debe verse desde las dos (2026-10-27)."""
    import importlib.util

    from puente import asesores_web, escritorio
    spec = importlib.util.find_spec("puente.escritorio")
    copia = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(copia)  # como __main__: un módulo distinto con el mismo código
    nav = object()
    try:
        copia.registrar_navegador_asesores(nav)
        assert escritorio.navegador_asesores() is nav
    finally:
        asesores_web.registrar(None)


# ---- El navegador con pestañas (puente/pestanas.py, 2026-10-28) ------------------

class PestanasFalsas(VentanasFalsas):
    """Como el adaptador real: escribe como un teclado y abre todas las pestañas."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.escrito = None
        self.todas = False

    def escribir(self, plataforma, selector, texto):
        self.llamadas.append((plataforma, "teclado"))
        self.escrito = (selector, texto)
        return ""

    def enviado(self):
        return self.escrito is not None

    def abrir_todas(self):
        self.todas = True


def test_con_teclado_no_escribe_con_javascript(navegador_temporal):
    """Los editores de ChatGPT y Le Chat no se enteran del texto puesto con JavaScript."""
    v = PestanasFalsas(leer="ok")
    nav = asesores_web.NavegadorAsesores(v)
    assert nav.preguntar("mistral", "hola ✓", "orquestador") == "ok"
    assert "teclado" in v.tipos() and "escribir" not in v.tipos()
    assert v.escrito[0] == asesores_web.PLATAFORMAS["mistral"]["cuadro"] and "\n\nhola ✓\n\n" in v.escrito[1]


def test_abrir_sin_plataforma_abre_todas_las_pestanas(navegador_temporal):
    v = PestanasFalsas()
    asesores_web.NavegadorAsesores(v).abrir("")
    assert v.todas


def test_lo_que_no_contesta_a_tiempo_se_dice_y_suelta_el_turno(navegador_temporal):
    """El 2026-10-27 una consulta colgada dejaba tomado el lock y las siguientes esperaban siempre.
    Un TimeoutError deja el candado de su plataforma libre y estado() dice el paso y el error."""
    class Lenta(PestanasFalsas):
        def ejecutar(self, plataforma, js):
            raise TimeoutError("JavaScript en chatgpt: no terminó en 15 s.")
    nav = asesores_web.NavegadorAsesores(Lenta())
    with pytest.raises(RuntimeError, match="no respondió"):
        nav.preguntar("chatgpt", "hola", "orquestador")
    assert nav._bloqueos["chatgpt"].acquire(blocking=False)  # el turno quedó libre
    nav._bloqueos["chatgpt"].release()
    est = nav.estado()["chatgpt"]
    assert est["paso"] == "sesion"
    assert "no respondió" in est["error"]


def test_consultas_a_plataformas_distintas_no_se_bloquean(navegador_temporal):
    """Candado por plataforma: la rápida termina sin esperar a la lenta (que duerme)."""
    import time as _time

    lenta_leyendo = threading.Event()
    lenta_termino = threading.Event()

    class Adaptador:
        def abrir(self, p):
            pass

        def ejecutar(self, p, js):
            tipo = _tipo(js)
            if tipo == "leer":
                if p == "gemini":
                    lenta_leyendo.set()
                    _time.sleep(1.0)
                    lenta_termino.set()
                return "respuesta"
            if tipo == "terminado":
                return "1"
            return ""

        def escribir(self, p, selector, texto):
            return ""

    nav = asesores_web.NavegadorAsesores(Adaptador())
    resultados = {}

    def correr(p):
        resultados[p] = nav.preguntar(p, "hola", "orquestador")

    lenta = threading.Thread(target=correr, args=("gemini",))
    lenta.start()
    assert lenta_leyendo.wait(2), "la lenta no llegó a leer"
    rapida = threading.Thread(target=correr, args=("chatgpt",))
    rapida.start()
    rapida.join(timeout=2)
    assert resultados.get("chatgpt") == "respuesta"
    assert not lenta_termino.is_set(), "la rápida esperó a la lenta"
    lenta.join(timeout=3)
    assert resultados.get("gemini") == "respuesta"


def test_estado_devuelve_las_cuatro_plataformas(navegador_temporal):
    nav = asesores_web.NavegadorAsesores(VentanasFalsas())
    est = nav.estado()
    # Las cuatro de siempre, más las de asesores_web.extra si este equipo tiene alguna (equipo.yaml).
    assert set(est) == set(asesores_web.PLATAFORMAS) >= {"chatgpt", "deepseek", "gemini", "mistral"}
    for p in est:
        assert set(est[p]) >= {"paso", "error", "hora", "ultima_consulta", "ultimo_archivo"}


def test_no_devuelve_la_respuesta_anterior(navegador_temporal):
    """Medido en vivo (ChatGPT, 2026-10-28): justo después de enviar, la página aún muestra la respuesta
    anterior y parece terminada. La 2.ª pregunta devolvía la 1.ª respuesta."""
    class Carrera(PestanasFalsas):
        def __init__(self):
            super().__init__(leer="vieja")
            self.lecturas_tras_enviar = 0

        def ejecutar(self, plataforma, js):
            if _tipo(js) == "leer" and self.enviado():
                self.lecturas_tras_enviar += 1
                return "vieja" if self.lecturas_tras_enviar < 3 else "nueva"
            if _tipo(js) == "leer":
                return "vieja"
            return super().ejecutar(plataforma, js)
    assert asesores_web.NavegadorAsesores(Carrera()).preguntar("chatgpt", "otra", "orquestador") == "nueva"


def test_una_respuesta_identica_a_la_anterior_se_acepta_al_rato(navegador_temporal, monkeypatch):
    reloj = {"t": 0.0}
    monkeypatch.setattr(asesores_web, "_reloj", lambda: reloj["t"])
    monkeypatch.setattr(asesores_web, "_dormir", lambda s: reloj.__setitem__("t", reloj["t"] + s))

    class Igual(PestanasFalsas):
        def ejecutar(self, plataforma, js):
            return "igual" if _tipo(js) == "leer" else super().ejecutar(plataforma, js)
    assert asesores_web.NavegadorAsesores(Igual()).preguntar("chatgpt", "repite", "orquestador") == "igual"
    assert asesores_web.IGUAL_S <= reloj["t"] < asesores_web.IGUAL_S + 10


# ---- Reconocer la respuesta aunque cambie la página, y la traza (2026-10-30) ------------------

class Guionada(PestanasFalsas):
    """«terminado» nunca dice nada (la página cambió); leer sigue un guion, antes y después de enviar."""

    def __init__(self, lecturas, ocupado=""):
        super().__init__()
        self.lecturas, self.ocupado = list(lecturas), ocupado

    def ejecutar(self, plataforma, js):
        tipo = _tipo(js)
        if tipo == "leer":
            if not self.enviado():
                return ""
            return self.lecturas.pop(0) if len(self.lecturas) > 1 else self.lecturas[0]
        if tipo == "ocupado":
            return self.ocupado
        if tipo == "terminado":
            return ""
        return ""


@pytest.fixture
def reloj_falso(monkeypatch):
    reloj = {"t": 0.0}
    monkeypatch.setattr(asesores_web, "_reloj", lambda: reloj["t"])
    monkeypatch.setattr(asesores_web, "_dormir", lambda s: reloj.__setitem__("t", reloj["t"] + s))
    return reloj


def test_una_respuesta_corta_se_acepta_al_quedar_estable(navegador_temporal, reloj_falso):
    """Medido hoy: DeepSeek y Gemini contestaban «listo» en 4 s y Neutron esperaba hasta los 90 s."""
    nav = asesores_web.NavegadorAsesores(Guionada(["listo"]))
    assert nav.preguntar("deepseek", "hola", "orquestador") == "listo"
    assert asesores_web.ESTABLE_S <= reloj_falso["t"] < 40


def test_con_el_boton_de_detener_no_se_acepta_y_el_error_dice_que_leyo(navegador_temporal, reloj_falso):
    nav = asesores_web.NavegadorAsesores(Guionada(["pensando"], ocupado="1"))
    with pytest.raises(RuntimeError, match="lo último que leí: «pensando»"):
        nav.preguntar("deepseek", "hola", "orquestador", tiempo_max_s=30)


def test_el_error_dice_si_no_leyo_nada(navegador_temporal, reloj_falso):
    nav = asesores_web.NavegadorAsesores(Guionada([""]))
    with pytest.raises(RuntimeError, match="no leí ninguna respuesta"):
        nav.preguntar("deepseek", "hola", "orquestador", tiempo_max_s=30)


def test_mientras_el_texto_cambia_no_se_acepta_por_estabilidad(navegador_temporal, reloj_falso):
    """Cada lectura es distinta y no crece: no llega a estar estable hasta que deja de cambiar."""
    guion = [f"texto {i}" for i in range(10)] + ["final"]
    assert asesores_web.NavegadorAsesores(Guionada(guion)).preguntar("deepseek", "hola", "orquestador") == "final"
    assert reloj_falso["t"] >= 10 * asesores_web.INTERVALO_S


def test_los_fragmentos_medidos_hoy():
    assert "Leer en voz alta" in asesores_web.PLATAFORMAS["deepseek"]["terminado"]
    assert "model-response" in asesores_web.PLATAFORMAS["gemini"]["terminado"]
    assert "ha dicho" in asesores_web.PLATAFORMAS["gemini"]["leer"]


def test_asesor_web_dice_donde_quedo_y_deja_nota_en_el_tablero(navegador_temporal, monkeypatch):
    from puente import tablero
    monkeypatch.setattr(tablero, "RAIZ", navegador_temporal)
    monkeypatch.setattr(servidor_mcp, "exigir_nube", lambda p: p)
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    monkeypatch.setattr(servidor_mcp, "_asesor_web_http", lambda *a: ("mi respuesta", "bandeja\\x.md"))
    item = tablero.agregar("Mi pendiente")

    salida = anyio.run(servidor_mcp.asesor_web, "chatgpt", "¿qué opinas?", "orquestador", item)
    assert "mi respuesta" in salida and "Quedó en: bandeja" in salida and f"#{item}" in salida
    nota = tablero.listar()[0]["notas"][-1]
    assert nota["autor"] == "asesor-chatgpt" and "¿qué opinas?" in nota["texto"] and "mi respuesta" in nota["texto"]

    # Un pendiente que no existe no hace perder la respuesta.
    salida = anyio.run(servidor_mcp.asesor_web, "chatgpt", "otra", "orquestador", 999)
    assert "mi respuesta" in salida and "no quedó la nota" in salida


def test_todo_el_js_es_valido(tmp_path):
    """Un «\\n» dentro de un comentario // de estas cadenas de Python se vuelve un salto de línea real: el resto
    queda como código, el script falla y la lectura vuelve vacía (pasó con Mistral, y solo se vio en vivo)."""
    node = shutil.which("node")
    if not node:
        pytest.skip("sin Node en este equipo")
    fragmentos = [asesores_web.JS_ESTADO, asesores_web.JS_OCUPADO, asesores_web.JS_ESCRIBIR, asesores_web.JS_PAGINA,
                  asesores_web.JS_PIDE_REENVIO, asesores_web.JS_REINTENTAR, asesores_web.JS_ENVIAR,
                  asesores_web._js_quedo("chatgpt", "Hola «Soy» Neutron \\ 'x'")]
    for conf in [*asesores_web.PLATAFORMAS.values(), *asesores_web.TIPOS.values()]:
        fragmentos += [conf["terminado"], conf["leer"]]
    for n, js in enumerate(fragmentos):
        archivo = tmp_path / f"{n}.js"
        archivo.write_text(js, encoding="utf-8")
        r = subprocess.run([node, "--check", str(archivo)], capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, f"{js[:60]}\n{r.stderr}"


def test_un_aviso_de_error_de_la_pagina_no_se_guarda_como_respuesta(navegador_temporal, reloj_falso):
    nav = asesores_web.NavegadorAsesores(Guionada(["No se pudo cargar esta respuesta."]))
    with pytest.raises(RuntimeError, match="la página dice"):
        nav.preguntar("chatgpt", "hola", "orquestador")
    assert not list(asesores_web.BANDEJA.glob("*.md"))



# ---- cortesía y reenvío (2026-11-11) ---------------------------------------------------------

def test_el_mensaje_saluda_se_presenta_y_agradece_pero_la_bandeja_guarda_la_pregunta(navegador_temporal):
    v = VentanasFalsas(terminado=("1",), leer="claro, aquí va")
    asesores_web.NavegadorAsesores(v).preguntar("chatgpt", "¿Qué opinas del plan?", "orquestador")
    assert "Soy Neutron" in v.escribir_js or "Te escribe Neutron" in v.escribir_js
    assert "Qué opinas del plan?" in v.escribir_js and "racias" in v.escribir_js
    guardado = next(asesores_web.BANDEJA.glob("*.md")).read_text(encoding="utf-8")
    assert "¿Qué opinas del plan?" in guardado and "Soy Neutron" not in guardado
    asesores_web.CONFIG["asesores_web"]["cortesia"] = False
    assert asesores_web.con_cortesia("hola") == "hola"


class PideReenvio(Guionada):
    """La primera vez la página no contesta y pide «vuelve a enviar»; al reenviar, contesta."""

    def __init__(self, con_boton):
        super().__init__([""])
        self.envios, self.con_boton, self.clics = 0, con_boton, 0

    def escribir(self, plataforma, selector, texto):
        self.envios += 1
        return super().escribir(plataforma, selector, texto)

    def ejecutar(self, plataforma, js):
        if "asesores-web: reenvio" in js:
            return "1" if self.envios + self.clics == 1 else ""
        if "asesores-web: reintentar" in js:
            self.clics += self.con_boton
            return "1" if self.con_boton else ""
        if "asesores-web: leer" in js and self.envios + self.clics >= 2:
            return "LISTO"
        return super().ejecutar(plataforma, js)


@pytest.mark.parametrize("con_boton", [True, False])
def test_si_la_pagina_pide_reenviar_se_intenta_una_vez_mas_sin_esperar_el_maximo(navegador_temporal, reloj_falso,
                                                                                   con_boton):
    v = PideReenvio(con_boton)
    assert asesores_web.NavegadorAsesores(v).preguntar("chatgpt", "hola", "orquestador", tiempo_max_s=90) == "LISTO"
    assert v.envios == (1 if con_boton else 2) and reloj_falso["t"] < 60


# ---- la pestaña recién abierta: se espera al cuadro (2026-11-05) -------------------


class VentanasCuadroTarde(VentanasFalsas):
    """La página todavía no tiene el editor la primera vez que se comprueba."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.revisiones_cuadro = 0

    def ejecutar(self, plataforma, js):
        if js.startswith("(function(){return document.querySelector("):
            self.revisiones_cuadro += 1
            return "1" if self.revisiones_cuadro > 1 else ""
        return super().ejecutar(plataforma, js)


def test_espera_al_cuadro_mientras_carga_la_pagina(navegador_temporal, monkeypatch):
    ahora = [0.0]

    def reloj():
        ahora[0] += 1.0
        return ahora[0]

    monkeypatch.setattr(asesores_web, "_reloj", reloj)
    v = VentanasCuadroTarde()
    nav = asesores_web.NavegadorAsesores(v)

    assert nav._esperar_cuadro("chatgpt") is True
    assert v.revisiones_cuadro == 2


def test_si_el_cuadro_no_aparece_se_dice_a_tiempo(navegador_temporal, monkeypatch):
    ahora = [0.0]

    def reloj():
        ahora[0] += 5.0
        return ahora[0]

    monkeypatch.setattr(asesores_web, "_reloj", reloj)
    monkeypatch.setitem(asesores_web.CONFIG, "asesores_web",
                        {"activo": True, "espera_cuadro_s": 10})
    nav = asesores_web.NavegadorAsesores(VentanasFalsas())

    assert nav._esperar_cuadro("chatgpt") is False


def test_preguntar_reintenta_si_la_pestana_acababa_de_abrir(navegador_temporal, monkeypatch):
    class UnaVezSinCuadro(VentanasFalsas):
        """La primera escritura llega antes del editor; la segunda ya lo encuentra."""

        def __init__(self):
            super().__init__(terminado=("1",), leer="respuesta de prueba")
            self.escrituras = 0

        def ejecutar(self, plataforma, js):
            if _tipo(js) == "escribir" and self.escrituras == 0:
                self.escrituras += 1
                self.llamadas.append((plataforma, "escribir"))
                return "no-box"
            return super().ejecutar(plataforma, js)

    v = UnaVezSinCuadro()
    monkeypatch.setattr(asesores_web.NavegadorAsesores, "_esperar_cuadro", lambda self, p: True)
    nav = asesores_web.NavegadorAsesores(v)

    assert nav.preguntar("chatgpt", "hola", "orquestador") == "respuesta de prueba"
    assert v.escrituras == 1


# ---- el nombre de la persona en el saludo (2026-11-12) ---------------------------------------

def test_el_saludo_dice_el_nombre_configurado(monkeypatch):
    monkeypatch.setitem(asesores_web.CONFIG, "persona", "Ana")
    monkeypatch.setitem(asesores_web.CONFIG.setdefault("asesores_web", {}), "cortesia", True)

    for saludo in asesores_web.saludos():
        assert "Ana" in saludo
        assert "dueño" not in saludo

    mensaje = asesores_web.con_cortesia("hola", eleccion=lambda xs: xs[0])
    assert "Ana" in mensaje and "hola" in mensaje


def test_sin_persona_el_saludo_es_neutro(monkeypatch):
    monkeypatch.setitem(asesores_web.CONFIG, "persona", "")

    for saludo in asesores_web.saludos():
        assert "Neutron" in saludo
        assert "dueño" not in saludo
        assert "Ana" not in saludo


# ---- el primer envío tras abrir la app (2026-11-12) -------------------------------------------

class EnterPerdido(Guionada):
    """Como ChatGPT y Gemini recién abiertos: el texto queda en el cuadro hasta que se pulsa el botón de enviar."""

    def __init__(self):
        super().__init__(["respuesta larga"])
        self.clics = 0

    def ejecutar(self, plataforma, js):
        if "asesores-web: quedo" in js:
            return "" if self.clics else "1"
        if "asesores-web: enviar" in js:
            self.clics += 1
            return "1"
        if "asesores-web: leer" in js and not self.clics:
            return ""
        return super().ejecutar(plataforma, js)


def test_si_el_mensaje_queda_sin_enviar_se_pulsa_enviar_una_sola_vez(navegador_temporal, reloj_falso):
    v = EnterPerdido()
    assert asesores_web.NavegadorAsesores(v).preguntar("gemini", "hola", "orquestador") == "respuesta larga"
    assert v.clics == 1


class NuncaSeEnvia(Guionada):
    """2026-12-04: el mensaje quedó en el cuadro aunque se pulsó «Enviar»; antes se esperaba el máximo (240 s)."""

    def __init__(self):
        super().__init__(["no debería leerse"])
        self.clics = 0

    def ejecutar(self, plataforma, js):
        if "asesores-web: quedo" in js:
            return "1"
        if "asesores-web: enviar" in js:
            self.clics += 1
            return "1"
        return super().ejecutar(plataforma, js)


def test_si_el_mensaje_nunca_sale_falla_ya_con_ese_motivo(navegador_temporal, reloj_falso):
    v = NuncaSeEnvia()
    with pytest.raises(RuntimeError, match="quedó escrito sin enviar"):
        asesores_web.NavegadorAsesores(v).preguntar("chatgpt", "hola", "orquestador")
    assert v.clics == 3


def test_dos_plataformas_no_escriben_a_la_vez(navegador_temporal, reloj_falso):
    """El teclado de CDP va al elemento con foco: mientras una escribe y confirma el envío, la otra espera."""
    import threading
    dentro, maximo, cerrojo = [0], [0], threading.Lock()

    class Lenta(Guionada):
        def escribir(self, plataforma, selector, texto):
            with cerrojo:
                dentro[0] += 1
                maximo[0] = max(maximo[0], dentro[0])
            time.sleep(0.05)
            with cerrojo:
                dentro[0] -= 1
            return super().escribir(plataforma, selector, texto)

    errores = []
    # La base ya existe en la app real; aquí se crea antes, para no medir la carrera de sus migraciones.
    asesores_web.NavegadorAsesores(Lenta(["respuesta"])).preguntar("mistral", "hola", "orquestador")
    maximo[0] = 0

    def una(p):
        try:
            asesores_web.NavegadorAsesores(Lenta(["respuesta"])).preguntar(p, "hola", "orquestador")
        except Exception as e:  # noqa: BLE001
            errores.append(e)

    hilos = [threading.Thread(target=una, args=(p,)) for p in ("chatgpt", "gemini")]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(10)
    assert not errores and maximo[0] == 1


def test_el_lector_de_chatgpt_no_toma_la_encuesta_ni_el_pensando_como_respuesta(tmp_path):
    """Medido 2026-11-12: con una pregunta larga leyó «ChatGPT¿Te gusta esta personalidad?» como la respuesta."""
    node = shutil.which("node")
    if not node:
        pytest.skip("sin Node en este equipo")
    leer = asesores_web.PLATAFORMAS["chatgpt"]["leer"]
    for pagina, esperado in (("Dijiste: x ChatGPT dijo: ChatGPT¿Te gusta esta personalidad?", ""),
                             ("Dijiste: x ChatGPT dijo: Pensando durante 5 s", ""),
                             ("Dijiste: x ChatGPT dijo: Ana Pérez.\n\n¿Te gusta esta personalidad?", "Ana Pérez."),
                             ("Dijiste: x ChatGPT dijo: Una respuesta. ChatGPT puede cometer errores.", "Una respuesta.")):
        guion = tmp_path / "leer.js"
        guion.write_text("var document={body:{innerText:%s},querySelector:function(){return {innerText:%s}},"
                         "querySelectorAll:function(){return []}};\nconsole.log(JSON.stringify(%s));"
                         % (json.dumps(pagina), json.dumps(pagina), leer.strip().rstrip(";")), encoding="utf-8")
        r = subprocess.run([node, str(guion)], capture_output=True, text=True, encoding="utf-8")
        assert r.returncode == 0, r.stderr
        assert json.loads(r.stdout) == esperado, pagina


def test_plataformas_extra_de_open_webui_desde_la_config():
    """asesores_web.extra (equipo.yaml) suma instancias de Open WebUI sin poner su dirección en el código."""
    conf = {"extra": {
        "uni": {"nombre": "Mi Uni", "url": "https://ia.ejemplo.edu/?model=x", "tipo": "open_webui"},
        "sin_https": {"url": "http://ia.ejemplo.edu/"},
        "tipo_raro": {"url": "https://ia.ejemplo.edu/", "tipo": "otro"},
        "chatgpt": {"url": "https://ia.ejemplo.edu/"},       # no pisa una plataforma medida
        "MAL CLAVE": {"url": "https://ia.ejemplo.edu/"},
        "texto": "no es un dict",
    }}
    extra = asesores_web._extras(conf)
    assert list(extra) == ["uni"]
    uni = extra["uni"]
    assert uni["nombre"] == "Mi Uni" and uni["url"] == "https://ia.ejemplo.edu/?model=x"
    assert "#chat-input" in uni["cuadro"] and "chat-assistant" in uni["leer"] and "egenera" in uni["terminado"]
    assert asesores_web._extras({}) == {} and asesores_web._extras(None) == {}


def test_el_segundo_reintento_de_envio_es_un_enter_con_el_foco(navegador_temporal, reloj_falso):
    """2026-12-04: el botón no siempre se encuentra; el segundo reintento pulsa Enter como un teclado."""
    class EnterTarde(PestanasFalsas):
        def __init__(self):
            super().__init__(leer="respuesta")
            self.enters, self.clics = 0, 0

        def pulsar_enter(self, plataforma, selector):
            self.enters += 1
            return ""

        def ejecutar(self, plataforma, js):
            if "asesores-web: quedo" in js:
                return "" if self.enters else "1"
            if "asesores-web: enviar" in js:
                self.clics += 1
                return ""
            return super().ejecutar(plataforma, js)
    v = EnterTarde()
    assert asesores_web.NavegadorAsesores(v).preguntar("chatgpt", "hola", "orquestador") == "respuesta"
    assert (v.clics, v.enters) == (1, 1)
