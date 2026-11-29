"""Presupuesto de tokens, turnos y archivos por tarea (2026-10-28)."""

import shutil
from pathlib import Path

import pytest

from puente import estudio, opencode, registro
from puente.config import CONFIG


def _msg_v1(input_t=10, output_t=5, cache_read=2, ruta="/a/x.py"):
    return {"info": {"role": "assistant", "tokens": {"input": input_t, "output": output_t,
                                                     "cache": {"read": cache_read}}},
            "parts": [{"type": "tool", "tool": "edit", "state": {"input": {"filePath": ruta}}},
                      {"type": "text", "text": "hola"}]}


def _msg_v2(input_t=20, output_t=8, cache_read=3, ruta="/a/y.py"):
    return {"type": "assistant", "tokens": {"input": input_t, "output": output_t,
                                            "cache": {"read": cache_read}},
            "content": [{"type": "tool", "name": "write", "state": {"input": {"path": ruta}}}]}


def test_contar_suma_un_mensaje_v1_y_uno_v2():
    assert opencode.contar([_msg_v1()], False) == {
        "tokens_entrada": 12, "tokens_cache": 2, "tokens_salida": 5, "turnos": 1, "turnos_sin_editar": 0,
        "racha_sin_editar": 0, "archivos": ["/a/x.py"], "editados": ["/a/x.py"]}
    assert opencode.contar([_msg_v2()], True) == {
        "tokens_entrada": 23, "tokens_cache": 3, "tokens_salida": 8, "turnos": 1, "turnos_sin_editar": 0,
        "racha_sin_editar": 0, "archivos": ["/a/y.py"], "editados": ["/a/y.py"]}


def test_contar_ignora_no_asistentes_y_no_repite_archivos():
    # Un mensaje del usuario no cuenta turnos ni tokens; la misma ruta dos veces cuenta una.
    usuario = {"info": {"role": "user", "tokens": {"input": 999}}, "parts": []}
    repetido = {"info": {"role": "assistant", "tokens": {"input": 5, "output": 1}},
                "parts": [{"type": "tool", "tool": "read", "state": {"input": {"filePath": "/a/x.py"}}},
                          {"type": "tool", "tool": "read", "state": {"input": {"filePath": "/a/x.py"}}}]}
    assert opencode.contar([usuario, repetido], False) == {
        "tokens_entrada": 5, "tokens_cache": 0, "tokens_salida": 1, "turnos": 1, "turnos_sin_editar": 1,
        "racha_sin_editar": 1, "archivos": ["/a/x.py"], "editados": []}


def test_contar_sin_tokens_no_rompe():
    assert opencode.contar([{"info": {"role": "assistant"}, "parts": [{"type": "text", "text": "sin contadores"}]}],
                           False) == {"tokens_entrada": 0, "tokens_cache": 0, "tokens_salida": 0, "turnos": 1,
                                       "turnos_sin_editar": 1, "racha_sin_editar": 1, "archivos": [], "editados": []}
    assert opencode.contar([{"type": "assistant", "content": []}], True) == {
        "tokens_entrada": 0, "tokens_cache": 0, "tokens_salida": 0, "turnos": 1, "turnos_sin_editar": 1,
        "racha_sin_editar": 1, "archivos": [], "editados": []}


def test_motivo_exceso_avisa_en_espanol():
    c = {"tokens_entrada": 260_000, "turnos": 3, "archivos": ["a.py", "b.py"]}
    assert "250,000 tokens" in opencode._motivo_exceso(c, 250_000, 12, 10)
    c = {"tokens_entrada": 1, "turnos": 13, "archivos": ["a.py"]}
    assert "12 turnos" in opencode._motivo_exceso(c, 250_000, 12, 10)
    c = {"tokens_entrada": 1, "turnos": 1, "archivos": ["a.py"] * 11}
    assert "10 archivos" in opencode._motivo_exceso(c, 250_000, 12, 10)
    # Con los tres límites en 0 no hay motivo: el comportamiento es el de siempre.
    assert opencode._motivo_exceso({"tokens_entrada": 10**9, "turnos": 10**6, "archivos": ["x"] * 99},
                                   0, 0, 0) is None


def test_leer_muchos_archivos_no_gasta_el_tope_de_editados():
    # #45: la 206 y la 207 se abortaron por leer; ahora solo cuentan los archivos que cambia.
    leidos = [{"type": "tool", "tool": "read", "state": {"input": {"filePath": f"/a/{i}.py"}}} for i in range(30)]
    editado = {"type": "tool", "tool": "edit", "state": {"input": {"filePath": "/a/0.py"}}}
    c = opencode.contar([{"info": {"role": "assistant"}, "parts": leidos + [editado]}], False)
    assert len(c["archivos"]) == 30 and c["editados"] == ["/a/0.py"]
    assert opencode._motivo_exceso(c, 0, 0, 10) is None
    c["editados"] = [f"/a/{i}.py" for i in range(11)]
    assert "10 archivos editados" in opencode._motivo_exceso(c, 0, 0, 10)


def test_lectura_a_demanda_la_cache_cuenta_a_su_precio_y_editar_no_gasta_turnos(monkeypatch):
    monkeypatch.setitem(CONFIG["opencode"], "peso_cache", 0.1)
    # 214: leyó un archivo grande y lo reenvió por caché en cada turno: 511 k «leídos», casi todo caché.
    c = {"tokens_entrada": 511_000, "tokens_cache": 480_000, "turnos": 12, "turnos_sin_editar": 4, "archivos": []}
    assert opencode.tokens_que_cuentan(c) == 31_000 + 48_000
    assert opencode._motivo_exceso(c, 500_000, 15, 10) is None
    # 213: 16 turnos, casi todos editando: ya no se corta.
    c = {"tokens_entrada": 1, "turnos": 16, "turnos_sin_editar": 3, "archivos": []}
    assert opencode._motivo_exceso(c, 500_000, 15, 10) is None
    # Explorar sin cambiar nada sí se corta, pero solo si son turnos SEGUIDOS (221 y 223: 16 en total, leyendo
    # entre ediciones, no es dar vueltas).
    c["turnos_sin_editar"] = 16
    c["racha_sin_editar"] = 4
    assert opencode._motivo_exceso(c, 500_000, 15, 10) is None
    c["racha_sin_editar"] = 16
    assert "15 turnos seguidos sin cambiar nada" in opencode._motivo_exceso(c, 500_000, 15, 10)


def test_la_racha_vuelve_a_cero_al_editar():
    leer = {"type": "tool", "tool": "read", "state": {"input": {"filePath": "/a/x.py"}}}
    editar = {"type": "tool", "tool": "edit", "state": {"input": {"filePath": "/a/doc.md"}}}
    turno = lambda *partes: {"info": {"role": "assistant"}, "parts": list(partes)}
    c = opencode.contar([turno(leer)] * 10 + [turno(editar)] + [turno(leer)] * 3, False)
    assert c["turnos_sin_editar"] == 13 and c["racha_sin_editar"] == 3
    # Lo que no viene de caché cuenta entero.
    c = {"tokens_entrada": 600_000, "tokens_cache": 0, "turnos": 1, "archivos": []}
    assert "500,000 tokens" in opencode._motivo_exceso(c, 500_000, 15, 10)


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    raiz = tmp_path / "raiz"
    datos = raiz / "datos"
    raiz.mkdir()
    datos.mkdir()
    shutil.copytree(Path(__file__).resolve().parent.parent / "plantillas", raiz / "plantillas")

    monkeypatch.setattr(estudio, "RAIZ", raiz)
    monkeypatch.setattr(estudio, "DATOS", datos)
    monkeypatch.setattr(registro, "DATOS", datos)
    monkeypatch.setattr(estudio.catalogo, "agregar", lambda *a, **k: {})
    return raiz, datos


def _plan_ok(_idea, _carpeta):
    return {
        "ok": True,
        "plan": {"objetivo": "Mejorar el proyecto",
                 "pasos": [{"id": 1, "objetivo": "Ajustar lógica", "archivos": ["juego.js"],
                            "criterios": ["Las pruebas pasan"], "comprobacion": "python -m pytest -q"}]},
        "errores": [],
    }


def test_construir_pasa_el_modelo_de_config(entorno, monkeypatch):
    estudio.crear("juego-web", "Naves")
    monkeypatch.setattr(estudio.planificador, "planificar", _plan_ok)
    p = estudio.planificar("naves", "Quiero sumar asteroides y puntos")

    captura = {}

    def delegar_captura(carpeta, _especificacion, titulo, modelo="", **kw):
        captura["modelo"] = modelo
        con = registro.conectar()
        tid = registro.nueva_tarea(con, proyecto=Path(carpeta).name, tipo="codigo", titulo=titulo,
                                   ejecutor="x", directorio=str(carpeta))
        registro.actualizar_tarea(con, tid, repo=str(carpeta), rama="rama-simple", base="HEAD")
        return tid

    monkeypatch.setattr(estudio.laboratorio, "delegar_inicio", delegar_captura)
    c = estudio.construir(p["plan_id"])
    assert c["tarea_id"] > 0
    assert captura["modelo"] == CONFIG["v2"]["modelo_construir"]


def test_config_con_presupuesto_y_modelos_v2():
    oc = CONFIG["opencode"]
    for clave in ("presupuesto_tokens", "max_turnos", "max_archivos"):
        assert isinstance(oc[clave], int) and oc[clave] > 0, clave
    v2 = CONFIG["v2"]
    assert v2["modelo_plan"].startswith("deepseek/")
    assert v2["modelo_construir"].startswith("deepseek/")
