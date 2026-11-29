"""Con qué modelo empieza un pedido del dueño (2026-10-28).

Un pedido de información arrancaba en el modelo gratis, se quedaba mudo y encadenaba
cuatro reintentos (tareas 100-103) sin responder nunca.
"""

from puente import laboratorio


def test_informacion_empieza_en_el_modelo_bueno(monkeypatch):
    monkeypatch.setitem(laboratorio.CONFIG, "v2", {"modelo_plan": "deepseek/deepseek-v4-pro"})
    assert laboratorio.modelo_de_pedido("informacion", "") == "deepseek/deepseek-v4-pro"


def test_desarrollo_sigue_empezando_en_el_primer_escalon():
    assert laboratorio.modelo_de_pedido("desarrollo", "") == laboratorio.primer_escalon()


def test_el_modelo_elegido_a_mano_manda(monkeypatch):
    monkeypatch.setitem(laboratorio.CONFIG, "v2", {"modelo_plan": "deepseek/deepseek-v4-pro"})
    assert laboratorio.modelo_de_pedido("informacion", "nvidia/x") == "nvidia/x"


def test_sin_v2_no_revienta(monkeypatch):
    monkeypatch.setitem(laboratorio.CONFIG, "v2", {})
    assert laboratorio.modelo_de_pedido("informacion", "") == laboratorio.primer_escalon()
