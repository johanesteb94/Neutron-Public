"""El candado de instalar.py (2026-11-25): el código de Dev no pisa el MCP registrado de una app instalada.
Todo con archivos de configuración falsos en tmp_path: nunca toca ~/.claude.json de verdad."""

import json

import pytest

from puente import instalar


@pytest.fixture
def configs(tmp_path, monkeypatch):
    claude, opencode = tmp_path / ".claude.json", tmp_path / "oc" / "opencode.json"
    monkeypatch.setattr(instalar, "CONFIG_CLAUDE", claude)
    monkeypatch.setattr(instalar, "CONFIG_OPENCODE", opencode)
    monkeypatch.setattr(instalar.time, "sleep", lambda s: None)
    exe = tmp_path / "Neutron" / "neutron-mcp.exe"
    exe.parent.mkdir()
    exe.write_bytes(b"MZ")
    return claude, opencode, exe


def _registrar(claude, opencode, comando):
    claude.write_text(json.dumps({"mcpServers": {"orq-puente": {"type": "stdio", "command": comando,
                                                                "args": [], "env": {}}}}), encoding="utf-8")
    opencode.parent.mkdir(exist_ok=True)
    opencode.write_text(json.dumps({"mcp": {"neutron": {"command": [comando]}}}), encoding="utf-8")


def test_dev_no_pisa_la_app_instalada(configs):
    claude, opencode, exe = configs
    _registrar(claude, opencode, str(exe))
    assert "lo atiende la app instalada" in instalar.registrar_mcp()
    assert "lo atiende la app instalada" in instalar.registrar_en_opencode()
    assert json.loads(claude.read_text(encoding="utf-8"))["mcpServers"]["orq-puente"]["command"] == str(exe)
    assert json.loads(opencode.read_text(encoding="utf-8"))["mcp"]["neutron"]["command"] == [str(exe)]


def test_dev_a_proposito_si_lo_cambia(configs):
    claude, opencode, exe = configs
    _registrar(claude, opencode, str(exe))
    assert "registrado" in instalar.registrar_mcp(forzar_dev=True)
    assert json.loads(claude.read_text(encoding="utf-8"))["mcpServers"]["orq-puente"]["command"] != str(exe)


def test_instalada_que_ya_no_existe_o_sin_registro_se_corrige(configs):
    claude, opencode, exe = configs
    _registrar(claude, opencode, str(exe.parent / "otra" / "neutron-mcp.exe"))  # se desinstaló
    assert "registrado" in instalar.registrar_mcp()
    claude.unlink()
    assert "registrado" in instalar.registrar_mcp()


def test_la_app_congelada_siempre_se_registra(configs, monkeypatch):
    claude, opencode, exe = configs
    _registrar(claude, opencode, str(exe))
    otra = exe.parent.parent / "Otra" / "neutron-mcp.exe"
    otra.parent.mkdir()
    otra.write_bytes(b"MZ")
    monkeypatch.setattr(instalar.sys, "frozen", True, raising=False)
    monkeypatch.setattr(instalar.sys, "executable", str(otra.parent / "Neutron.exe"))
    assert "registrado" in instalar.registrar_mcp()
    assert json.loads(claude.read_text(encoding="utf-8"))["mcpServers"]["orq-puente"]["command"] == str(otra)
