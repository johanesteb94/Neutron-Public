"""Tablero de salud (2026-11-10): cómo le va a Neutron, con su propio registro."""

import pytest
from fastapi.testclient import TestClient

from puente import panel, registro, salud


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    return registro.conectar()


def _tarea(con, modelo, estado, eventos=(), tokens=1000):
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="x", modelo=modelo)
    registro.actualizar_tarea(con, tid, estado=estado, tokens_entrada=tokens)
    for e in eventos:
        registro.evento(con, tid, e)
    return tid


def test_mide_aciertos_tiempos_y_por_que_falla(base):
    _tarea(base, "go/kimi", "correcta", ["terminó en 300 s · 2 archivo(s) cambiado(s)", "✓ pasó en 600.0 s: pytest"])
    _tarea(base, "go/kimi", "fallida", ['↪ paso automático a x: no terminó: "OpenCode Go weekly usage limit reached"'])
    _tarea(base, "opencode/a-free", "abortada", ["⛔ presupuesto agotado: se pasó del máximo de 15 turnos seguidos sin cambiar nada"])
    _tarea(base, "opencode/a-free", "fallida", ["↪ paso automático a y: el modelo no dio ninguna señal en 60 s"])
    _tarea(base, "opencode/a-free", "descartada")   # descartada a mano: no cuenta
    _tarea(base, "opencode/a-free", "en_curso")
    m = salud.medir()
    assert (m["intentos"], m["sirvieron"], m["pct"]) == (4, 1, 25)
    kimi = next(x for x in m["modelos"] if x["modelo"] == "go/kimi")
    assert (kimi["intentos"], kimi["sirvieron"], kimi["pct"], kimi["minutos"]) == (2, 1, 50, 5.0)
    assert m["motivos"] == {"cupo agotado": 1, "cortada por leer sin avanzar": 1, "el modelo no respondió": 1}
    assert m["pruebas_min"] == 10.0
    assert "sirvieron 1 de 4" in salud.texto(m) and "go/kimi: 1 de 2" in salud.texto(m)


def test_los_consejos_salen_de_los_numeros(base):
    for _ in range(9):
        _tarea(base, "opencode/malo", "fallida", ["↪ paso automático a y: el modelo no dio ninguna señal en 60 s"])
    consejos = salud.consejos(salud.medir())
    assert any("opencode/malo acertó 0 de 9" in c for c in consejos)


def test_sin_tareas_lo_dice_y_la_ruta_responde(base):
    assert "Sin tareas de código" in salud.texto(salud.medir())
    r = TestClient(panel.app).get("/api/salud", headers={"X-Orq": "1"})
    assert r.status_code == 200 and r.json()["intentos"] == 0 and r.json()["consejos"] == []
