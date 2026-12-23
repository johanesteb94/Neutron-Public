"""Errores que no se ven en el equipo donde todo está (2026-12-20).

1. Un proyecto en una unidad desconectada (WinError 433) o sin permiso (WinError 5): `resolve()` e `is_dir()` se caían
   y con ellos la lista de proyectos, el estado del panel («el panel no arrancó») y la sincronización de memorias.
2. NVIDIA con un modelo «DEGRADED» (400): `nvidia_chat` cortaba sin probar el modelo siguiente.
"""

from pathlib import Path

import httpx
import pytest

from puente import catalogo, modelos, privacidad


def _unidad_desconectada(self, *a, **k):
    raise OSError(433, "Se ha especificado un dispositivo que no existe", str(self))


def test_una_unidad_desconectada_no_tumba_la_lista_de_proyectos(monkeypatch, tmp_path):
    archivo = tmp_path / "proyectos.yaml"
    archivo.write_text("lejos:\n  ruta: 'Q:\\\\Proyectos\\\\Lejos'\n  privacidad: solo_local\n", encoding="utf-8")
    monkeypatch.setattr(privacidad, "ARCHIVO", archivo)
    monkeypatch.setattr(privacidad, "rutas_de_este_equipo", lambda: {})
    monkeypatch.setattr(Path, "resolve", _unidad_desconectada)
    monkeypatch.setattr(Path, "is_dir", _unidad_desconectada)
    proyectos = catalogo.listar()
    assert proyectos["lejos"]["existe"] is False
    assert proyectos["lejos"]["ruta"].endswith("Lejos")


def test_carpeta_existe_nunca_se_cae(monkeypatch, tmp_path):
    assert privacidad.carpeta_existe(tmp_path)
    monkeypatch.setattr(Path, "is_dir", lambda self: (_ for _ in ()).throw(PermissionError(5, "Acceso denegado")))
    assert privacidad.carpeta_existe(tmp_path) is False


def test_nvidia_degradado_pasa_al_modelo_siguiente(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "prueba")
    monkeypatch.setitem(modelos.CONFIG["nvidia"], "modelo_consulta", "respaldo/ok")
    pedidos = []

    def post(url, json=None, **kw):
        pedidos.append(json["model"])
        peticion = httpx.Request("POST", url)
        if json["model"] == "roto/degradado":
            return httpx.Response(400, json={"detail": "DEGRADED function cannot be invoked"}, request=peticion)
        return httpx.Response(200, json={"choices": [{"message": {"content": "hola"}}]}, request=peticion)

    monkeypatch.setattr(modelos.httpx, "post", post)
    assert modelos.nvidia_chat("di hola", modelo="roto/degradado") == "hola"
    assert pedidos == ["roto/degradado", "respaldo/ok"]


def test_nvidia_sin_ningun_modelo_dice_cuales_fallaron(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "prueba")
    monkeypatch.setitem(modelos.CONFIG["nvidia"], "modelo_consulta", "solo/uno")
    monkeypatch.setattr(modelos.httpx, "post", lambda url, **k: (_ for _ in ()).throw(httpx.ReadTimeout("mudo")))
    with pytest.raises(RuntimeError, match="solo/uno: ReadTimeout"):
        modelos.nvidia_chat("di hola")


def test_un_proyecto_sin_carpeta_no_apunta_a_neutron(tmp_path, monkeypatch):
    """2026-12-23: tres proyectos del dueño no tenían carpeta en este equipo y resolvían a LA
    CARPETA DE NEUTRON (Path("") junto a RAIZ). Una tarea o una prueba de seguridad sobre ellos caía en su código."""
    from puente import privacidad
    archivo = tmp_path / "proyectos.yaml"
    archivo.write_text("sin-ruta:\n  privacidad: permite_nube\nvacia:\n  ruta: ''\nbien:\n  ruta: E:/algo\n",
                       encoding="utf-8")
    monkeypatch.setattr(privacidad, "ARCHIVO", archivo)
    monkeypatch.setattr(privacidad, "rutas_de_este_equipo", lambda: {})
    p = privacidad.proyectos()
    for nombre in ("sin-ruta", "vacia"):
        assert p[nombre]["sin_carpeta"] is True
        assert p[nombre]["ruta_abs"] != str(privacidad.RAIZ)
        assert not privacidad.carpeta_existe(p[nombre]["ruta_abs"])
    assert "sin_carpeta" not in p["bien"]
