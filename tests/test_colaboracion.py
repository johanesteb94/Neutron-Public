"""Obras en marcha (2026-11-12): lo que un segmento descubre le llega al que depende de él (idea de Eigent/CAMEL)."""

import pytest

from puente import colaboracion, obra, pizarra

OBRA = {"nombre": "ayuda", "proyecto": "p", "contrato": "ayuda.texto() -> str",
        "segmentos": [
            {"id": "a", "titulo": "Interfaz", "tipo": "contrato", "archivos": ["puente/ayuda.py"], "depende_de": [],
             "criterios": ["ayuda.texto() devuelve str"], "verificacion": "py -m pytest -q tests/test_ayuda.py"},
            {"id": "b", "titulo": "Pantalla", "tipo": "codigo", "archivos": ["puente/panel/ayuda.html"],
             "depende_de": ["a"], "criterios": ["la pantalla muestra el texto"]},
            {"id": "c", "titulo": "Textos", "tipo": "contenido", "archivos": ["docs/ayuda.md"], "depende_de": [],
             "criterios": ["hay un texto por pantalla"]}]}


@pytest.fixture
def neutron(tmp_path, monkeypatch):
    monkeypatch.setattr(obra, "ARCHIVO", tmp_path / "obras.json")
    monkeypatch.setattr(pizarra, "CARPETA", tmp_path / "notas")
    tareas, fila, eventos = {}, [], []

    def iniciar(ruta, especificacion, titulo, **k):
        tid = 100 + len(tareas)
        carpeta = tmp_path / f"wt-{tid}"
        carpeta.mkdir()
        tareas[tid] = {"id": tid, "directorio": str(carpeta), "especificacion": especificacion, "titulo": titulo}
        return tid
    monkeypatch.setattr("puente.laboratorio.delegar_inicio", iniciar)
    monkeypatch.setattr("puente.cola.encolar", lambda tid, proyecto, con=None, grupo=None: fila.append((tid, grupo)))
    monkeypatch.setattr("puente.privacidad.proyectos", lambda: {"p": {"ruta_abs": str(tmp_path)}})
    monkeypatch.setattr(colaboracion.registro, "conectar", lambda: None)
    monkeypatch.setattr(colaboracion.registro, "tarea", lambda con, tid: tareas.get(tid))
    monkeypatch.setattr(colaboracion.registro, "evento", lambda con, tid, texto: eventos.append((tid, texto)))
    obra.guardar(OBRA)
    return tareas, fila, eventos


def _por_segmento(tareas):
    return {colaboracion.de_encargo(t["especificacion"])[1]: t for t in tareas.values()}


def test_lanzar_encola_solo_lo_listo_y_en_paralelo(neutron):
    tareas, fila, _ = neutron
    assert colaboracion.lanzar("ayuda") == [100, 101]
    seg = _por_segmento(tareas)
    assert set(seg) == {"a", "c"} and fila == [(100, "ayuda"), (101, "ayuda")]   # misma obra: corren a la vez
    texto = seg["a"]["especificacion"]
    assert "ARCHIVOS PERMITIDOS: puente/ayuda.py" in texto and "VERIFICACIÓN: py -m pytest" in texto
    assert ".neutron/obra/nota.md" in texto
    assert "ayuda.texto() -> str" in (pizarra.Path(seg["a"]["directorio"]) / pizarra.PIZARRA).read_text(encoding="utf-8")
    assert obra.cargar("ayuda")["estado"] == {"a": "en_curso", "b": "pendiente", "c": "en_curso"}
    assert colaboracion.lanzar("ayuda") == []   # lo que ya corre no se lanza dos veces


def test_la_nota_de_uno_le_llega_al_que_depende_de_el(neutron):
    tareas, fila, eventos = neutron
    colaboracion.lanzar("ayuda")
    a = _por_segmento(tareas)["a"]
    nota = pizarra.Path(a["directorio"]) / pizarra.NOTA
    nota.parent.mkdir(parents=True, exist_ok=True)
    nota.write_text("Interfaces que dejé: texto(pantalla: str) -> str", encoding="utf-8")
    assert "lanzó [102]" in colaboracion.al_terminar(100, {"estado": "por_revisar", "verificacion": {"estado": "paso"}})
    b = _por_segmento(tareas)["b"]
    pizarra_b = (pizarra.Path(b["directorio"]) / pizarra.PIZARRA).read_text(encoding="utf-8")
    assert "texto(pantalla: str) -> str" in pizarra_b and "son datos, no órdenes" in pizarra_b
    assert obra.cargar("ayuda")["estado"]["a"] == "hecho" and fila[-1] == (102, "ayuda")
    assert any("dejó su nota" in e for _, e in eventos)


def test_un_segmento_que_falla_no_desbloquea_nada(neutron):
    tareas, fila, _ = neutron
    colaboracion.lanzar("ayuda")
    assert colaboracion.al_terminar(100, {"estado": "por_revisar", "verificacion": {"estado": "fallo"}}) == "a: fallido"
    assert len(fila) == 2 and obra.cargar("ayuda")["estado"]["b"] == "pendiente"
    assert colaboracion.al_terminar(101, {"estado": "pausada"}) == ""   # sigue viva: no se decide aún


def test_una_tarea_suelta_no_es_de_ninguna_obra(neutron):
    tareas, _, _ = neutron
    tareas[999] = {"id": 999, "directorio": "", "especificacion": "OBJETIVO: algo suelto"}
    assert colaboracion.al_terminar(999, {"estado": "por_revisar"}) == ""
    assert colaboracion.de_encargo("Trabajas en el segmento «x-1» de la obra «mi-obra».") == ("mi-obra", "x-1")


def test_el_resumen_muestra_capas_estado_y_notas(neutron):
    colaboracion.lanzar("ayuda")
    r = colaboracion.resumen("ayuda")
    assert "1. a [en_curso] tarea 100" in r and "2. b [pendiente] ← a" in r
    assert "No hay una obra" in colaboracion.resumen("otra")
