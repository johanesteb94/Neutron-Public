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


def test_los_motivos_que_se_escondian_en_otro():
    """2026-12-04: con los datos reales, el 65 % de los fallos del mes salía «otro». Textos copiados del registro."""
    from puente.salud import _motivo
    casos = {
        "el mensaje no se envió": ["↪ paso automático a go/x: ChatGPT: el mensaje quedó escrito sin enviar (pulsé «Enviar» 3 veces)."],
        "la IA web no terminó a tiempo": ["↪ paso automático a deepseek/deepseek-v4-pro · de pago: el modelo gratis falló: ChatGPT no terminó en 240 s (¿cambió la página o se quedó pensando?)"],
        "la IA web no devolvió archivos": ['↪ paso automático a deepseek/deepseek-v4-pro · de pago: no terminó: "la IA web no devolvió ningún archivo en e'],
        "error de Windows con rutas": ["↪ paso automático a web/chatgpt: el modelo gratis falló: [WinError 448] La ruta no se puede recorrer"],
        "se detuvo en segundos sin cambiar nada": ["paquete de contexto: 139 caracteres", "terminó en 4 s · 0 archivo(s) cambiado(s)",
                                                   "🗑 descartada: se borraron su worktree y su rama; el proyecto no cambió"],
        "otro": ["terminó en 85 s · 0 archivo(s) cambiado(s)"],
    }
    for esperado, eventos in casos.items():
        assert _motivo(eventos) == esperado, eventos


def test_motivos_nuevos_que_salian_otro():
    """2026-12-30: con los datos reales, el 46 % de los fallos del mes salía «otro». Textos copiados del registro."""
    from puente.salud import _motivo
    casos = {
        "cupo agotado": ["paquete de contexto: 1738 caracteres", "⏳ deepseek: no tiene saldo; no se vuelve a intentar hasta 02/12"],
        "no pasó las pruebas": ["✗ falló en 5.0 s: .venv\\Scripts\\python.exe -m pytest -q tests/test_lat"],
        "la rechazó el dueño": ["✓ pasó en 4.7 s: pytest", "El dueño la marcó fallida desde el panel"],
        "el encargo no cabe en la IA web": ["↪ paso automático a go/x: el modelo gratis falló: el encargo con sus archivos ocupa 31.204 caracteres"],
        "se descartó a mano": ["pedido a chatgpt (web): 22.613 caracteres", "🗑 descartada: se borraron su worktree y su rama"],
    }
    for esperado, eventos in casos.items():
        assert _motivo(eventos) == esperado, eventos
