"""Ración de los planes con cupo (2026-11-10): que el mes alcance y no insistir donde el proveedor ya cortó.

El 2026-11-06 un día de ~20 tareas agotó la semana del plan Go y dejó el mes en 59 %: Neutron solo tenía tope
para las APIs de pago."""

import sqlite3
import time
from datetime import datetime

import pytest

from puente import cupos, registro

AHORA = datetime(2026, 11, 12, 15, 0)   # jueves


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(cupos, "ARCHIVO", tmp_path / "cupos.json")
    monkeypatch.setattr(cupos, "_otras_bases", lambda: [])
    monkeypatch.setitem(cupos.CONFIG, "cupos", {"go": {"diario_tokens": 1000, "semanal_tokens": 3000,
                                                      "mensual_tokens": 10000}})
    cupos._cache.clear()
    return registro.conectar()


def _tarea(con, creada, modelo, tokens, titulo="t"):
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo=titulo, ejecutor="x", modelo=modelo)
    con.execute("UPDATE tareas SET creada = ?, tokens_entrada = ?, tokens_salida = 0 WHERE id = ?", (creada, tokens, tid))
    con.commit()
    cupos._cache.clear()
    return tid


def test_cuenta_por_dia_semana_de_lunes_a_domingo_y_30_dias(base):
    _tarea(base, "2026-11-12T09:00:00", "go/kimi", 400)           # hoy
    _tarea(base, "2026-11-10T09:00:00", "go/deepseek", 500)       # lunes de esta semana
    _tarea(base, "2026-11-08T09:00:00", "go/kimi", 700)           # semana pasada, dentro de 30 días
    _tarea(base, "2026-10-01T09:00:00", "go/kimi", 9000)          # hace más de 30 días
    _tarea(base, "2026-11-12T10:00:00", "opencode/flash-free", 5000)
    u = cupos.uso(AHORA)
    assert u["go"] == {"diario": 400, "semanal": 900, "mensual": 1600, "tareas_hoy": 1}
    assert u["opencode"]["diario"] == 5000


def test_sin_racion_todo_esta_disponible_y_con_racion_se_respeta_cada_ventana(base):
    assert cupos.disponible("opencode/flash-free", AHORA) == (True, "")
    assert cupos.disponible("go/kimi", AHORA) == (True, "")
    _tarea(base, "2026-11-12T09:00:00", "go/kimi", 1000)
    libre, motivo = cupos.disponible("go/deepseek", AHORA)   # la ración es del plan, no del modelo
    assert not libre and "de hoy" in motivo and "go" in motivo
    # Mañana vuelve, salvo que la semana ya esté gastada.
    assert cupos.disponible("go/kimi", datetime(2026, 11, 13, 9, 0))[0]
    _tarea(base, "2026-11-11T09:00:00", "go/kimi", 2500)
    libre, motivo = cupos.disponible("go/kimi", datetime(2026, 11, 13, 9, 0))
    assert not libre and "de esta semana" in motivo


def test_el_aviso_del_proveedor_pausa_la_familia_y_aprende_cuanto_daba(base):
    _tarea(base, datetime.now().isoformat(timespec="seconds"), "go/kimi", 800)
    frase = cupos.anotar_limite("go/deepseek-v4-pro", 'no terminó: {"type": "provider.go-limit", "message": '
                                '"OpenCode Go weekly usage limit reached."}')
    assert "cupo de la semana" in frase and "go" in frase
    libre, motivo = cupos.disponible("go/kimi")
    assert not libre and "semana" in motivo
    assert cupos._leer()["visto"]["go"]["semanal"]["tokens"] == 800   # lo que de verdad dio el plan esa semana
    assert cupos.disponible("opencode/flash-free")[0]                # otra familia sigue
    # 12 horas después se vuelve a probar.
    assert "go" not in cupos.pausas(time.time() + 13 * 3600)


@pytest.mark.parametrize("motivo,palabra", [
    ("OpenCode Go 5 hour usage limit reached", "5 horas"),
    ("Free usage limit reached. Connect a provider", "gratis"),
    ("Insufficient Balance (request_id: 1)", "saldo"),
])
def test_cada_aviso_dice_que_paso(base, motivo, palabra):
    assert palabra in cupos.anotar_limite("deepseek/deepseek-v4-pro", motivo)
    assert not cupos.disponible("deepseek/otro")[0]


def test_un_fallo_que_no_es_de_cupo_no_pausa_nada(base):
    assert cupos.anotar_limite("go/kimi", "la verificación terminó «fallo»") == ""
    assert cupos.disponible("go/kimi", AHORA)[0] and not cupos.ARCHIVO.exists()


def test_suma_lo_de_los_otros_equipos_sin_repetir(base, tmp_path, monkeypatch):
    """El plan es de la cuenta: lo que gastó el portátil cuenta aquí (su instantánea en OneDrive)."""
    _tarea(base, "2026-11-12T09:00:00", "go/kimi", 300, titulo="aquí")
    otra = tmp_path / "tareas-PORTATIL.db"
    con = sqlite3.connect(otra)
    con.execute("CREATE TABLE tareas (creada TEXT, modelo TEXT, titulo TEXT, tokens_entrada INT, tokens_salida INT)")
    con.executemany("INSERT INTO tareas VALUES (?,?,?,?,?)", [
        ("2026-11-12T11:00:00", "go/kimi", "allá", 500, 50),
        ("2026-11-12T09:00:00", "go/kimi", "aquí", 300, 0)])   # la misma tarea, restaurada del otro equipo
    con.commit()
    con.close()
    monkeypatch.setattr(cupos, "_otras_bases", lambda: [otra])
    cupos._cache.clear()
    assert cupos.uso(AHORA)["go"]["diario"] == 850


def test_el_estado_para_el_panel(base):
    _tarea(base, "2026-11-12T09:00:00", "go/kimi", 500)
    [go] = cupos.estado(AHORA)
    assert go["familia"] == "go" and go["disponible"] and go["tareas_hoy"] == 1
    assert go["ventanas"]["diario"] == {"usado": 500, "racion": 1000, "pct": 50}
    assert "go: hoy 50 %" in cupos.texto([go])
