"""Neutron en reposo no debe gastar (2026-11-18): lo medido y lo que lo corrige.

- /api/estado pesaba 845 KB cada 2 s → historial liviano y ETag (304 si nada cambió);
- la tarjeta «Tu equipo» tardaba 8,8 s → puertos cerrados sin esperar 2 s, un solo cliente httpx y memoria de los
  procesos lentos guardada;
- las pestañas de asesores ocupaban 1,56 GB → se cierran solas tras un rato sin uso;
- cerrar la app dejaba OpenCode y el broker corriendo → se apagan si ninguna tarea está en curso.
"""

import socket
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from puente import arranque, local, panel, pestanas, recursos, registro


@pytest.fixture
def base_temporal(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    return registro.conectar()


def _tarea(con, estado, especificacion="x" * 5000, diff="+" * 20000):
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="deepseek",
                               especificacion=especificacion)
    registro.actualizar_tarea(con, tid, estado=estado, diff=diff, resumen="r" * 3000)
    return tid


# ---- /api/estado ------------------------------------------------------------------------------------

def test_historial_liviano_sin_diff_y_recortado_salvo_lo_activo():
    vieja = panel._liviana({"estado": "correcta", "especificacion": "e" * 5000, "resumen": "r" * 3000, "diff": "+"})
    assert "diff" not in vieja
    assert len(vieja["especificacion"]) == panel.CORTE_HISTORIAL["especificacion"] + 1  # + «…»
    assert len(vieja["resumen"]) == panel.CORTE_HISTORIAL["resumen"] + 1
    activa = panel._liviana({"estado": "por_revisar", "especificacion": "e" * 5000, "diff": "+"})
    assert "diff" not in activa and len(activa["especificacion"]) == 5000   # «Ahora» la muestra completa


def test_estado_pesa_poco_y_contesta_304_si_nada_cambio(base_temporal):
    for _ in range(30):
        _tarea(base_temporal, "correcta")
    cliente = TestClient(panel.app)
    r = cliente.get("/api/estado")
    assert r.status_code == 200 and r.headers.get("etag")
    assert len(r.content) < 80_000, f"pesa {len(r.content)} bytes"   # con diff y encargos completos eran ~800 KB
    assert "diff" not in r.json()["historial"][0]
    r2 = cliente.get("/api/estado", headers={"If-None-Match": r.headers["etag"]})
    assert r2.status_code == 304 and not r2.content
    _tarea(base_temporal, "correcta")
    r3 = cliente.get("/api/estado", headers={"If-None-Match": r.headers["etag"]})
    assert r3.status_code == 200 and r3.headers["etag"] != r.headers["etag"]


# ---- servicios locales ------------------------------------------------------------------------------

def _puerto_cerrado() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    puerto = s.getsockname()[1]
    s.close()
    return puerto


def test_puerto_cerrado_contesta_al_instante():
    puerto = _puerto_cerrado()
    inicio = time.perf_counter()
    with pytest.raises(httpx.ConnectError):
        local.get(f"http://127.0.0.1:{puerto}/api/ps")
    assert time.perf_counter() - inicio < 1.0   # Windows tardaba ~2 s por cada intento


def test_un_solo_cliente_para_lo_local():
    assert local.cliente() is local.cliente()


class _Lento:
    def __init__(self, pid, demora):
        self.pid, self.info, self.demora, self.llamadas = pid, {"name": "sistema.exe"}, demora, 0

    def memory_info(self):
        self.llamadas += 1
        time.sleep(self.demora)
        return type("M", (), {"private": 1024, "rss": 1024})()


def test_la_memoria_de_los_procesos_lentos_se_guarda(monkeypatch):
    monkeypatch.setattr(recursos, "_lentos", {})
    lento, rapido = _Lento(9001, recursos.LENTO_S * 3), _Lento(9002, 0)
    for _ in range(3):
        assert recursos._memoria(lento) == 1024 and recursos._memoria(rapido) == 1024
    assert lento.llamadas == 1 and rapido.llamadas == 3


# ---- pestañas de asesores ---------------------------------------------------------------------------

def test_pestanas_sin_uso_quedan_para_cerrar_y_las_ocupadas_no():
    n = pestanas.PestanasAsesores(lambda: None, {}, cerrar_tras_min=15)
    n._limpiador = object()   # sin hilo de limpieza en la prueba
    n._vistas = {"gemini": (None, None), "chatgpt": (None, None), "campus": (None, None)}
    ahora = time.monotonic()
    n._uso = {"gemini": ahora - 16 * 60, "chatgpt": ahora - 60, "campus": ahora - 30 * 60}
    n._ocupadas = {"campus": 1}   # una consulta en curso: no se cierra aunque lleve rato
    assert n.inactivas(ahora) == ["gemini"]
    nunca = pestanas.PestanasAsesores(lambda: None, {}, cerrar_tras_min=0)
    nunca._vistas, nunca._uso = dict(n._vistas), dict(n._uso)
    assert nunca._cerrar_tras_s == 0


# ---- al cerrar la app -------------------------------------------------------------------------------

def test_al_cerrar_apaga_opencode_y_broker_si_no_hay_tareas(base_temporal, monkeypatch):
    llamados = []
    monkeypatch.setattr(arranque.opencode, "apagar", lambda: llamados.append("opencode") or True)
    from puente import broker
    monkeypatch.setattr(broker, "apagar", lambda: llamados.append("broker") or True)
    monkeypatch.setattr(arranque, "_parar", arranque.threading.Event())
    _tarea(base_temporal, "correcta")
    assert arranque.apagar_servicios() == ["apagados: OpenCode, broker"]
    assert llamados == ["opencode", "broker"] and arranque._parar.is_set()   # el vigilante ya no relanza


def test_al_cerrar_con_una_tarea_en_curso_no_corta_nada(base_temporal, monkeypatch):
    monkeypatch.setattr(arranque.opencode, "apagar", lambda: pytest.fail("no debía apagar OpenCode"))
    monkeypatch.setattr(arranque, "_parar", arranque.threading.Event())
    tid = registro.nueva_tarea(base_temporal, proyecto="p", tipo="codigo", titulo="t", ejecutor="deepseek")
    [linea] = arranque.apagar_servicios()
    assert "siguen encendidos" in linea and str(tid) in linea


def test_el_limpiador_vuelve_a_mirar_el_uso_con_el_candado():
    """inactivas() la eligió, pero alguien la usó antes de cerrarla: no se cierra (ni se llama a la UI)."""
    n = pestanas.PestanasAsesores(lambda: pytest.fail("no debía tocar la UI"), {}, cerrar_tras_min=15)
    n._limpiador = object()
    n._vistas = {"gemini": (None, None)}
    n._uso = {"gemini": time.monotonic() - 20 * 60}
    elegidas = n.inactivas()
    assert elegidas == ["gemini"]
    n.inactivas = lambda: elegidas       # la lista vieja
    n._usar("gemini", 0)                  # se usó justo después
    assert n.cerrar_inactivas() == []


def test_estado_muestra_la_ia_que_esta_trabajando_aunque_no_haya_tareas(base_temporal):
    """2026-11-18: la guía corrió 20 min en la GPU y el panel decía «en reposo»."""
    from puente import llamados
    lid = llamados.abrir("Guía de teléfono", "guia_armar: neutron-dev", modelo="bonsai-2:4b", quien="claude")
    r = TestClient(panel.app).get("/api/estado").json()
    [l] = r["llamados_en_curso"]
    assert l["a_quien"] == "Guía de teléfono" and l["modelo"] == "bonsai-2:4b" and l["quien"] == "claude"
    llamados.cerrar(lid, "ok", "listo")
    assert TestClient(panel.app).get("/api/estado").json()["llamados_en_curso"] == []


def test_el_contexto_de_ollama_se_ajusta_al_prompt():
    from puente import modelos
    assert modelos.contexto_para("hola") == 4096
    assert modelos.contexto_para("x" * 10_000) == 8192            # 4 000 tokens + 2 048 de salida
    assert modelos.contexto_para("x" * 200_000) == 32768          # nunca más que el tope
    assert modelos.contexto_para("x" * 200_000, tope=16384) == 16384
    assert modelos.contexto_para("hola", imagenes=True) == 32768  # las imágenes cuentan aparte: el tope


def test_guia_armar_vuelve_al_instante_y_se_anota(monkeypatch):
    """2026-11-18: una guía nueva tardó más de 30 min y Claude Code cortó la espera del MCP."""
    import threading as _hilos
    import anyio
    import servidor_mcp
    from puente import llamados
    soltar, termino = _hilos.Event(), _hilos.Event()

    def armar_lento(ruta):
        soltar.wait(5)
        termino.set()
        return "guía lista"
    monkeypatch.setattr(servidor_mcp.guia, "armar", armar_lento)
    monkeypatch.setattr(servidor_mcp, "proyectos", lambda: {"p": {"ruta_abs": "C:/x/p"}})
    monkeypatch.setattr(servidor_mcp, "exigir_para_cliente", lambda p: None)
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)   # en un worktree de Neutron el MCP se niega
    llamados.recientes(1)   # la base ya creada: dos hilos pasándola a WAL a la vez chocaban («database is locked»)
    inicio = time.monotonic()
    r = anyio.run(lambda: servidor_mcp.guia_armar("p"))
    assert "segundo plano" in r and time.monotonic() - inicio < 2
    assert "ya se está armando" in anyio.run(lambda: servidor_mcp.guia_armar("p"))
    abiertos = []
    for _ in range(60):   # el hilo anota su llamado al arrancar: puede tardar unos milisegundos
        abiertos = [x for x in llamados.recientes(5) if x["a_quien"] == "Guía de teléfono"]
        if abiertos:
            break
        time.sleep(0.05)
    [l] = abiertos
    assert l["estado"] == "en_curso"
    soltar.set()
    assert termino.wait(5)
    for _ in range(50):
        if "C:/x/p" not in servidor_mcp._GUIAS_EN_CURSO:
            break
        time.sleep(0.05)
    [l] = [x for x in llamados.recientes(5) if x["a_quien"] == "Guía de teléfono"]
    assert l["estado"] == "ok" and "guía lista" in (l["resultado"] or "")
