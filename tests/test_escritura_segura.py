"""Escritura segura de configuraciones (2026-12-03): el config.toml de Codex amaneció lleno de ceros tras un apagado
y Codex no abría. Ahora: fsync antes de reemplazar, respaldo vivo y un archivo dañado no se toca."""

import json
import tomllib

import pytest

from puente import escritura_segura as es
from puente import instalar

BUENO = 'model = "gpt-5"\n\n[windows]\nsandbox = "elevated"\n'


def test_escribe_valida_y_fuerza_al_disco(tmp_path, monkeypatch):
    llamadas = []
    original = es.os.fsync
    monkeypatch.setattr(es.os, "fsync", lambda fd: (llamadas.append(fd), original(fd)))
    ruta = tmp_path / "config.toml"
    es.escribir(ruta, BUENO, validar=tomllib.loads)
    assert ruta.read_text(encoding="utf-8") == BUENO
    assert llamadas, "sin fsync el contenido puede no llegar al disco antes del cambio de nombre"
    assert [p.name for p in tmp_path.iterdir()] == ["config.toml"]  # no deja temporales


def test_contenido_nuevo_invalido_no_toca_nada(tmp_path):
    ruta = tmp_path / "config.toml"
    ruta.write_text(BUENO, encoding="utf-8")
    with pytest.raises(tomllib.TOMLDecodeError):
        es.escribir(ruta, "esto = = roto", validar=tomllib.loads)
    assert ruta.read_text(encoding="utf-8") == BUENO


def test_archivo_lleno_de_ceros_no_se_toca_y_dice_donde_esta_el_respaldo(tmp_path):
    ruta, respaldo = tmp_path / "config.toml", tmp_path / "config.toml.neutron-respaldo"
    ruta.write_bytes(b"\x00" * 3158)
    respaldo.write_text(BUENO, encoding="utf-8")
    with pytest.raises(es.ArchivoDanado) as e:
        es.escribir(ruta, BUENO + 'x = 1\n', validar=tomllib.loads, respaldo=respaldo)
    assert "ceros" in str(e.value) and str(respaldo) in str(e.value)
    assert ruta.read_bytes() == b"\x00" * 3158
    assert respaldo.read_text(encoding="utf-8") == BUENO  # el dañado nunca pisa al bueno


def test_respaldo_vivo_guarda_la_version_anterior_cada_vez(tmp_path):
    ruta, respaldo = tmp_path / "a.json", tmp_path / "a.json.neutron-respaldo"
    for n in (1, 2, 3):
        es.escribir(ruta, json.dumps({"n": n}), validar=json.loads, respaldo=respaldo)
    assert json.loads(respaldo.read_text(encoding="utf-8")) == {"n": 2}
    assert json.loads(ruta.read_text(encoding="utf-8")) == {"n": 3}


def test_conserva_crlf_y_no_reescribe_si_no_cambia(tmp_path):
    ruta = tmp_path / "equipo.yaml"
    ruta.write_bytes(b"a: 1\r\nb: 2\r\n")
    antes = ruta.stat().st_mtime_ns
    es.escribir(ruta, "a: 1\nb: 2\n")
    assert ruta.stat().st_mtime_ns == antes
    es.escribir(ruta, "a: 1\nb: 3\n")
    assert ruta.read_bytes() == b"a: 1\r\nb: 3\r\n"


def test_danado_reconoce_ceros_binario_y_sintaxis():
    assert es.danado(b"") == ""
    assert "ceros" in es.danado(b"\x00\x00")
    assert "UTF-8" in es.danado(b"\xff\xfe\xfa")
    assert es.danado(b"x = = 1", tomllib.loads)
    assert es.danado(BUENO.encode(), tomllib.loads) == ""


def test_codex_con_config_en_ceros_avisa_y_no_lo_toca(monkeypatch, tmp_path):
    ruta = tmp_path / ".codex" / "config.toml"
    ruta.parent.mkdir()
    ruta.write_bytes(b"\x00" * 100)
    (ruta.parent / "config.toml.neutron-respaldo").write_text(BUENO, encoding="utf-8")
    monkeypatch.setattr(instalar, "CONFIG_CODEX", ruta)
    monkeypatch.setattr(instalar, "comando_mcp", lambda: [r"D:\N\app\neutron-mcp.exe"])
    mensaje = instalar.registrar_en_codex()
    assert mensaje.startswith("Codex:") and "no lo toqué" in mensaje and "neutron-respaldo" in mensaje
    assert ruta.read_bytes() == b"\x00" * 100


def test_codex_sano_actualiza_el_respaldo(monkeypatch, tmp_path):
    ruta = tmp_path / ".codex" / "config.toml"
    ruta.parent.mkdir()
    ruta.write_text(BUENO, encoding="utf-8")
    respaldo = ruta.parent / "config.toml.neutron-respaldo"
    respaldo.write_text("# viejo del 30/11\n", encoding="utf-8")
    monkeypatch.setattr(instalar, "CONFIG_CODEX", ruta)
    monkeypatch.setattr(instalar, "comando_mcp", lambda: [r"D:\N\app\neutron-mcp.exe"])
    assert "registrado" in instalar.registrar_en_codex()
    assert respaldo.read_text(encoding="utf-8") == BUENO
    assert tomllib.loads(ruta.read_text(encoding="utf-8"))["mcp_servers"]["neutron"]["command"].endswith("neutron-mcp.exe")


def test_opencode_en_ceros_no_se_confunde_con_comentarios(monkeypatch, tmp_path):
    ruta = tmp_path / "opencode.json"
    ruta.write_bytes(b"\x00" * 50)
    monkeypatch.setattr(instalar, "CONFIG_OPENCODE", ruta)
    mensaje = instalar.registrar_en_opencode()
    assert "ceros" in mensaje and "comentarios" not in mensaje
    assert ruta.read_bytes() == b"\x00" * 50
