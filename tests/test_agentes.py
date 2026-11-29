"""Directorio de agentes (2026-11-11): quién es quién, con qué modelo, cuándo actúa y lo último que hizo."""

from datetime import datetime

from fastapi.testclient import TestClient

from puente import agentes, encargos, investigar, lecciones, panel, registro, vigilantes


def _aislar(monkeypatch, tmp_path):
    monkeypatch.setattr(lecciones, "ARCHIVO", tmp_path / "lecciones.json")
    monkeypatch.setattr(encargos, "ARCHIVO", tmp_path / "encargos.json")
    monkeypatch.setattr(agentes, "BANDEJA", tmp_path / "bandeja")
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(investigar, "CARPETA", tmp_path / "investigaciones")
    monkeypatch.setattr(agentes, "_instalados", lambda: None)
    monkeypatch.setattr(vigilantes, "estado", lambda: [
        {"nombre": "Versiones", "tipo": "web", "rol": "mirar las versiones nuevas.", "cada_min": 60, "toca_en_min": 5,
         "url": "https://x", "modelo": "bonsai-2:4b", "ultimo": {"cuando": "2026-11-11T10:20:00", "hay_algo": True,
                                                                  "resumen": "Salió la v2"}}])


def test_estan_todos_y_se_presentan(monkeypatch, tmp_path):
    _aislar(monkeypatch, tmp_path)
    lecciones.agregar("p", "Los .bat van con CRLF", "prueba", 3)
    d = {a["nombre"]: a for a in agentes.directorio()}
    assert {"Versiones", "Cuaderno de lecciones", "Preparador de encargos", "Asesores web", "Revisor de páginas",
            "Auditor de seguridad", "Guía de teléfono"} <= set(d)
    v = d["Versiones"]
    assert v["bio"].startswith("Soy un vigilante. Mi tarea: mirar las versiones nuevas.") and v["estado"] == "aviso"
    assert "cada 60 min" in v["cuando"] and "Salió la v2" in v["ultimo"]
    assert "Los .bat van con CRLF" in d["Cuaderno de lecciones"]["ultimo"] and "1 lección" in d["Cuaderno de lecciones"]["cifras"]
    assert "Versiones —" in agentes.texto()


def test_una_pieza_rota_no_tumba_el_directorio(monkeypatch, tmp_path):
    _aislar(monkeypatch, tmp_path)

    def roto():
        raise OSError("disco")
    monkeypatch.setattr(vigilantes, "estado", roto)
    d = agentes.directorio()
    assert any(a["estado"] == "error" and "disco" in a["bio"] for a in d)
    assert any(a["nombre"] == "Cuaderno de lecciones" for a in d)


def test_la_ruta_del_panel(monkeypatch, tmp_path):
    _aislar(monkeypatch, tmp_path)
    r = TestClient(panel.app).get("/api/agentes", headers={"X-Orq": "1"})
    assert r.status_code == 200 and r.json()[0]["nombre"] == "Versiones"


def test_se_ven_el_revisor_de_criterios_y_el_investigador_y_lo_que_falta(monkeypatch, tmp_path):
    """Ana (2026-11-14): «los modelos pequeños sigo sin verlos en Neutron cuando hacen algo»."""
    import json
    _aislar(monkeypatch, tmp_path)
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="x", modelo="x/y", directorio="d")
    registro.evento(con, tid, "📋 criterios: 4 de 4 criterios con evidencia\n✓ a — cita")
    (tmp_path / "investigaciones").mkdir()
    (tmp_path / "investigaciones" / "2026-11-14-x.json").write_text(json.dumps(
        {"pregunta": "¿sqlite locked?", "fuentes": [{"responde": True}, {"responde": False}]}), encoding="utf-8")
    monkeypatch.setattr(agentes, "_instalados", lambda: {"bonsai-2:4b", "gemma4:e4b"})
    d = {a["nombre"]: a for a in agentes.directorio()}
    assert f"(tarea {tid}): 4 de 4 criterios con evidencia" in d["Revisor de criterios"]["ultimo"]
    assert "«¿sqlite locked?» (1 de 2 fuentes con cita)" in d["Investigador"]["ultimo"]
    auditor = d["Auditor de seguridad"]
    assert auditor["estado"] == "aviso" and "falta qwen2.5-coder:7b" in auditor["cifras"]
    assert d["Investigador"]["estado"] == "ok"


def test_hace_min_lee_las_fechas_y_nunca_es_negativo():
    assert agentes._hace_min("2026-11-16T10:00:00", datetime(2026, 11, 16, 10, 25)) == 25
    for nada in (None, "", "no es fecha"):
        assert agentes._hace_min(nada, datetime(2026, 11, 16, 10, 25)) is None
    assert agentes._hace_min("2026-11-16T11:00:00", datetime(2026, 11, 16, 10, 25)) == 0


def test_solo_es_activo_quien_trabajo_hace_pocos_minutos():
    def a(hace):
        return agentes._agente("x", "·", "bio", "m", "este equipo", "a pedido", hace=hace)
    assert a(3)["hace_min"] == 3 and a(3)["activo"] is True
    assert a(agentes.ACTIVO_MIN)["activo"] is True
    assert a(30)["hace_min"] == 30 and a(30)["activo"] is False
    assert a(None)["hace_min"] is None and a(None)["activo"] is False


def test_el_directorio_dice_hace_cuanto_y_si_esta_trabajando_ahora(monkeypatch, tmp_path):
    _aislar(monkeypatch, tmp_path)
    d = {a["nombre"]: a for a in agentes.directorio()}
    v = d["Versiones"]
    assert isinstance(v["hace_min"], int) and v["hace_min"] > 0 and v["activo"] is False
    assert d["Guía de teléfono"]["hace_min"] is None and d["Guía de teléfono"]["activo"] is False


def test_el_revisor_de_criterios_recien_hecho_cuenta_como_activo(monkeypatch, tmp_path):
    _aislar(monkeypatch, tmp_path)
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="x", modelo="x/y", directorio="d")
    registro.evento(con, tid, "📋 criterios: 4 de 4 criterios con evidencia\n✓ a — cita")
    r = {a["nombre"]: a for a in agentes.directorio()}["Revisor de criterios"]
    assert r["hace_min"] is not None and 0 <= r["hace_min"] <= 2 and r["activo"] is True
