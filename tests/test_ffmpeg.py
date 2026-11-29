"""puente/ffmpeg.py: FFmpeg del PATH o, si no está, el de <unidad>:\\Neutron-paquetes\\ffmpeg."""

import os

from puente import ffmpeg


def test_prefiere_el_path(monkeypatch):
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda n: "C:/x/ffmpeg.exe")
    assert ffmpeg.ruta() == "C:/x/ffmpeg.exe" and ffmpeg.exe() == "C:/x/ffmpeg.exe"


def test_busca_en_neutron_paquetes(monkeypatch, tmp_path):
    exe = tmp_path / "Neutron-paquetes" / "ffmpeg" / "ffmpeg-master-latest-win64-gpl" / "bin" / ffmpeg.NOMBRE
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda n: None)
    monkeypatch.setattr(ffmpeg, "_unidades", lambda: [tmp_path])
    ffmpeg._en_paquetes.cache_clear()
    try:
        assert ffmpeg.ruta() == str(exe)
        env = ffmpeg.entorno({"PATH": "C:/otro"})
        assert env["PATH"].split(os.pathsep)[0] == str(exe.parent)
    finally:
        ffmpeg._en_paquetes.cache_clear()


def test_sin_ffmpeg(monkeypatch, tmp_path):
    monkeypatch.setattr(ffmpeg.shutil, "which", lambda n: None)
    monkeypatch.setattr(ffmpeg, "_unidades", lambda: [tmp_path])
    ffmpeg._en_paquetes.cache_clear()
    try:
        assert ffmpeg.ruta() is None and ffmpeg.exe() == "ffmpeg"
        assert ffmpeg.entorno({"PATH": "C:/otro"})["PATH"] == "C:/otro"
    finally:
        ffmpeg._en_paquetes.cache_clear()
