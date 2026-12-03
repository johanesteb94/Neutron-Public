"""Neutron en Codex (2026-12-01): quien prefiera Codex a Claude también lo usa. Solo se toca el bloque propio de
config.toml, el resto de la configuración queda igual, y Codex no ve nada solo_local (NEUTRON_CLIENTE=codex)."""

import tomllib

from puente import instalar

PREVIO = """model = "gpt-5"

[mcp_servers.otro]
command = "node"
args = ["otro.js"]

[mcp_servers.otro.env]
A = "1"

[windows]
sandbox = "elevated"
"""


def _preparar(monkeypatch, tmp_path, texto=None):
    ruta = tmp_path / ".codex" / "config.toml"
    ruta.parent.mkdir(parents=True)
    if texto is not None:
        ruta.write_text(texto, encoding="utf-8")
    monkeypatch.setattr(instalar, "CONFIG_CODEX", ruta)
    monkeypatch.setattr(instalar, "comando_mcp", lambda: [r"D:\N\app\neutron-mcp.exe"])
    return ruta


def test_sin_codex_no_escribe_nada(monkeypatch, tmp_path):
    monkeypatch.setattr(instalar, "CONFIG_CODEX", tmp_path / "no" / "config.toml")
    assert "no está instalado" in instalar.registrar_en_codex()
    assert not (tmp_path / "no").exists()


def test_registra_y_conserva_lo_demas(monkeypatch, tmp_path):
    ruta = _preparar(monkeypatch, tmp_path, PREVIO)
    assert "registrado" in instalar.registrar_en_codex()
    datos = tomllib.loads(ruta.read_text(encoding="utf-8"))
    assert datos["mcp_servers"]["neutron"]["command"] == r"D:\N\app\neutron-mcp.exe"
    assert datos["mcp_servers"]["neutron"]["env"] == {"NEUTRON_CLIENTE": "codex", "NEUTRON_PERFIL": "corto"}
    assert datos["mcp_servers"]["otro"] == {"command": "node", "args": ["otro.js"], "env": {"A": "1"}}
    assert datos["windows"] == {"sandbox": "elevated"} and datos["model"] == "gpt-5"
    assert (ruta.parent / "config.toml.neutron-respaldo").read_text(encoding="utf-8") == PREVIO
    assert "al día" in instalar.registrar_en_codex()


def test_corrige_la_ruta_sin_duplicar(monkeypatch, tmp_path):
    ruta = _preparar(monkeypatch, tmp_path, PREVIO)
    instalar.registrar_en_codex()
    monkeypatch.setattr(instalar, "comando_mcp", lambda: [r"E:\Neutron\neutron-mcp.exe"])
    assert "registrado" in instalar.registrar_en_codex()
    texto = ruta.read_text(encoding="utf-8")
    assert texto.count("[mcp_servers.neutron]") == 1 and texto.count("[mcp_servers.neutron.env]") == 1
    assert tomllib.loads(texto)["mcp_servers"]["neutron"]["command"] == r"E:\Neutron\neutron-mcp.exe"
    assert tomllib.loads(texto)["windows"] == {"sandbox": "elevated"}


def test_config_vacia_o_inexistente(monkeypatch, tmp_path):
    ruta = _preparar(monkeypatch, tmp_path)
    assert "registrado" in instalar.registrar_en_codex()
    assert tomllib.loads(ruta.read_text(encoding="utf-8"))["mcp_servers"]["neutron"]["args"] == []


def test_conexiones_dice_quien_ve_a_neutron(monkeypatch, tmp_path):
    _preparar(monkeypatch, tmp_path, PREVIO)
    assert instalar.conexiones()["codex"] == {"instalada": True, "conectada": False}
    instalar.registrar_en_codex()
    c = instalar.conexiones()
    assert c["codex"]["conectada"] and c["comando"] == r"D:\N\app\neutron-mcp.exe"
    assert set(c) == {"claude", "opencode", "codex", "comando", "args"}
