"""Pruebas de puente/video_local.py: ni Node, ni FFmpeg, ni GPU. El proceso se simula con `correr`."""

import subprocess
from pathlib import Path

import pytest

from puente import video_local

SALIDA_HVE = """[pt] pipelines compiled in 32157 ms on {"vendor":"nvidia","arch":"ampere","desc":""}
hello.png: 64 spp 960x720 in 4.29 s render + 0.02 s denoise/tonemap = 14.92 spp/s, 10.3 Mpaths/s; 16140 tris, 4 instances
"""


@pytest.fixture
def base_hve(tmp_path):
    """Una carpeta con lo mínimo que `motor` mira para decir que HVE está instalado."""
    engine = tmp_path / "skills" / "code-based-films" / "engine"
    (engine / "bin").mkdir(parents=True)
    (engine / "bin" / "render.mjs").write_text("// falso\n", encoding="utf-8")
    (engine / "node_modules" / "puppeteer-core").mkdir(parents=True)
    return tmp_path


def test_argv_cuadro_arma_el_comando(base_hve):
    argv = video_local.argv_cuadro("e.json", "o.png", 64, base_hve)
    assert argv[0] == "node"
    assert argv[-5:] == ["e.json", "--spp", "64", "--out", "o.png"]
    assert argv[1].endswith("render.mjs")


@pytest.mark.parametrize(
    "escena, salida, spp",
    [
        ("e.txt", "o.png", 64),
        ("e.json", "o.jpg", 64),
        ("e.json", "o.png", 0),
        ("e.json", "o.png", 2000),
        ("e.json", "o.png", "64"),
    ],
)
def test_argv_cuadro_rechaza_lo_invalido(base_hve, escena, salida, spp):
    with pytest.raises(ValueError):
        video_local.argv_cuadro(escena, salida, spp, base_hve)


def test_leer_tiempos_de_la_salida_de_hve():
    datos = video_local.leer_tiempos(SALIDA_HVE)
    assert datos["compilar_s"] == pytest.approx(32.157)
    assert datos["render_s"] == pytest.approx(4.29)
    assert datos["spp"] == 64
    assert datos["ancho"] == 960
    assert datos["alto"] == 720
    assert datos["gpu"] == "nvidia"


def test_leer_tiempos_de_un_texto_vacio_es_todo_none():
    datos = video_local.leer_tiempos("")
    assert set(datos) == {"compilar_s", "render_s", "spp", "ancho", "alto", "gpu"}
    assert all(valor is None for valor in datos.values())


def test_render_cuadro_ok_cuando_escribe_el_png(tmp_path, base_hve):
    salida = tmp_path / "cuadros" / "f_0001.png"
    llamadas = []

    class Proceso:
        returncode = 0
        stdout = SALIDA_HVE
        stderr = ""

    def falso(argv, **opciones):
        llamadas.append((argv, opciones))
        salida.parent.mkdir(parents=True, exist_ok=True)
        salida.write_bytes(b"\x89PNG falso")
        return Proceso()

    resultado = video_local.render_cuadro("e.json", salida, 64, base=base_hve, correr=falso)

    assert resultado["ok"] is True
    assert resultado["codigo"] == 0
    assert resultado["render_s"] == pytest.approx(4.29)
    assert len(llamadas) == 1
    argv, opciones = llamadas[0]
    assert argv[0] == "node"
    assert opciones["cwd"] == str(base_hve)
    assert opciones["timeout"] == 900


def test_render_cuadro_falla_si_no_aparece_el_png(tmp_path, base_hve):
    salida = tmp_path / "f_0001.png"

    class Proceso:
        returncode = 0
        stdout = SALIDA_HVE
        stderr = ""

    resultado = video_local.render_cuadro(
        "e.json", salida, 64, base=base_hve, correr=lambda argv, **opciones: Proceso()
    )

    assert resultado["ok"] is False
    assert "error" not in resultado


def test_render_cuadro_falla_si_se_pasa_del_tiempo(tmp_path, base_hve):
    def lento(argv, **opciones):
        raise subprocess.TimeoutExpired(cmd=argv, timeout=opciones.get("timeout"))

    resultado = video_local.render_cuadro(
        "e.json", tmp_path / "f_0001.png", 64, tiempo_max_s=5, base=base_hve, correr=lento
    )

    assert resultado["ok"] is False
    assert resultado["codigo"] is None
    assert "se pasó del tiempo" in resultado["error"]


def test_render_cuadro_sin_hve_no_corre_nada(tmp_path):
    def falso(argv, **opciones):
        raise AssertionError("no se tenía que correr nada sin HVE")

    resultado = video_local.render_cuadro(
        "e.json", tmp_path / "f_0001.png", 64, base=tmp_path / "vacia", correr=falso
    )

    assert resultado["ok"] is False
    assert "HVE no está instalado" in resultado["error"]


def test_argv_video_une_los_cuadros():
    argv = video_local.argv_video(Path("c"), "v.mp4", 24)
    assert Path(argv[0]).stem == "ffmpeg"
    assert "f_%04d.png" in " ".join(argv)
    assert argv[-1] == "v.mp4"


@pytest.mark.parametrize("salida, fps", [("v.gif", 24), ("v.mp4", 0), ("v.mp4", 61)])
def test_argv_video_rechaza_lo_invalido(salida, fps):
    with pytest.raises(ValueError):
        video_local.argv_video(Path("c"), salida, fps)


def test_la_herramienta_mcp_estado_y_accion_desconocida(monkeypatch, tmp_path):
    import anyio
    import servidor_mcp
    from puente import video_local
    monkeypatch.setattr(video_local, "carpeta", lambda: tmp_path)
    monkeypatch.setattr(video_local, "ollama_en_gpu", lambda: [])
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    r = anyio.run(servidor_mcp.video_local, "estado")
    assert "NO listo" in r and "code-based-films" in r
    assert "«estado»" in anyio.run(servidor_mcp.video_local, "otra")
    assert "No salió el cuadro" in anyio.run(servidor_mcp.video_local, "cuadro", "e.json", str(tmp_path / "o.png"))


class ClienteFalso:
    """Un Ollama de mentira: devuelve los modelos que le digan y apunta los POST."""

    def __init__(self, modelos=None, error=None):
        self.modelos = modelos or []
        self.error = error
        self.posts = []

    def get(self, url, timeout=None):
        if self.error:
            raise self.error
        modelos = self.modelos

        class Respuesta:
            def json(self):
                return {"models": modelos}

        return Respuesta()

    def post(self, url, json=None, timeout=None):
        self.posts.append({"url": url, "json": json, "timeout": timeout})
        return object()


def test_ollama_en_gpu_solo_cuenta_los_que_estan_en_la_vram():
    cliente = ClienteFalso([
        {"name": "gemma4:e4b", "size_vram": 5800000000},
        {"name": "otro:1b", "size_vram": 0},
    ])
    assert video_local.ollama_en_gpu(cliente) == [{"nombre": "gemma4:e4b", "vram_gb": 5.8}]


def test_ollama_en_gpu_si_ollama_no_responde_es_vacio():
    assert video_local.ollama_en_gpu(ClienteFalso(error=OSError("no está Ollama"))) == []


def test_liberar_gpu_descarga_cada_modelo_de_la_vram():
    cliente = ClienteFalso([
        {"name": "gemma4:e4b", "size_vram": 5800000000},
        {"name": "qwen:7b", "size_vram": 2000000000},
        {"name": "otro:1b", "size_vram": 0},
    ])

    liberados = video_local.liberar_gpu(cliente)

    assert liberados == ["gemma4:e4b", "qwen:7b"]
    assert [p["json"]["model"] for p in cliente.posts] == ["gemma4:e4b", "qwen:7b"]
    assert all(p["json"]["keep_alive"] == 0 for p in cliente.posts)
    assert all(p["url"].endswith("/api/generate") for p in cliente.posts)


def test_la_herramienta_no_renderiza_si_ollama_ocupa_la_gpu(monkeypatch, tmp_path):
    import anyio
    import servidor_mcp
    from puente import video_local

    monkeypatch.setattr(video_local, "ollama_en_gpu", lambda: [{"nombre": "gemma4:e4b", "vram_gb": 5.8}])

    def no_renderizar(*args, **kwargs):
        raise AssertionError("no se tenía que renderizar con Ollama en la GPU")

    monkeypatch.setattr(video_local, "render_cuadro", no_renderizar)
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)

    r = anyio.run(servidor_mcp.video_local, "cuadro", "e.json", str(tmp_path / "o.png"))

    assert r.startswith("Ollama está usando la tarjeta de video:")
    assert "gemma4:e4b (5.8 GB)" in r
    assert "liberar_gpu=true" in r


def test_la_herramienta_con_liberar_gpu_libera_y_renderiza(monkeypatch, tmp_path):
    import anyio
    import servidor_mcp
    from puente import video_local

    llamadas = []
    monkeypatch.setattr(video_local, "ollama_en_gpu", lambda: [{"nombre": "gemma4:e4b", "vram_gb": 5.8}])
    monkeypatch.setattr(
        video_local, "liberar_gpu", lambda: llamadas.append("liberar") or ["gemma4:e4b"]
    )

    def render_falso(*args, **kwargs):
        llamadas.append("render")
        return {
            "ok": True, "codigo": 0, "segundos": 36.5, "salida": str(tmp_path / "o.png"), "log": "",
            "compilar_s": 32.157, "render_s": 4.29, "spp": 64, "ancho": 960, "alto": 720, "gpu": "nvidia",
        }

    monkeypatch.setattr(video_local, "render_cuadro", render_falso)
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)

    r = anyio.run(servidor_mcp.video_local, "cuadro", "e.json", str(tmp_path / "o.png"), 64, "", 24, True)

    assert r.startswith("Liberé la GPU:")
    assert "gemma4:e4b" in r
    assert llamadas == ["liberar", "render"]


def test_argv_secuencia_compila_una_vez_y_valida(tmp_path):
    import pytest
    from puente import video_local
    argv = video_local.argv_secuencia("e/f_%04d.json", 1, 48, tmp_path / "c", 32, base=tmp_path)
    assert argv[0] == "node" and argv[2:7] == ["e/f_%04d.json", "--frames", "1-48", "--spp", "32"]
    assert argv[-1].endswith("f_%04d.png")
    for malo in (("e/f.json", 1, 2), ("e/f_%04d.png", 1, 2), ("e/f_%04d.json", 5, 2), ("e/f_%04d.json", 0, 2)):
        with pytest.raises(ValueError):
            video_local.argv_secuencia(malo[0], malo[1], malo[2], tmp_path, base=tmp_path)


def test_carpeta_no_sigue_una_ruta_de_otro_equipo(monkeypatch, tmp_path):
    r"""equipo.yaml viaja por OneDrive: en la oficina traía E:\...\hve del otro equipo, que aquí no existe, y el video
    local buscaba ahí aunque la app trae su HVE dentro (2026-11-17). La config manda solo si la carpeta existe."""
    from puente import video_local
    from puente.config import CONFIG
    raiz = tmp_path / "Neutron"
    (raiz / "herramientas" / "hve").mkdir(parents=True)
    monkeypatch.setattr(video_local, "RAIZ", raiz)
    monkeypatch.setitem(CONFIG, "video_local", {"hve": str(tmp_path / "no-existe" / "hve")})
    assert video_local.carpeta() == raiz / "herramientas" / "hve"
    otra = tmp_path / "otra-hve"
    otra.mkdir()
    monkeypatch.setitem(CONFIG, "video_local", {"hve": str(otra)})
    assert video_local.carpeta() == otra                       # existe: manda la config
