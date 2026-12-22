"""Video local: cuadros con HVE (Higgsfield Video Engineer) y la unión con FFmpeg.

HVE es un renderizador por WebGPU que corre con Node, en el equipo del dueño. Este módulo arma el
argv fijo de cada orden, valida las rutas y los números, corre con tiempo límite y lee los tiempos
que HVE escribe en su salida para saber cuánto costó cada cuadro.

Ningún modelo elige ejecutables ni arma comandos: las rutas de HVE y de FFmpeg salen de la
configuración (o de la carpeta por defecto), los argumentos son plantillas fijas y lo único que
llega de fuera son nombres de archivo y números, que se validan antes de usarse.

Todo es local: no se llama a ninguna nube, ni se sube un cuadro a ningún sitio.
"""

import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import ffmpeg as _ffmpeg
from .config import CONFIG, RAIZ

# «[pt] pipelines compiled in 32157 ms on {"vendor":"nvidia",...}»
_COMPILAR = re.compile(r"pipelines compiled in\s+([0-9.]+)\s*ms")
_GPU = re.compile(r'"vendor"\s*:\s*"([^"]*)"')
# «hello.png: 64 spp 960x720 in 4.29 s render + ...»
_CUADRO = re.compile(r"(\d+)\s+spp\s+(\d+)x(\d+)\s+in\s+([0-9.]+)\s*s\s+render")


def carpeta() -> Path:
    """Dónde vive HVE: lo que diga la config o, por defecto, junto a la carpeta de Neutron."""
    # La config manda solo si esa carpeta existe EN ESTE equipo: equipo.yaml viaja por OneDrive y trajo la ruta del otro
    # (la de la otra unidad) a la oficina, donde no hay nada; el video local buscaba ahí aunque la app traía su HVE.
    propia = (CONFIG.get("video_local") or {}).get("hve")
    if propia and Path(propia).is_dir():
        return Path(propia)
    # Desde 2026-11-17 el instalador trae HVE dentro (<Neutron>\herramientas\hve); la copia de desarrollo lo tiene
    # junto a la carpeta de Neutron (<carpeta de arriba>\herramientas\hve).
    dentro = RAIZ / "herramientas" / "hve"
    if dentro.is_dir():
        return dentro
    vecina = RAIZ.parent / "herramientas" / "hve"
    return vecina if vecina.is_dir() or not propia else Path(propia)


def motor(base: Path | None = None) -> dict:
    """Qué hay de HVE y de FFmpeg en este equipo. No ejecuta nada: solo mira archivos y el PATH."""
    base = Path(base) if base else carpeta()
    render = base / "skills" / "code-based-films" / "engine" / "bin" / "render.mjs"
    puppeteer = base / "skills" / "code-based-films" / "engine" / "node_modules" / "puppeteer-core"
    return {
        "instalado": render.is_file() and puppeteer.is_dir(),
        "render": str(render),
        "node": shutil.which("node"),
        "ffmpeg": _ffmpeg.ruta(),
    }


def argv_cuadro(escena, salida, spp: int = 64, base: Path | None = None) -> list[str]:
    """El comando fijo de un cuadro, ya validado: node render.mjs <escena.json> --spp N --out <x.png>."""
    escena = str(escena)
    salida = str(salida)
    if not escena.lower().endswith(".json"):
        raise ValueError(f"la escena tiene que terminar en .json: {escena}")
    if not salida.lower().endswith(".png"):
        raise ValueError(f"la salida del cuadro tiene que terminar en .png: {salida}")
    if isinstance(spp, bool) or not isinstance(spp, int) or not 1 <= spp <= 1024:
        raise ValueError(f"spp tiene que ser un entero entre 1 y 1024: {spp!r}")
    base = Path(base) if base else carpeta()
    render = base / "skills" / "code-based-films" / "engine" / "bin" / "render.mjs"
    return ["node", str(render), escena, "--spp", str(spp), "--out", salida]


def leer_tiempos(texto: str) -> dict:
    """Los tiempos y el tamaño del cuadro que HVE escribe en su salida. Lo que no aparezca, None."""
    datos = {"compilar_s": None, "render_s": None, "spp": None, "ancho": None, "alto": None, "gpu": None}
    texto = texto or ""
    compilar = _COMPILAR.search(texto)
    if compilar:
        datos["compilar_s"] = float(compilar.group(1)) / 1000.0
    gpu = _GPU.search(texto)
    if gpu:
        datos["gpu"] = gpu.group(1)
    cuadro = _CUADRO.search(texto)
    if cuadro:
        datos["spp"] = int(cuadro.group(1))
        datos["ancho"] = int(cuadro.group(2))
        datos["alto"] = int(cuadro.group(3))
        datos["render_s"] = float(cuadro.group(4))
    return datos


def render_cuadro(escena, salida, spp=64, tiempo_max_s=900, base=None, correr=subprocess.run) -> dict:
    """Renderiza un cuadro con HVE y devuelve cómo salió, con los tiempos que reportó.

    `correr` es el que lanza el proceso (en las pruebas, uno falso que no toca Node ni la GPU)."""
    salida = Path(salida)
    base = Path(base) if base else carpeta()
    argv = argv_cuadro(escena, salida, spp, base=base)
    resultado = {
        "ok": False,
        "codigo": None,
        "segundos": 0.0,
        "salida": str(salida),
        "log": "",
        "compilar_s": None,
        "render_s": None,
        "spp": None,
        "ancho": None,
        "alto": None,
        "gpu": None,
    }
    if not motor(base)["instalado"]:
        resultado["error"] = f"HVE no está instalado en {base}"
        return resultado
    salida.parent.mkdir(parents=True, exist_ok=True)
    opciones = {"cwd": str(base), "capture_output": True, "text": True, "timeout": tiempo_max_s}
    if sys.platform == "win32":
        opciones["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    inicio = time.monotonic()
    try:
        proceso = correr(argv, **opciones)
    except subprocess.TimeoutExpired:
        resultado["segundos"] = round(time.monotonic() - inicio, 3)
        resultado["error"] = f"se pasó del tiempo ({tiempo_max_s} s)"
        return resultado
    resultado["segundos"] = round(time.monotonic() - inicio, 3)
    texto = f"{getattr(proceso, 'stdout', '') or ''}{getattr(proceso, 'stderr', '') or ''}"
    resultado["log"] = texto[-2000:]
    resultado["codigo"] = getattr(proceso, "returncode", None)
    resultado.update(leer_tiempos(texto))
    resultado["ok"] = (
        resultado["codigo"] == 0 and salida.is_file() and salida.stat().st_size > 0
    )
    return resultado


def argv_secuencia(patron, desde: int, hasta: int, carpeta_salida, spp: int = 32, base: Path | None = None) -> list[str]:
    """Varios cuadros en UNA sola ejecución (HVE compila una vez: medido 2026-11-17 en la 3050, 48 cuadros 960×540 a
    32 spp en 64 s en total, contra ~10 s de arranque por cuadro suelto). `patron` es la ruta de las escenas con
    «%04d» (f_%04d.json); los cuadros salen como f_%04d.png en `carpeta_salida`, listos para argv_video."""
    patron = str(patron)
    if "%04d" not in patron or not patron.lower().endswith(".json"):
        raise ValueError(f"el patrón de escenas tiene que llevar %04d y terminar en .json: {patron}")
    for nombre, n in (("desde", desde), ("hasta", hasta), ("spp", spp)):
        if isinstance(n, bool) or not isinstance(n, int) or n < 1:
            raise ValueError(f"{nombre} tiene que ser un entero mayor que 0: {n!r}")
    if hasta < desde or hasta - desde >= 2400 or spp > 1024:
        raise ValueError("de 1 a 2400 cuadros por secuencia y spp hasta 1024")
    base = Path(base) if base else carpeta()
    render = base / "skills" / "code-based-films" / "engine" / "bin" / "render.mjs"
    return ["node", str(render), patron, "--frames", f"{desde}-{hasta}", "--spp", str(spp),
            "--out", str(Path(carpeta_salida) / "f_%04d.png")]


def _ollama_url() -> str:
    """La dirección de Ollama en este equipo (la de la config o la de siempre)."""
    return (CONFIG.get("ollama") or {}).get("url", "http://127.0.0.1:11434")


def ollama_en_gpu(cliente=None) -> list[dict]:
    """Qué modelos de Ollama están cargados en la VRAM: [{"nombre": str, "vram_gb": float}].

    Solo cuenta los que tienen `size_vram` > 0. Si Ollama no responde (cualquier excepción) o no hay
    ninguno, devuelve []. `cliente` es quien hace el GET (en las pruebas, uno falso: no toca Ollama)."""
    if cliente is None:
        import httpx as cliente
    try:
        respuesta = cliente.get(f"{_ollama_url()}/api/ps", timeout=5)
        modelos = respuesta.json().get("models") or []
        return [
            {"nombre": str(m.get("name") or ""), "vram_gb": round((m.get("size_vram") or 0) / 1e9, 1)}
            for m in modelos
            if (m.get("size_vram") or 0) > 0
        ]
    except Exception:
        return []


def liberar_gpu(cliente=None) -> list[str]:
    """Descarga de la VRAM los modelos de Ollama que la ocupan, sin apagar Ollama.

    Le pide a Ollama `keep_alive: 0` por cada modelo cargado y devuelve los nombres liberados (los
    que fallen no se cuentan). `cliente` es quien hace el POST (en las pruebas, uno falso)."""
    if cliente is None:
        import httpx as cliente
    url = _ollama_url()
    liberados = []
    for modelo in ollama_en_gpu(cliente):
        try:
            r = cliente.post(f"{url}/api/generate", json={"model": modelo["nombre"], "keep_alive": 0}, timeout=30)
            if getattr(r, "status_code", 200) >= 400:
                continue
        except Exception:
            continue
        liberados.append(modelo["nombre"])
    return liberados


# Calidad de los videos (2026-12-22). Medido en videos ya hechos: el armado comprimía dos veces (cuadros → crf 23 →
# crf 20) y uno de 1080p quedaba en 1,8 Mbps; al subirlo, la red social lo comprimía una tercera vez y se veía sin HD.
# Ahora se comprime UNA vez desde los PNG y salen tres versiones. `tope`: (maxrate, bufsize).
CALIDADES = {
    "original": {"crf": 10, "tope": None, "audio": "320k", "para": "guardar, editar y volver a exportar"},
    "redes": {"crf": 15, "tope": ("20M", "40M"), "audio": "256k", "para": "Instagram, TikTok, YouTube y LinkedIn"},
    "ligera": {"crf": 20, "tope": ("5M", "10M"), "audio": "160k", "para": "WhatsApp y correo"},
}
# Los PNG son RGB: sin decir la matriz, FFmpeg convierte con BT.601 y no lo anota; el reproductor supone BT.709 en HD y
# los colores se corren.
# `setparams` al final: el cuadro manda sobre -color_primaries y -color_trc, y sin él esos dos salían «unknown».
COLOR_709 = ("scale=out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p,"
             "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709")


def argv_codec(calidad: str = "redes", fps: int = 30) -> list[str]:
    """Los argumentos fijos de H.264 de una calidad: BT.709 anotado, un cuadro clave cada 2 s (lo que piden las redes)
    y más bits a lo oscuro (aq-mode 3: los degradados nocturnos salían en franjas)."""
    if calidad not in CALIDADES:
        raise ValueError(f"calidad: {', '.join(CALIDADES)}; no {calidad!r}")
    c = CALIDADES[calidad]
    tope = ["-maxrate", c["tope"][0], "-bufsize", c["tope"][1]] if c["tope"] else []
    return ["-c:v", "libx264", "-preset", "slow", "-crf", str(c["crf"]), *tope, "-pix_fmt", "yuv420p",
            "-profile:v", "high", "-x264-params", "aq-mode=3", "-g", str(fps * 2),
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]


def argv_video(cuadros: Path, salida, fps: int = 24) -> list[str]:
    """El comando fijo que une los cuadros f_0001.png, f_0002.png... en un .mp4."""
    salida = str(salida)
    if not salida.lower().endswith(".mp4"):
        raise ValueError(f"el video tiene que terminar en .mp4: {salida}")
    if isinstance(fps, bool) or not isinstance(fps, int) or not 1 <= fps <= 60:
        raise ValueError(f"fps tiene que ser un entero entre 1 y 60: {fps!r}")
    return [
        _ffmpeg.exe(),
        "-y",
        "-framerate",
        str(fps),
        "-i",
        str(Path(cuadros) / "f_%04d.png"),
        "-vf",
        COLOR_709,
        *argv_codec("original", int(fps)),
        "-movflags",
        "+faststart",
        salida,
    ]
