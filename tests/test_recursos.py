"""«Tu equipo»: lo que consume Neutron y el equipo, el gasto y las cuotas, con semáforo."""

import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from puente import panel, recursos

MB = 2**20
OLLAMA_REAL = recursos._ollama  # el fixture lo reemplaza; la prueba de Ollama apagado usa el de verdad


class _Proc:
    def __init__(self, pid, ppid, name, cmdline=(), mb=10):
        self.pid = pid
        self.info = {"pid": pid, "ppid": ppid, "name": name, "cmdline": list(cmdline)}
        self._mb = mb

    def memory_info(self):
        return SimpleNamespace(private=self._mb * MB, rss=self._mb * MB)


def _equipo():
    return [
        _Proc(10, 1, "cmd.exe", ["cmd", "/c", "Neutron-app.bat"], mb=5),
        _Proc(11, 10, "python.exe", [".venv\\Scripts\\python.exe", "-m", "puente.escritorio"], mb=6),
        _Proc(12, 11, "python.exe", ["python.exe", "-m", "puente.escritorio"], mb=130),
        _Proc(13, 12, "msedgewebview2.exe", ["msedgewebview2.exe", "--type=renderer"], mb=200),
        _Proc(14, 13, "msedgewebview2.exe", ["msedgewebview2.exe", "--type=gpu-process"], mb=80),
        _Proc(15, 12, "opencode-cli.exe", ["opencode-cli.exe", "serve"], mb=264),
        _Proc(16, 12, "python.exe", ["python.exe", "-m", "puente.broker"], mb=42),
        _Proc(20, 2, "python.exe", [".venv\\Scripts\\python.exe", "servidor_mcp.py"], mb=3),
        _Proc(21, 20, "python.exe", ["python.exe", "servidor_mcp.py"], mb=66),
        _Proc(22, 3, "python.exe", ["python.exe", "servidor_mcp.py"], mb=60),
        _Proc(30, 1, "ollama.exe", ["ollama.exe", "serve"], mb=70),
        _Proc(40, 1, "ms-teams.exe", mb=900),
        _Proc(41, 40, "msedgewebview2.exe", mb=500),
        _Proc(50, 1, "chrome.exe", mb=300),
        _Proc(51, 50, "chrome.exe", mb=300),
    ]


@pytest.fixture
def sin_mundo(monkeypatch):
    """Sin Ollama, gasto ni cuotas reales; RAM fija."""
    monkeypatch.setattr(recursos.psutil, "virtual_memory", lambda: SimpleNamespace(total=64_000 * MB, available=32_000 * MB))
    monkeypatch.setattr(recursos.gasto, "resumen", lambda: {"gastado": {"hoy": 0.1, "mes": 1.0},
                                                            "topes": {"diario_usd": 1.0, "mensual_usd": 10.0}})
    monkeypatch.setattr(recursos.laboratorio, "_mudos", lambda: {})
    monkeypatch.setattr(recursos, "_ollama", lambda: [])


def test_agrupa_los_procesos_de_neutron_y_el_top_por_nombre(sin_mundo):
    m = recursos.medir(_equipo())
    n = m["neutron"]
    assert n["app"] == 6 + 130 + 200 + 80  # la app con su WebView2 (lanzador incluido)
    assert n["opencode"] == 264 and n["broker"] == 42 and n["ollama"] == 70
    assert n["mcp"] == 3 + 66 + 60 and n["servidores_mcp"] == 2  # lanzador + Python = un servidor
    assert m["top"][0] == {"nombre": "ms-teams.exe", "mb": 900}
    assert {"nombre": "msedgewebview2.exe", "mb": 780} in m["top"]  # sumados por nombre
    assert {"nombre": "chrome.exe", "mb": 600} in m["top"] and len(m["top"]) == 5
    texto = recursos.texto(m)
    assert "Neutron usa" in texto and "MCP 129 MB (2 servidores)" in texto and "🟢 Memoria" in texto


@pytest.mark.parametrize("libre,esperado", [(5_000, "rojo"), (15_000, "amarillo"), (32_000, "verde")])
def test_semaforo_de_memoria(sin_mundo, monkeypatch, libre, esperado):
    monkeypatch.setattr(recursos.psutil, "virtual_memory", lambda: SimpleNamespace(total=64_000 * MB, available=libre * MB))
    assert recursos.medir([])["semaforo"]["ram"] == esperado


@pytest.mark.parametrize("hoy,mes,esperado", [(0.1, 1.0, "verde"), (0.85, 1.0, "amarillo"), (0.2, 10.0, "rojo")])
def test_semaforo_de_gasto(sin_mundo, monkeypatch, hoy, mes, esperado):
    monkeypatch.setattr(recursos.gasto, "resumen", lambda: {"gastado": {"hoy": hoy, "mes": mes},
                                                            "topes": {"diario_usd": 1.0, "mensual_usd": 10.0}})
    assert recursos.medir([])["semaforo"]["gasto"] == esperado


def test_los_modelos_en_pausa_se_agrupan_por_familia(sin_mundo, monkeypatch):
    hace = time.time() - 600
    monkeypatch.setattr(recursos.laboratorio, "_mudos", lambda: {"go/a": hace, "go/b": hace, "opencode/x": hace})
    m = recursos.medir([])
    assert m["semaforo"]["cuotas"] == "amarillo"
    texto = recursos.texto(m)
    assert "go/* (2 modelos" in texto and "opencode/* (1 modelo" in texto


def test_ollama_apagado_no_rompe(sin_mundo, monkeypatch):
    def caido(*a, **k):
        raise httpx.ConnectError("apagado")
    monkeypatch.setattr(recursos, "_ollama", OLLAMA_REAL)
    monkeypatch.setattr(recursos.local, "get", caido)
    m = recursos.medir([])
    assert m["ollama"] is None and "Ollama apagado" in recursos.texto(m)


def test_la_ruta_del_panel_responde_json(sin_mundo, monkeypatch):
    monkeypatch.setattr(recursos.psutil, "process_iter", lambda *a, **k: _equipo())
    r = TestClient(panel.app).get("/api/recursos", headers={"X-Orq": "1"})
    assert r.status_code == 200
    assert r.json()["neutron"]["opencode"] == 264 and "semaforo" in r.json()
