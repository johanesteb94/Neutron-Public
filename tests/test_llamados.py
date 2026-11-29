"""Tablero #113: la bitácora de llamados (quién convocó a qué IA, para qué, cuánto tardó y cómo terminó)."""

import threading
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from puente import investigar, laboratorio, lecciones, llamados, registro, terminado, vigilantes
from puente.config import CONFIG


def test_un_llamado_se_abre_y_se_cierra_con_su_resultado():
    with llamados.llamado("Revisor de criterios", "tarea 7: criterios", "gemma4:e4b", 7, "neutron-dev",
                          quien="neutron") as nota:
        abierto = llamados.recientes()[0]
        nota["resultado"] = "3 de 4 criterios con evidencia"
    assert abierto["estado"] == "en_curso" and abierto["segundos"] is not None
    d = llamados.recientes()[0]
    assert (d["quien"], d["a_quien"], d["modelo"], d["tarea_id"], d["proyecto"]) == \
        ("neutron", "Revisor de criterios", "gemma4:e4b", 7, "neutron-dev")
    assert d["estado"] == "ok" and d["resultado"] == "3 de 4 criterios con evidencia" and d["fin"]


def test_un_error_queda_como_fallo_y_sigue_su_camino():
    with pytest.raises(RuntimeError):
        with llamados.llamado("Ollama", "ollama_resumir"):
            raise RuntimeError("sin conexión")
    d = llamados.recientes()[0]
    assert d["estado"] == "fallo" and "RuntimeError: sin conexión" in d["resultado"]


def test_quien_llama_explicito_contexto_y_proceso():
    llamados.fijar_origen("claude")
    assert llamados.quien_llama() == "claude"
    with llamados.como("neutron"):
        assert llamados.quien_llama() == "neutron"
        # Un hilo no hereda el contexto: con_quien lo pasa.
        visto = []
        h = threading.Thread(target=llamados.con_quien, args=("opencode", lambda: visto.append(llamados.quien_llama())))
        h.start(); h.join()
        assert visto == ["opencode"]
    assert llamados.quien_llama() == "claude"
    llamados.fijar_origen("cualquier-cosa")       # lo desconocido no se cuela: cuenta como neutron
    assert llamados.quien_llama() == "neutron"
    assert llamados.quien_de_tarea({"origen": "dueno"}) == "panel"
    assert llamados.quien_de_tarea({"origen": "claude"}) == "claude"


def test_el_mismo_agente_por_dentro_no_se_anota_dos_veces():
    with llamados.llamado("Asesores web", "tarea 3: x", "web/chatgpt", 3):
        with llamados.llamado("Asesores web", "pregunta: x", "ChatGPT"):
            pass
        with llamados.llamado("Ollama", "otra cosa"):
            pass
    assert [d["a_quien"] for d in llamados.recientes()] == ["Ollama", "Asesores web"]


def test_uno_abierto_hace_horas_sale_sin_cierre():
    nid = llamados.abrir("OpenCode", "tarea 1: x")
    viejo = (datetime.now() - timedelta(hours=llamados.SIN_CIERRE_H + 1)).isoformat(timespec="seconds")
    con = registro.conectar(llamados.RUTA)
    con.execute("UPDATE llamados SET inicio = ? WHERE id = ?", (viejo, nid))
    con.commit()
    assert llamados.recientes()[0]["estado"] == "sin_cierre"


def test_si_la_base_falla_el_trabajo_sigue(monkeypatch):
    def rota(*a, **k):
        raise OSError("disco lleno")
    monkeypatch.setattr(llamados, "_conectar", rota)
    with llamados.llamado("Ollama", "x") as nota:
        nota["resultado"] = "bien"
    assert llamados.abrir("Ollama", "x") == 0


def test_desde_trae_solo_los_nuevos_y_texto_los_lista():
    a = llamados.abrir("Ollama", "uno")
    llamados.cerrar(a, "ok", "listo")
    llamados.abrir("NVIDIA", "dos")
    nuevos = llamados.recientes(desde_id=a)
    assert [d["para"] for d in nuevos] == ["dos"]
    t = llamados.texto()
    assert "→ NVIDIA" in t and "⏳" in t and "✓" in t


def test_criterios_en_fondo_anota_su_llamado(tmp_path, monkeypatch):
    monkeypatch.setitem(CONFIG["terminado"], "activo", True)
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="hacer x", ejecutor="x", modelo="x/y",
                               directorio=str(tmp_path))
    monkeypatch.setattr(terminado, "evaluar", lambda *a: {"criterios": [], "cumplidos": 1, "total": 1,
                                                         "resumen": "1 de 1 criterios con evidencia"})
    laboratorio._criterios_en_fondo(tid, {"especificacion": "CRITERIOS\na\n", "titulo": "hacer x", "proyecto": "p"},
                                    "+x", "ok").join(5)
    d = llamados.recientes()[0]
    assert (d["quien"], d["a_quien"], d["tarea_id"], d["estado"]) == ("neutron", "Revisor de criterios", tid, "ok")
    assert d["para"] == f"tarea {tid}: criterios de «hacer x»" and d["resultado"] == "1 de 1 criterios con evidencia"


def test_la_tarea_anota_el_llamado_a_opencode_con_quien_la_pidio(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="arreglar y", ejecutor="opencode",
                               modelo="go/deepseek-v4-pro", directorio=str(tmp_path))
    registro.actualizar_tarea(con, tid, origen="dueno", modo="informacion")
    visto = {}

    def ejecutor(con_, tid_, t, info, aprendido, tiempo):
        visto["abierto"] = llamados.recientes()[0]
        return {"archivos": ["a.py", "b.py"], "diff": "", "abortada": False, "error": None}

    monkeypatch.setattr(laboratorio, "_ejecutor", ejecutor)
    monkeypatch.setattr(laboratorio, "_tras_ejecutor", lambda *a: {"tarea_id": tid})
    laboratorio._delegar_correr(tid)
    assert visto["abierto"]["estado"] == "en_curso"
    d = llamados.recientes()[0]
    assert (d["quien"], d["a_quien"], d["modelo"], d["tarea_id"]) == ("panel", "OpenCode", "go/deepseek-v4-pro", tid)
    assert d["para"] == f"tarea {tid}: arreglar y" and d["resultado"] == "entregó 2 archivo(s) cambiado(s)"


def test_resultado_del_ejecutor_en_una_linea():
    r = laboratorio._resultado_llamado
    assert r({"presupuesto_agotado": True, "motivo_aborto": "10 archivos"})["resultado"] == "cortado: 10 archivos"
    assert r({"error": {"name": "429"}})["estado"] == "fallo"
    assert r({"abortada": True, "archivos": []})["estado"] == "fallo"
    assert r({"archivos": []}) == {"estado": "ok", "resultado": "respondió"}


def test_lecciones_e_investigador_anotan_su_llamado(monkeypatch):
    monkeypatch.setattr(lecciones, "_de_fallo", lambda *a: {"guardada": False, "motivo": "el fallo no enseña nada general"})
    lecciones.de_fallo("p", 9, "pedido", "pytest", "FAILED x")
    d = llamados.recientes()[0]
    assert (d["a_quien"], d["quien"], d["tarea_id"], d["resultado"]) == \
        ("Cuaderno de lecciones", "neutron", 9, "el fallo no enseña nada general")

    monkeypatch.setattr(investigar, "_investigar", lambda *a: {"fuentes": [{"responde": True}, {"responde": False}]})
    llamados.fijar_origen("claude")
    investigar.investigar("¿qué es X?")
    d = llamados.recientes()[0]
    assert (d["a_quien"], d["quien"], d["para"], d["resultado"]) == \
        ("Investigador", "claude", "investigar: ¿qué es X?", "1 de 2 fuentes con cita")


def test_un_vigilante_anota_su_llamado(monkeypatch, tmp_path):
    v = {"nombre": "Pruebas de algo", "tipo": "pruebas", "proyecto": "p", "rol": "", "cada_min": 0, "activo": True}
    monkeypatch.setattr(vigilantes, "_buscar", lambda n: v)
    monkeypatch.setattr(vigilantes, "ARCHIVO", tmp_path / "vigilantes.json")
    monkeypatch.setattr(vigilantes, "_pruebas", lambda v: {"hay_algo": False, "resumen": "todo pasa", "para": "nadie"})
    monkeypatch.setattr(vigilantes, "_reportar", lambda *a: "")
    monkeypatch.setattr(vigilantes, "_modelo_local", lambda v: "bonsai-2:4b")
    llamados.con_quien("neutron", vigilantes.correr, "Pruebas de algo")
    d = llamados.recientes()[0]
    assert (d["a_quien"], d["quien"], d["estado"], d["resultado"]) == ("Pruebas de algo", "neutron", "ok", "todo pasa")


def test_la_ruta_exige_el_panel_local_y_devuelve_los_llamados():
    from puente import panel
    cliente = TestClient(panel.app)
    assert cliente.get("/api/llamados").status_code == 403
    assert cliente.get("/api/llamados", headers={"X-Orq": "1", "Origin": "https://ejemplo.com"}).status_code == 403
    nid = llamados.abrir("OpenCode", "tarea 5: algo", quien="claude")
    r = cliente.get("/api/llamados?limite=5", headers={"X-Orq": "1"})
    assert r.status_code == 200
    datos = r.json()
    assert datos["ultimo"] == nid and datos["llamados"][0]["a_quien"] == "OpenCode"
    assert cliente.get(f"/api/llamados?desde={nid}", headers={"X-Orq": "1"}).json()["llamados"] == []


def test_el_mcp_anota_las_herramientas_que_llaman_a_una_ia():
    import servidor_mcp
    assert servidor_mcp.LLAMAN_A["ollama_resumir"] == "Ollama"
    assert servidor_mcp._para("nvidia_resumir", {"objetivo": "errores", "ruta": "x.log"}) == "nvidia_resumir: errores"
    assert servidor_mcp._para("guia_armar", {"proyecto": "p"}) == "guia_armar"


def test_pausada_al_arrancar_no_baja_de_peldano(tmp_path, monkeypatch):
    """2026-11-17: pausada a los 4 s, OpenCode terminó con el error «interrupted» (no «abortada»); el motor la tomó
    por un fallo del gratis, borró la pausa y la pasó a Gemini (tarea 253 → 254). Pausada es pausada."""
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="x", ejecutor="opencode",
                               modelo="opencode/gratis-free", directorio=str(tmp_path))

    def ejecutor(con_, tid_, t, info, aprendido, tiempo):
        registro.actualizar_tarea(con_, tid_, estado="pausada")      # la pausan mientras arranca
        return {"archivos": [], "diff": "", "abortada": False, "error": {"name": "interrupted"},
                "resumen_ejecutor": "", "segundos": 4, "costo_usd": 0}

    monkeypatch.setattr(laboratorio, "_ejecutor", ejecutor)
    monkeypatch.setattr(laboratorio, "_con_respaldo", lambda t: True)
    monkeypatch.setattr(laboratorio, "_pasar_a_respaldo", lambda *a: pytest.fail("no debía bajar de peldaño"))
    monkeypatch.setattr(laboratorio, "verificacion_segmento", lambda t: None)
    r = laboratorio._delegar_correr(tid)
    assert r["estado"] == "pausada" and registro.tarea(con, tid)["estado"] == "pausada"


def test_un_llamado_de_un_proceso_que_ya_murio_no_sigue_en_curso(monkeypatch):
    """2026-11-19: el hilo de la guía murió con la sesión de Claude y el panel la mostró «en curso» 56 min."""
    lid = llamados.abrir("Guía de teléfono", "guia_armar: p")
    [l] = [x for x in llamados.recientes(5) if x["id"] == lid]
    assert l["estado"] == "en_curso" and l["pid"]
    monkeypatch.setattr(llamados, "_vivo", lambda pid: False)
    [l] = [x for x in llamados.recientes(5) if x["id"] == lid]
    assert l["estado"] == "sin_cierre"
