"""C5: una IA atascada pregunta en vez de adivinar (puente/preguntas.py y su enrutamiento en laboratorio)."""

import json

import pytest

from puente import laboratorio, modelos, preguntas, registro


def test_regla_por_palabras():
    assert preguntas.por_palabras("¿Dónde se define el tope de archivos?") == "ubicar"
    assert preguntas.por_palabras("¿Prefieres que el botón sea verde o azul? Lo decide el dueño") == "decision"
    assert preguntas.por_palabras("¿Es mejor un hilo por tarea o un proceso?") == "criterio"


def _modelo_responde(monkeypatch, datos):
    monkeypatch.setattr(modelos, "ollama_chat", lambda *a, **k: json.dumps(datos, ensure_ascii=False))


def test_clasificar_acepta_al_modelo_solo_con_una_cita_que_existe(monkeypatch):
    pregunta = "No encuentro en qué archivo se arma el índice del panel. ¿Dónde está?"
    _modelo_responde(monkeypatch, {"tipo": "ubicar", "resumen": "dónde se arma el índice",
                                   "cita": "en qué archivo se arma el índice"})
    c = preguntas.clasificar(pregunta)
    assert c["tipo"] == "ubicar" and c["fuente"] == "modelo" and c["cita"]
    # Una cita inventada (no está en la pregunta) no se cree: decide la regla fija.
    _modelo_responde(monkeypatch, {"tipo": "decision", "resumen": "x", "cita": "el dueño quiere azul"})
    c = preguntas.clasificar(pregunta)
    assert c["fuente"] == "palabras" and c["tipo"] == "ubicar" and c["cita_rechazada"]


def test_clasificar_sin_modelo_usa_la_regla(monkeypatch):
    def falla(*a, **k):
        raise RuntimeError("Ollama apagado")
    monkeypatch.setattr(modelos, "ollama_chat", falla)
    assert preguntas.clasificar("¿Quieres que publique?") == {
        "tipo": "decision", "resumen": "¿Quieres que publique?", "cita": "", "fuente": "palabras"}


def test_leer_archiva_la_pregunta(tmp_path):
    assert preguntas.leer(tmp_path) == ""
    (tmp_path / ".neutron").mkdir()
    (tmp_path / ".neutron" / "pregunta.md").write_text("¿Dónde está X?", encoding="utf-8")
    assert preguntas.leer(tmp_path) == "¿Dónde está X?"
    assert not (tmp_path / ".neutron" / "pregunta.md").exists()
    assert len(list((tmp_path / ".neutron" / "preguntas").iterdir())) == 1


@pytest.fixture
def tarea(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="go/x",
                               directorio=str(tmp_path), especificacion="OBJETIVO: algo")
    registro.actualizar_tarea(con, tid, modelo="go/x", rama="neutron/tarea-1")
    return con, tid


def _r():
    return {"resumen_ejecutor": "me atasqué", "diff": "", "archivos": [], "tokens_entrada": 1, "tokens_salida": 1,
            "costo_usd": 0}


def test_decision_espera_al_dueño_y_sale_en_pendientes(tarea, monkeypatch):
    con, tid = tarea
    monkeypatch.setattr(preguntas, "clasificar", lambda p: {"tipo": "decision", "resumen": "verde o azul",
                                                            "cita": "", "fuente": "palabras"})
    r = laboratorio._atender_pregunta(con, tid, registro.tarea(con, tid), _r(), "¿Verde o azul?", 60)
    assert r["estado"] == "pregunta" and r["tipo_pregunta"] == "decision"
    t = registro.tarea(con, tid)
    assert t["estado"] == "pregunta" and "el dueño" in t["notas"]
    assert laboratorio.paquete(tid)["pregunta"].endswith("¿Verde o azul?")
    with pytest.raises(ValueError):
        laboratorio.preparar_respuesta(tid, "  ")


def test_ubicar_lo_responde_la_guia_y_la_tarea_sigue_sola(tarea, monkeypatch):
    con, tid = tarea
    monkeypatch.setattr(preguntas, "clasificar", lambda p: {"tipo": "ubicar", "resumen": "dónde está el tope",
                                                            "cita": "", "fuente": "palabras"})
    monkeypatch.setattr(preguntas, "responder_ubicar", lambda repo, p: "- _motivo_exceso — tope — puente/opencode.py:199")
    notas = []
    monkeypatch.setattr(laboratorio, "preparar_reintento", lambda t, modelo, nota: notas.append((modelo, nota)) or 99)
    monkeypatch.setattr(laboratorio, "delegar_correr", lambda nuevo, s=0: {"tarea_id": nuevo, "estado": "por_revisar"})
    r = laboratorio._atender_pregunta(con, tid, registro.tarea(con, tid), _r(), "¿Dónde está el tope?", 60)
    assert r == {"tarea_id": 99, "estado": "por_revisar"}
    modelo, nota = notas[0]
    assert modelo == "go/x" and "puente/opencode.py:199" in nota and preguntas.MARCA_AUTO in nota
    # Si el intento anterior ya tuvo respuesta automática, no se encadena otra: espera a Claude.
    t = registro.tarea(con, tid)
    t["especificacion"] += "\n" + nota
    r = laboratorio._atender_pregunta(con, tid, t, _r(), "¿Y ahora dónde?", 60)
    assert r["estado"] == "pregunta"


def test_una_decision_del_dueño_no_la_baja_el_modelo(monkeypatch):
    # Medido con bonsai-2:4b (2026-11-04): «¿Cuál prefiere el dueño?» salió como criterio.
    pregunta = "El contrato no dice si va a la izquierda o a la derecha. ¿Cuál prefiere el dueño?"
    _modelo_responde(monkeypatch, {"tipo": "criterio", "resumen": "izquierda o derecha",
                                   "cita": "El contrato no dice si va a la izquierda o a la derecha."})
    c = preguntas.clasificar(pregunta)
    assert c["tipo"] == "decision" and c["tipo_del_modelo"] == "criterio"
