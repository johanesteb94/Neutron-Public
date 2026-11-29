"""Límites de los proveedores, con los mensajes REALES del otro equipo (obra del 2026-11-20, historial en OneDrive)."""

import time

from puente import cupos, laboratorio

GEMINI_429 = ('{"type": "provider.quota", "message": "Provider request failed with HTTP 429: [{\\n \\"error\\": '
              '{\\n \\"code\\": 429,\\n \\"message\\": \\"You exceeded your current quota\\", \\"status\\": '
              '\\"RESOURCE_EXHAUSTED\\"}}]"}')
DEEPSEEK_402 = '{"type": "provider.quota", "message": "Insufficient Balance (request_id: 67d3)", "status": 402}'
OPENCODE_GRATIS = ('{"type": "provider.free-limit", "message": "Free usage limit reached. Connect a provider or '
                   'subscribe to OpenCode Go to keep going"}')


def test_los_tres_avisos_reales_pausan_su_familia(tmp_path, monkeypatch):
    monkeypatch.setattr(cupos, "ARCHIVO", tmp_path / "cupos.json")
    assert "cupo gratis" in cupos.anotar_limite("gemini/gemini-3.5-flash", GEMINI_429)
    assert "no tiene saldo" in cupos.anotar_limite("deepseek/deepseek-v4-pro", DEEPSEEK_402)
    assert "cupo gratis de hoy" in cupos.anotar_limite("opencode/deepseek-v4.1-flash-free", OPENCODE_GRATIS)
    for modelo in ("gemini/gemini-3.5-flash", "deepseek/deepseek-v4-pro", "opencode/x-free"):
        assert cupos.disponible(modelo)[0] is False


def test_un_429_a_secas_solo_pide_esperar_un_rato(tmp_path, monkeypatch):
    monkeypatch.setattr(cupos, "ARCHIVO", tmp_path / "cupos.json")
    cupos.anotar_limite("gemini/x", "Provider request failed with HTTP 429: too many requests")
    hasta = cupos.pausas()["gemini"]["hasta"]
    assert 10 * 60 < hasta - time.time() <= 15 * 60


def _escalera(monkeypatch, pausados: set, mudos: set = frozenset()):
    e = ["opencode/x-free", "gemini/g", "go/kimi", "deepseek/deepseek-v4-pro"]
    monkeypatch.setattr(laboratorio, "escalera", lambda: e)
    monkeypatch.setattr(laboratorio, "_mudos", lambda: {m: 0 for m in mudos})
    monkeypatch.setattr(laboratorio.cupos, "disponible",
                        lambda m, ahora=None: (m.split("/")[0] not in pausados, "en pausa"))


def test_no_cae_en_el_ultimo_si_esta_sin_saldo(monkeypatch):
    """2026-11-20: con Gemini y Go en pausa, la obra cayó en la API de DeepSeek sin saldo (402)."""
    _escalera(monkeypatch, pausados={"gemini", "go", "deepseek"})
    assert laboratorio.siguiente("opencode/x-free") is None


def test_el_ultimo_si_entra_cuando_solo_estaba_mudo(monkeypatch):
    _escalera(monkeypatch, pausados={"gemini", "go"}, mudos={"deepseek/deepseek-v4-pro"})
    assert laboratorio.siguiente("opencode/x-free") == "deepseek/deepseek-v4-pro"


def test_salta_los_pausados_y_toma_el_primero_libre(monkeypatch):
    _escalera(monkeypatch, pausados={"gemini"})
    assert laboratorio.siguiente("opencode/x-free") == "go/kimi"


def test_no_enlaza_entre_discos_distintos(monkeypatch, tmp_path):
    """WinError 448: un junction de C: a E: no se puede recorrer (Redirection Guard de Windows 11)."""
    from puente import aislamiento
    llamadas = []
    monkeypatch.setattr(aislamiento.procesos, "correr", lambda *a, **k: llamadas.append(a))
    assert aislamiento._enlazar(__import__("pathlib").Path("E:/proyecto"), tmp_path, ("node_modules",)) == [] \
        or tmp_path.drive.upper() == "E:"
    assert not any("mklink" in str(a) for a in llamadas)
