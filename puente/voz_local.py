"""Voz local para narrar los videos de Neutron, opcional como la música.

Piper TTS (MIT) corre en CPU, sin red al hablar: el dueño elige la carpeta desde el Estudio,
Neutron la recuerda SOLO en este equipo (%LOCALAPPDATA%\\Neutron\\paquetes.json) y habla con un
argv fijo. El texto va por stdin (utf-8), nunca en el argv. De los trozos narrados salen también
los subtítulos .srt.

Lo que llega de fuera son solo textos, rutas y números, validados antes de usarse. Las descargas
van a URLs fijas de Piper (GitHub y Hugging Face) con su SHA-256 comprobado, y el zip se
descomprime sin zip-slip ni enlaces.
"""

import hashlib
import shutil
import subprocess
import sys
import time
import wave
import zipfile
from datetime import datetime
from pathlib import Path

import httpx

from .audio_local import guardar_paquete, leer_paquetes, revisar_destino
from .config import CONFIG, RAIZ

PIPER_ZIP = (
    "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip",
    "f3c58906402b24f3a96d92145f58acba6d86c9b5db896d207f78dc80811efcea",
)
HF = "https://huggingface.co/rhasspy/piper-voices/resolve/42301ec547bc2939386cf0ae9f9050ca05b1d3af/"
VOCES = {
    "claude": {
        "nombre": "Claude (México, alta calidad)",
        "licencia": "Apache-2.0",
        "onnx": (HF + "es/es_MX/claude/high/es_MX-claude-high.onnx",
                 "3ef40a71ea63852cd8ab7e6fa7d2ecdcfa67a0b47c9c48e3f10e02ee02083ea0"),
        "json": (HF + "es/es_MX/claude/high/es_MX-claude-high.onnx.json",
                 "1afc81f703c0e4cb3b4d7c0dca096b8b54a98806807f0170cf5eb5557723c12d"),
    },
    "ald": {
        "nombre": "Ald (México)",
        "licencia": "Unlicense",
        "onnx": (HF + "es/es_MX/ald/medium/es_MX-ald-medium.onnx",
                 "6ca4b9bc22b3fa19792c212822186fa0f34cb73c1bdced6be83e4038aa946e10"),
        "json": (HF + "es/es_MX/ald/medium/es_MX-ald-medium.onnx.json",
                 "94bd0137c7736b2b13ec5c04943e4a0a121b2793ad4bf20c64d625365839edc9"),
    },
}

# Kokoro-82M (2026-11-23, el dueño: «suena bien, ambas voces»): voz natural en español, pesos Apache-2.0, por
# kokoro-onnx (MIT) en CPU. Corre en SU entorno (uv, versión fija) como programa aparte, igual que Piper: el texto entra
# por stdin y el modelo se comprueba por sha256. Medido: ~1 s de cálculo por 1 s de audio (Piper 0,34).
KOKORO_PAQUETES = ("kokoro-onnx==0.4.9", "soundfile==0.13.1")
KOKORO_BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
KOKORO_ARCHIVOS = {
    "kokoro-v1.0.onnx": (KOKORO_BASE + "kokoro-v1.0.onnx",
                         "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5"),
    "voices-v1.0.bin": (KOKORO_BASE + "voices-v1.0.bin",
                        "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
}
VOCES_KOKORO = {
    "dora": {"nombre": "Dora (natural, Kokoro)", "licencia": "Apache-2.0", "motor": "kokoro", "id": "ef_dora"},
    "alex": {"nombre": "Alex (natural, Kokoro)", "licencia": "Apache-2.0", "motor": "kokoro", "id": "em_alex"},
    "santa": {"nombre": "Santa (natural, Kokoro)", "licencia": "Apache-2.0", "motor": "kokoro", "id": "em_santa"},
}
SCRIPT_KOKORO = """# Lo escribe Neutron (puente/voz_local.py): el texto llega por stdin, la voz y la salida por argumentos.
import argparse
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro

p = argparse.ArgumentParser()
p.add_argument("--voz", required=True)
p.add_argument("--velocidad", type=float, default=1.0)
p.add_argument("--silencio", type=float, default=0.3)
p.add_argument("--salida", required=True)
a = p.parse_args()
aqui = Path(__file__).resolve().parent
texto = sys.stdin.buffer.read().decode("utf-8")
k = Kokoro(str(aqui / "kokoro-v1.0.onnx"), str(aqui / "voices-v1.0.bin"))
audio, sr = k.create(texto, voice=a.voz, speed=a.velocidad, lang="es")
audio = np.concatenate([audio, np.zeros(int(sr * a.silencio), dtype=audio.dtype)])
sf.write(a.salida, audio, sr)
"""


# Qwen3-TTS 0.6B (2026-12-07, prueba a ciegas: ganó con 4 de 6 votos a Chatterbox, Pocket TTS y Kokoro): la voz más
# natural, Apache-2.0. Necesita tarjeta de video (2,7 GB medidos; ~30 s por frase en una RTX 3050 de 4 GB) y no trae
# voces hispanas: imita la voz de referencia «Lola» (plantillas/voz, con su crédito). Corre en SU entorno como Kokoro,
# carga el modelo desde su carpeta (por el nombre consultaría internet) y, si la tarjeta está ocupada, habla Dora.
QWEN_PAQUETES = ("qwen-tts==0.1.1", "soundfile==0.14.0", "truststore==0.10.5")
QWEN_TORCH = ("torch", "torchaudio")   # la build con CUDA, del índice de PyTorch: la de PyPI es solo CPU
QWEN_INDICE_TORCH = "https://download.pytorch.org/whl/cu130"
QWEN_MODELO = "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
QWEN_REVISION = "5d83992436eae1d760afd27aff78a71d676296fc"
QWEN_MEMORIA_GB = 3.0   # memoria de video libre que pide; con menos, Dora
# «Narrador» (2026-12-13, video de Navidad): voz masculina y grave para narrar, al estilo de la poesía hablada. Es Qwen3
# imitando a Kokoro `em_santa` a velocidad 0.9 (voz sintética, Apache-2.0: no es la voz de ninguna persona) y luego un
# tratamiento fijo con ffmpeg: medio tono más grave (asetrate), un poco más lenta, cuerpo en graves, compresión y un eco
# corto. Medido: 113–144 Hz y Whisper la transcribe exacta. Siempre frases completas: partirlas en «...» mata la
# entonación (se comprobó). Si la tarjeta está ocupada, habla Kokoro Santa con el mismo tratamiento.
FILTRO_NARRADOR = ("aresample=48000,asetrate=45120,aresample=48000,atempo=0.97,highpass=f=70,"
                   "equalizer=f=120:t=o:w=1:g=3.5,equalizer=f=2800:t=o:w=1.5:g=1.5,equalizer=f=6500:t=o:w=2:g=-2,"
                   "acompressor=threshold=-22dB:ratio=3:attack=8:release=180:makeup=2,"
                   "aecho=0.8:0.45:55|95:0.12|0.07,loudnorm=I=-16:TP=-2")
VOCES_QWEN = {
    "lola": {"nombre": "Lola (la más natural, Qwen3 · tarjeta de video)", "licencia": "Apache-2.0 · voz CC BY 4.0",
             "motor": "qwen", "referencia": "lola", "respaldo": ("dora", "claude")},
    "narrador": {"nombre": "Narrador (masculina y grave, Qwen3 · tarjeta de video)",
                 "licencia": "Apache-2.0 · voz sintética de Kokoro (Apache-2.0)", "motor": "qwen",
                 "referencia": "narrador", "tratamiento": FILTRO_NARRADOR, "respaldo": ("santa", "alex", "claude"),
                 "velocidad_respaldo": 0.9},
}
SCRIPT_QWEN = """# Lo escribe Neutron (puente/voz_local.py): el texto llega por stdin; modelo, voz de referencia y salida por argumentos.
import argparse
import json
import os
import sys

os.environ.setdefault("HF_HUB_OFFLINE", "1")   # todo es local: el modelo se carga desde su carpeta
import numpy as np
import soundfile as sf
import torch
from qwen_tts import Qwen3TTSModel

p = argparse.ArgumentParser()
p.add_argument("--modelo", required=True)
p.add_argument("--referencia", required=True)
p.add_argument("--referencia-texto", required=True)
p.add_argument("--silencio", type=float, default=0.3)
p.add_argument("--salida")
p.add_argument("--lote", action="store_true", help="stdin: JSON [{texto, salida}]; el modelo se carga una vez")
a = p.parse_args()
entrada = sys.stdin.buffer.read().decode("utf-8")
pedidos = json.loads(entrada) if a.lote else [{"texto": entrada, "salida": a.salida}]
ref_texto = open(a.referencia_texto, encoding="utf-8").read().strip()
m = Qwen3TTSModel.from_pretrained(a.modelo, device_map="cuda:0", dtype=torch.bfloat16)
for pedido in pedidos:
    wavs, sr = m.generate_voice_clone(text=pedido["texto"], language="Spanish", ref_audio=a.referencia,
                                      ref_text=ref_texto)
    audio = np.concatenate([wavs[0], np.zeros(int(sr * a.silencio), dtype=wavs[0].dtype)])
    sf.write(pedido["salida"], audio, sr)
"""


def voces_qwen() -> dict:
    """Las de Neutron (Lola, Narrador) y las propias que la persona agregó en el Estudio (voz_referencia)."""
    from . import voz_referencia
    return {**VOCES_QWEN, **voz_referencia.como_voces()}


def _motor(voz: str) -> str:
    return "qwen" if voz in voces_qwen() else "kokoro" if voz in VOCES_KOKORO else "piper"


def _referencia(q: Path, voz: str) -> tuple[Path, Path]:
    """El .wav y el .txt que imita una voz de Qwen3, dentro de <qwen3>/voces."""
    info = voces_qwen()[voz]
    if "wav" in info:   # una voz propia: su audio vive en la bóveda, no con el modelo
        return Path(info["wav"]), Path(info["txt"])
    nombre = info["referencia"]
    return q / "voces" / f"{nombre}.wav", q / "voces" / f"{nombre}.txt"


def todas_las_voces() -> dict:
    """Piper, Kokoro y Qwen3 juntas, para listarlas y validar el nombre."""
    return {**VOCES, **VOCES_KOKORO, **voces_qwen()}


# Solo se descarga de los servidores oficiales de Piper y de los archivos de kokoro-onnx.
_PERMITIDOS = (
    "https://github.com/rhasspy/piper/",
    "https://huggingface.co/rhasspy/piper-voices/",
    KOKORO_BASE,
)

# Lo que la voz pide de disco (mínimo).
ESPACIO_MIN_GB = 2   # Piper ~0,2 GB + Kokoro ~0,9 GB (modelo y su entorno)


def _sha256_archivo(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, "rb") as f:
        for bloque in iter(lambda: f.read(65536), b""):
            h.update(bloque)
    return h.hexdigest()


def descargar(url, sha256, destino, cliente=None):
    """Baja `url` a `destino` comprobando su SHA-256; si no coincide, no deja ni el archivo ni el .part."""
    url = str(url)
    if not url.startswith(_PERMITIDOS):
        raise ValueError("solo descargo de los servidores oficiales de Piper")
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_name(destino.name + ".part")
    propio = cliente is None
    if propio:
        cliente = httpx.Client(timeout=60, follow_redirects=True)
    h = hashlib.sha256()
    try:
        with cliente.stream("GET", url) as respuesta:
            respuesta.raise_for_status()
            with temporal.open("wb") as f:
                for bloque in respuesta.iter_bytes():
                    h.update(bloque)
                    f.write(bloque)
    finally:
        if propio:
            cliente.close()
    if h.hexdigest() != sha256:
        temporal.unlink(missing_ok=True)
        raise RuntimeError("La descarga no coincide con la huella esperada")
    temporal.replace(destino)
    return destino


def extraer_zip(zip_ruta, carpeta):
    """Descomprime sin zip-slip (todo queda dentro de `carpeta`) y sin enlaces simbólicos."""
    base = Path(carpeta).resolve()
    base.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(str(zip_ruta)) as z:
        for info in z.infolist():
            destino = (base / info.filename).resolve()
            try:
                destino.relative_to(base)
            except ValueError:
                raise ValueError(f"ruta insegura en el .zip: {info.filename}") from None
            modo = (info.external_attr >> 16) & 0o170000
            if modo == 0o120000:  # enlace simbólico
                raise ValueError(f"enlace en el .zip: {info.filename}")
            if info.is_dir():
                destino.mkdir(parents=True, exist_ok=True)
                continue
            destino.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as origen, destino.open("wb") as salida:
                shutil.copyfileobj(origen, salida)
    return base


def carpeta() -> Path | None:
    """La carpeta de Piper guardada, si todavía existe en este disco; si no, None."""
    datos = leer_paquetes().get("voz")
    ruta = datos.get("carpeta") if isinstance(datos, dict) else None
    if not ruta:
        return None
    base = Path(str(ruta))
    return base if base.is_dir() else None


def _voz_archivos(base: Path, voz: str) -> tuple[Path, Path]:
    """Las rutas del .onnx y su .json de una voz, dentro de `<base>\\voces`."""
    info = VOCES[voz]
    nombre = info["onnx"][0].rsplit("/", 1)[-1]
    return base / "voces" / nombre, base / "voces" / (nombre + ".json")


def _kokoro(base: Path | None) -> dict:
    """Qué hay de Kokoro dentro de <carpeta>/kokoro: su Python, el script y los dos archivos del modelo."""
    if not base:
        return {"instalado": False}
    k = base / "kokoro"
    python = k / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    listo = python.is_file() and (k / "hablar_kokoro.py").is_file() and all((k / n).is_file() for n in KOKORO_ARCHIVOS)
    return {"instalado": listo, "carpeta": str(k), "python": str(python) if listo else None}


def _qwen(base: Path | None) -> dict:
    """Qué hay de Qwen3 dentro de <carpeta>/qwen3: su Python, el script, el modelo y la voz de referencia."""
    if not base:
        return {"instalado": False}
    q = base / "qwen3"
    python = q / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    listo = (python.is_file() and (q / "hablar_qwen.py").is_file() and (q / "modelo" / "config.json").is_file()
             and (q / "voces" / "lola.wav").is_file() and (q / "voces" / "lola.txt").is_file())
    return {"instalado": listo, "carpeta": str(q), "python": str(python) if listo else None}


def memoria_video_libre_gb(correr=subprocess.run) -> float | None:
    """La memoria libre de la tarjeta NVIDIA, en GB; None si no hay tarjeta o nvidia-smi no responde."""
    try:
        r = correr(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True,
                   text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return round(max(float(x) for x in r.stdout.split()) / 1024, 2) if r.returncode == 0 and r.stdout.strip() else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def estado() -> dict:
    """Qué hay de la voz local en este equipo (Piper, Kokoro y Qwen3). No ejecuta nada: solo mira archivos."""
    base = carpeta()
    piper = None
    voces = []
    kokoro = _kokoro(base)
    qwen = _qwen(base)
    if base:
        exe = base / "piper" / "piper.exe"
        piper = str(exe) if exe.is_file() else None
        for voz in VOCES:
            onnx, json_ = _voz_archivos(base, voz)
            if piper and onnx.is_file() and json_.is_file():
                voces.append(voz)
        if kokoro["instalado"]:
            voces += list(VOCES_KOKORO)
        if qwen["instalado"]:
            # Cada voz de Qwen3 cuenta solo si su voz de referencia está en la carpeta (el narrador se agregó después).
            voces += [v for v in voces_qwen() if all(r.is_file() for r in _referencia(Path(qwen["carpeta"]), v))]
    return {
        "instalado": bool(voces),
        "carpeta": str(base) if base else None,
        "piper": piper,
        "kokoro": kokoro,
        "qwen": qwen,
        "voces": voces,
        "por_omision": voz_por_omision(voces),
    }


def voz_por_omision(voces: list | None = None) -> str:
    """La de la config (voz_local.voz) si está; si no, Lola (Qwen3, la más natural) si está instalada; si no, Dora
    (Kokoro); si no, Claude (Piper). Si Lola no puede hablar porque la tarjeta está ocupada, hablar() usa Dora."""
    voces = estado()["voces"] if voces is None else voces
    pedida = str((CONFIG.get("voz_local") or {}).get("voz") or "")
    for voz in (pedida, "lola", "dora", "claude"):
        if voz and voz in voces:
            return voz
    return voces[0] if voces else "claude"


def _numero(valor, nombre: str, minimo: float, maximo: float) -> float:
    if isinstance(valor, bool):
        raise ValueError(f"{nombre} tiene que ser un número entre {minimo} y {maximo}: {valor!r}")
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        raise ValueError(f"{nombre} tiene que ser un número entre {minimo} y {maximo}: {valor!r}") from None
    if not minimo <= numero <= maximo:
        raise ValueError(f"{nombre} tiene que ser un número entre {minimo} y {maximo}: {valor!r}")
    return numero


def instalar(destino, voces=("claude", "ald"), avance=None, cliente=None) -> dict:
    """Instala Piper y las voces elegidas en la carpeta del dueño, con tiempo límite.

    Reusa la validación de audio_local.revisar_destino, pero exige al menos 1 GB libre. Si un
    archivo ya está con la huella correcta, no lo vuelve a bajar."""
    inicio = time.monotonic()
    try:
        info = revisar_destino(destino)
    except ValueError as error:
        return {"ok": False, "error": str(error)}
    if info["libre_gb"] < ESPACIO_MIN_GB:
        return {
            "ok": False,
            "error": (f"no hay espacio en {info['unidad'] or 'ese disco'}: quedan {info['libre_gb']} GB "
                      f"y la voz pide unos {ESPACIO_MIN_GB} GB"),
        }

    base = Path(info["destino"])
    base.mkdir(parents=True, exist_ok=True)

    def avisar(nombre):
        if avance:
            try:
                avance(nombre)
            except Exception:
                pass

    zip_destino = base / "piper.zip"
    avisar("descargar piper")
    if not (zip_destino.is_file() and _sha256_archivo(zip_destino) == PIPER_ZIP[1]):
        try:
            descargar(PIPER_ZIP[0], PIPER_ZIP[1], zip_destino, cliente)
        except (ValueError, RuntimeError, OSError) as error:
            return {"ok": False, "paso": "descargar piper", "error": str(error)}

    avisar("descomprimir")
    try:
        extraer_zip(zip_destino, base)
    except (ValueError, OSError, zipfile.BadZipFile) as error:
        return {"ok": False, "paso": "descomprimir", "error": str(error)}

    for voz in voces:
        if voz not in VOCES:
            return {"ok": False, "paso": f"voz {voz}", "error": f"no conozco la voz {voz}"}
        avisar(f"voz {voz}")
        info_voz = VOCES[voz]
        onnx_destino, json_destino = _voz_archivos(base, voz)
        onnx_destino.parent.mkdir(parents=True, exist_ok=True)
        for (url, huella), archivo in ((info_voz["onnx"], onnx_destino),
                                       (info_voz["json"], json_destino)):
            if archivo.is_file() and _sha256_archivo(archivo) == huella:
                continue
            try:
                descargar(url, huella, archivo, cliente)
            except (ValueError, RuntimeError, OSError) as error:
                return {"ok": False, "paso": f"voz {voz}", "error": str(error)}

    kokoro = instalar_kokoro(base, avisar, cliente)

    guardar_paquete("voz", {
        "carpeta": str(base),
        "instalado": datetime.now().astimezone().isoformat(timespec="seconds"),
        "voces": list(voces),
    })
    return {"ok": True, "carpeta": str(base), "segundos": round(time.monotonic() - inicio, 1),
            "kokoro": kokoro.get("ok", False), "kokoro_error": kokoro.get("error", "")}


def _uv() -> str | None:
    propio = Path.home() / ".local" / "bin" / ("uv.exe" if sys.platform == "win32" else "uv")
    return shutil.which("uv") or (str(propio) if propio.is_file() else None)


def instalar_kokoro(base, avisar=lambda nombre: None, cliente=None, correr=subprocess.run) -> dict:
    """Kokoro en <base>/kokoro: un entorno propio con uv (paquetes en versión fija, caché de uv en el mismo disco:
    nada a C:), el modelo comprobado por sha256 y el script que habla. Si algo falla, Piper sigue igual."""
    k = Path(base) / "kokoro"
    uv = _uv()
    if not uv:
        return {"ok": False, "error": "falta uv para instalar la voz natural (Kokoro); la voz Piper sí quedó"}
    k.mkdir(parents=True, exist_ok=True)
    # Python propio de uv (no el del equipo) y guardado junto a la voz: con el de Anaconda, onnxruntime se caía al
    # importarse (0xC0000005, 2026-11-29) por sus librerías de C++. Así sirve igual en cualquier equipo.
    env = {**__import__("os").environ, "UV_CACHE_DIR": str(Path(base) / "uv-cache"),
           "UV_PYTHON_INSTALL_DIR": str(Path(base) / "uv-python"),
           "UV_NATIVE_TLS": "1"}   # certificados de Windows (antivirus que inspecciona HTTPS, tablero #164)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    python = k / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    avisar("voz natural: entorno")
    for argv in ([uv, "venv", "-q", "-p", "3.12", "--python-preference", "only-managed", str(k / "venv")]
                 if not python.is_file() else [],
                 [uv, "pip", "install", "-q", "-p", str(python), *KOKORO_PAQUETES],
                 [str(python), "-c", "import onnxruntime"]):
        if not argv:
            continue
        try:
            r = correr(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900,
                       env=env, creationflags=flags)
        except (OSError, subprocess.TimeoutExpired) as error:
            return {"ok": False, "error": f"no se pudo preparar la voz natural: {error}"}
        if getattr(r, "returncode", 1) != 0:
            return {"ok": False, "error": ((r.stderr or r.stdout or "").strip() or "uv falló")[-400:]}
    for nombre, (url, huella) in KOKORO_ARCHIVOS.items():
        avisar(f"voz natural: {nombre}")
        archivo = k / nombre
        if archivo.is_file() and _sha256_archivo(archivo) == huella:
            continue
        try:
            descargar(url, huella, archivo, cliente)
        except (ValueError, RuntimeError, OSError) as error:
            return {"ok": False, "error": str(error)}
    (k / "hablar_kokoro.py").write_text(SCRIPT_KOKORO, encoding="utf-8")
    return {"ok": True, "carpeta": str(k)}


def instalar_qwen(base=None, avisar=lambda nombre: None, correr=subprocess.run) -> dict:
    """Lola (Qwen3-TTS) en <base>/qwen3, aparte de Piper y Kokoro porque pide ~6 GB y una tarjeta NVIDIA: un entorno
    propio con uv (Python de uv, caché en el mismo disco), torch con CUDA del índice de PyTorch, el modelo en una
    revisión fija y la voz de referencia de plantillas/voz. Nada va a C:. Si algo falla, las otras voces siguen igual."""
    import os
    base = Path(base) if base else carpeta()
    if not base:
        return {"ok": False, "error": "primero instala la voz (Piper y Kokoro): Lola va en la misma carpeta"}
    if memoria_video_libre_gb() is None:
        return {"ok": False, "error": "Lola necesita una tarjeta de video NVIDIA y este equipo no tiene una disponible"}
    uv = _uv()
    if not uv:
        return {"ok": False, "error": "falta uv para instalar Lola"}
    q = base / "qwen3"
    (q / "voces").mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "UV_CACHE_DIR": str(base / "uv-cache"), "UV_PYTHON_INSTALL_DIR": str(base / "uv-python"),
           "UV_HTTP_TIMEOUT": "300", "HF_HOME": str(q / "hf-cache"), "HF_HUB_DISABLE_XET": "1",
           "PYTHONIOENCODING": "utf-8",
           # Certificados de Windows también aquí (tablero #164): con un antivirus que inspecciona HTTPS (Kaspersky)
           # uv y huggingface_hub fallaban al azar con «self-signed certificate». Neutron ya lo hace en config.py;
           # este entorno es aparte. La descarga por xet se trababa con lo mismo: HTTPS normal.
           "UV_NATIVE_TLS": "1"}
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    python = q / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    descarga = ("import truststore; truststore.inject_into_ssl(); from huggingface_hub import snapshot_download; "
                f"snapshot_download({QWEN_MODELO!r}, revision={QWEN_REVISION!r}, local_dir={str(q / 'modelo')!r})")
    pasos = (
        ("entorno", [uv, "venv", "-q", "-p", "3.12", "--python-preference", "only-managed", str(q / "venv")]
         if not python.is_file() else None),
        ("paquetes", [uv, "pip", "install", "-q", "-p", str(python), *QWEN_PAQUETES]),
        ("tarjeta de video", [uv, "pip", "install", "-q", "-p", str(python), "--no-deps",
                              *[a for p in QWEN_TORCH for a in ("--reinstall-package", p)], *QWEN_TORCH,
                              "--index-url", QWEN_INDICE_TORCH]),
        ("comprobar", [str(python), "-c", "import torch, qwen_tts; assert torch.cuda.is_available(), 'sin CUDA'"]),
        ("modelo (~2,4 GB)", [str(python), "-c", descarga]),
    )
    for nombre, argv in pasos:
        if not argv:
            continue
        avisar(f"Lola: {nombre}")
        try:
            r = correr(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=3600,
                       env=env, creationflags=flags)
        except (OSError, subprocess.TimeoutExpired) as error:
            return {"ok": False, "error": f"no se pudo instalar Lola ({nombre}): {error}"}
        if getattr(r, "returncode", 1) != 0:
            return {"ok": False, "error": f"Lola ({nombre}): " + ((r.stderr or r.stdout or "").strip() or "falló")[-400:]}
    for archivo in ("lola.wav", "lola.txt", "CREDITOS.md"):
        shutil.copy2(RAIZ / "plantillas" / "voz" / archivo, q / "voces" / archivo)
    for archivo in ("narrador.wav", "narrador.txt"):   # el narrador, si la plantilla ya lo trae
        if (RAIZ / "plantillas" / "voz" / archivo).is_file():
            shutil.copy2(RAIZ / "plantillas" / "voz" / archivo, q / "voces" / archivo)
    (q / "hablar_qwen.py").write_text(SCRIPT_QWEN, encoding="utf-8")
    return {"ok": True, "carpeta": str(q)}


def argv_hablar(salida, voz=None, velocidad=1.0, silencio_s=0.3) -> list[str]:
    """El comando fijo de Piper o de Kokoro, ya validado. El texto NO va aquí: llega por stdin en hablar()."""
    voz = voz or voz_por_omision()
    if voz not in todas_las_voces():
        raise ValueError(f"no conozco la voz {voz!r}")
    info = estado()
    if not info["instalado"] or voz not in info["voces"]:
        raise RuntimeError("La voz local no está instalada: instálala desde el Estudio")
    velocidad = _numero(velocidad, "la velocidad", 0.5, 2.0)
    silencio = _numero(silencio_s, "el silencio", 0.0, 2.0)
    salida = str(salida)
    if not salida.lower().endswith(".wav"):
        raise ValueError(f"la voz tiene que terminar en .wav: {salida}")
    if _motor(voz) == "qwen":
        # Qwen3 no tiene control de velocidad: la velocidad pedida no cambia su ritmo (se dice en hablar()).
        q = Path(info["qwen"]["carpeta"])
        _script_qwen_al_dia(q)
        ref_wav, ref_txt = _referencia(q, voz)
        return [info["qwen"]["python"], str(q / "hablar_qwen.py"), "--modelo", str(q / "modelo"),
                "--referencia", str(ref_wav), "--referencia-texto", str(ref_txt),
                "--silencio", f"{silencio:g}", "--salida", salida]
    if _motor(voz) == "kokoro":
        k = info["kokoro"]
        return [k["python"], str(Path(k["carpeta"]) / "hablar_kokoro.py"), "--voz", VOCES_KOKORO[voz]["id"],
                "--velocidad", f"{velocidad:g}", "--silencio", f"{silencio:g}", "--salida", salida]
    onnx, json_ = _voz_archivos(Path(info["carpeta"]), voz)
    return [
        info["piper"],
        "--model", str(onnx),
        "--output_file", salida,
        "--length_scale", f"{1.0 / velocidad:.3f}",
        "--sentence_silence", f"{silencio:g}",
        "--config", str(_config_piper(json_)),
    ]


def _config_piper(json_: Path) -> Path:
    """El .json de la voz, legible por el piper.exe de 2023. Las voces hechas con Piper 1.5 (ald, 2026-12-13) traen
    diptongos de dos letras en phoneme_id_map («aɪ», «aʊ»…) y el piper.exe viejo se cae al cargar con «"aɪ" is not a
    single codepoint», con cualquier frase. Su espeak nunca produce esos diptongos juntos (manda «a» y «ɪ» por
    separado), así que basta quitarlos: se deja una copia «.compat.json» al lado y el original queda intacto (su huella
    sha256 sigue valiendo para instalar). Si el .json no tiene esas entradas, se usa tal cual."""
    import json as _json
    try:
        datos = _json.loads(json_.read_text(encoding="utf-8"))
        mapa = datos.get("phoneme_id_map")
    except (OSError, ValueError, AttributeError):
        return json_
    if not isinstance(mapa, dict) or all(len(k) == 1 for k in mapa):
        return json_
    datos["phoneme_id_map"] = {k: v for k, v in mapa.items() if len(k) == 1}
    compat = json_.with_name(json_.name[:-len(".json")] + ".compat.json")
    texto = _json.dumps(datos, ensure_ascii=False, indent=1)
    try:
        if not compat.is_file() or compat.read_text(encoding="utf-8") != texto:
            compat.write_text(texto, encoding="utf-8")
    except OSError:
        return json_
    return compat


def _argv_tratamiento(crudo: Path, salida: Path, filtro: str, credito: str = "") -> list[str]:
    """El argv fijo de ffmpeg que pasa el audio crudo por el tratamiento de la voz: estéreo, 48 kHz, .wav."""
    from . import ffmpeg as _ffmpeg
    return [_ffmpeg.exe(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(crudo), "-af", filtro,
            "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le",
            *(["-metadata", f"comment={credito}"] if credito else []), str(salida)]


def _tratar(crudo: Path, salida: Path, filtro: str, correr=subprocess.run, credito: str = "") -> str:
    """Aplica el tratamiento y borra el crudo; con `credito`, lo anota en el .wav y en su ficha. Devuelve el error ("" si salió bien)."""
    try:
        r = correr(_argv_tratamiento(crudo, salida, filtro, credito), capture_output=True, text=True, encoding="utf-8",
                   errors="replace", timeout=300,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0)
    except (OSError, subprocess.TimeoutExpired) as error:
        return f"no se pudo aplicar el tratamiento de la voz (ffmpeg): {error}"
    if getattr(r, "returncode", 1) != 0 or not salida.is_file():
        return "tratamiento de la voz (ffmpeg): " + ((getattr(r, "stderr", "") or "").strip() or "falló")[-400:]
    crudo.unlink(missing_ok=True)
    if credito:
        import json as _json
        salida.with_name(salida.name + ".json").write_text(_json.dumps(
            {"titulo": salida.stem.replace("-", " ").replace("_", " "), "descripcion": credito,
             "herramienta": "voz_local"}, ensure_ascii=False, indent=2), encoding="utf-8")
    return ""


def _crudo(salida: Path) -> Path:
    return salida.with_name(salida.stem + ".crudo.wav")


def _duracion_wav(ruta: Path) -> float:
    try:
        with wave.open(str(ruta), "rb") as w:
            return round(w.getnframes() / float(w.getframerate()), 3)
    except (wave.Error, OSError, ValueError, EOFError):
        return 0.0


def hablar(texto, salida, voz=None, velocidad=1.0, silencio_s=0.3, correr=subprocess.run) -> dict:
    """Narra un texto con Piper, Kokoro o Qwen3: el texto entra por stdin (utf-8) y se espera el .wav de salida. El
    texto va entero, sin partirlo. Las voces con tratamiento (el narrador) pasan después por ffmpeg."""
    resultado = {"ok": False, "salida": str(salida), "duracion_s": 0.0, "segundos": 0.0, "error": ""}
    texto = str(texto or "")
    # Piper corre con cwd en su carpeta: una ruta relativa iría a parar allá (y si esa carpeta no existe, Piper
    # termina con código 0 sin escribir nada). Siempre absoluta (2026-11-20).
    salida = Path(str(salida)).resolve()
    resultado["salida"] = str(salida)
    if not 1 <= len(texto) <= 5000:
        resultado["error"] = "el texto tiene que tener entre 1 y 5000 caracteres"
        return resultado
    try:
        info = estado()
        voz = voz or voz_por_omision(info["voces"])
        # El tratamiento es de la voz pedida: si el narrador cae en Kokoro Santa, Santa pasa por el mismo.
        propias = voces_qwen()
        tratamiento = propias.get(voz, {}).get("tratamiento")
        credito = propias.get(voz, {}).get("credito", "")
        if _motor(voz) == "qwen":
            pedida = voz
            nombre = pedida.capitalize()
            libre = memoria_video_libre_gb()
            respaldo = next((v for v in propias[voz]["respaldo"] if v in info["voces"]), None)
            if credito and (libre is None or libre < QWEN_MEMORIA_GB):
                resultado["error"] = (f"Tu voz necesita {QWEN_MEMORIA_GB:g} GB libres en la tarjeta de video y hay "
                                      f"{'0' if libre is None else f'{libre:g}'}. Cierra lo que la esté usando y "
                                      "vuelve a intentar: no la cambio por otra voz.")
                return resultado
            if (libre is None or libre < QWEN_MEMORIA_GB) and respaldo:
                # La tarjeta está ocupada (o no hay): la narración sale igual, con la voz rápida, y se dice.
                resultado["aviso"] = (f"La tarjeta de video no tiene {QWEN_MEMORIA_GB:g} GB libres "
                                      f"({'sin tarjeta' if libre is None else f'{libre:g} GB'}): habló "
                                      f"{todas_las_voces()[respaldo]['nombre']} en vez de {nombre}"
                                      f"{' (con el mismo tratamiento)' if tratamiento else ''}.")
                voz = respaldo
                if "velocidad_respaldo" in propias[pedida]:
                    velocidad = max(0.5, _numero(velocidad, "la velocidad", 0.5, 2.0)
                                    * propias[pedida]["velocidad_respaldo"])
            elif velocidad != 1.0:
                resultado["aviso"] = f"{nombre} (Qwen3) no cambia de velocidad: habló a su ritmo natural."
        resultado["voz"] = voz
        # Con tratamiento, la voz escribe un .wav crudo al lado y ffmpeg deja el final en `salida`.
        argv = argv_hablar(_crudo(salida) if tratamiento else salida, voz, velocidad, silencio_s)
    except (ValueError, RuntimeError) as error:
        resultado["error"] = str(error)
        return resultado

    salida_path = Path(str(salida))
    salida_path.parent.mkdir(parents=True, exist_ok=True)
    opciones = {
        "input": texto,
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": 900 if _motor(voz) == "qwen" else 300,   # Qwen3 carga su modelo en cada llamada (~20 s) y va lento
    }
    if _motor(voz) == "qwen":
        opciones["cwd"] = info["qwen"]["carpeta"]
    elif _motor(voz) == "kokoro":
        opciones["cwd"] = info["kokoro"]["carpeta"]
    elif info.get("piper"):
        opciones["cwd"] = str(Path(info["piper"]).parent)  # la carpeta de piper.exe
    if sys.platform == "win32":
        opciones["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    inicio = time.monotonic()
    try:
        proceso = correr(argv, **opciones)
    except subprocess.TimeoutExpired:
        resultado["segundos"] = round(time.monotonic() - inicio, 1)
        resultado["error"] = f"se pasó del tiempo ({opciones['timeout']} s)"
        return resultado
    except OSError as error:
        resultado["segundos"] = round(time.monotonic() - inicio, 1)
        resultado["error"] = str(error)
        return resultado
    codigo = getattr(proceso, "returncode", None)
    if codigo != 0:
        resultado["segundos"] = round(time.monotonic() - inicio, 1)
        texto_salida = f"{getattr(proceso, 'stdout', '') or ''}{getattr(proceso, 'stderr', '') or ''}".strip()
        resultado["error"] = (texto_salida or f"código {codigo}")[-800:]
        return resultado
    if tratamiento:
        error = _tratar(_crudo(salida_path), salida_path, tratamiento, correr, credito)
        if error:
            resultado["segundos"] = round(time.monotonic() - inicio, 1)
            resultado["error"] = error
            return resultado
    resultado["segundos"] = round(time.monotonic() - inicio, 1)
    resultado["duracion_s"] = _duracion_wav(salida_path)
    resultado["ok"] = salida_path.is_file()
    if credito:
        resultado["credito"] = credito
    return resultado


def _script_qwen_al_dia(q: Path) -> None:
    """El script de Lola de esta versión de Neutron: una instalación anterior lo tenía sin lote. Solo se reescribe si
    cambió (es texto de Neutron, no de terceros)."""
    script = q / "hablar_qwen.py"
    try:
        if script.read_text(encoding="utf-8") != SCRIPT_QWEN:
            script.write_text(SCRIPT_QWEN, encoding="utf-8")
    except OSError:
        pass


def _lote_qwen(pedidos: list[dict], info: dict, silencio_s: float, correr=subprocess.run, voz="lola") -> bool:
    """Qwen3 en lote: un solo proceso y el modelo cargado UNA vez para todos los trozos (cada carga son ~20 s). True si
    todos los archivos quedaron; si no, narrar() sigue trozo por trozo como siempre. Cada trozo va entero: el narrador
    no se parte en «...» (mata la entonación)."""
    q = Path(info["qwen"]["carpeta"])
    _script_qwen_al_dia(q)
    ref_wav, ref_txt = _referencia(q, voz)
    argv = [info["qwen"]["python"], str(q / "hablar_qwen.py"), "--modelo", str(q / "modelo"),
            "--referencia", str(ref_wav), "--referencia-texto", str(ref_txt),
            "--silencio", f"{_numero(silencio_s, 'el silencio', 0.0, 2.0):g}", "--lote"]
    import json as _json
    try:
        r = correr(argv, input=_json.dumps(pedidos, ensure_ascii=False), capture_output=True, text=True,
                   encoding="utf-8", errors="replace", timeout=300 + 120 * len(pedidos), cwd=str(q),
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return getattr(r, "returncode", 1) == 0 and all(Path(p["salida"]).is_file() for p in pedidos)


def narrar(trozos, carpeta_salida, voz=None, velocidad=1.0, pausa_s=0.35, correr=subprocess.run) -> dict:
    """Narra cada trozo en su propio .wav y arma la línea de tiempo acumulando duración + pausa. Con Lola y la tarjeta
    libre, todos los trozos van en un solo lote (el modelo se carga una vez)."""
    carpeta_salida = Path(carpeta_salida)
    carpeta_salida.mkdir(parents=True, exist_ok=True)
    resultado = []
    t = 0.0
    hechos: set[str] = set()
    info = estado()
    elegida = voz or voz_por_omision(info["voces"])
    if _motor(elegida) == "qwen" and len(trozos) > 1 and elegida in info["voces"]:
        libre = memoria_video_libre_gb()
        if libre is not None and libre >= QWEN_MEMORIA_GB:
            datos_voz = voces_qwen()[elegida]
            tratamiento, credito = datos_voz.get("tratamiento"), datos_voz.get("credito", "")
            finales = {str(tr["id"]): (carpeta_salida / f"voz_{tr['id']}.wav").resolve() for tr in trozos}
            pedidos = [{"texto": str(tr.get("texto") or ""),
                        "salida": str(_crudo(finales[str(tr["id"])]) if tratamiento else finales[str(tr["id"])])}
                       for tr in trozos if 1 <= len(str(tr.get("texto") or "")) <= 5000]
            if len(pedidos) == len(trozos) and _lote_qwen(pedidos, info, 0.3, correr, elegida):
                if tratamiento:
                    hechos = {str(f) for f in finales.values() if not _tratar(_crudo(f), f, tratamiento, correr, credito)}
                else:
                    hechos = {p["salida"] for p in pedidos}
    for trozo in trozos:
        tid = str(trozo["id"])
        texto = str(trozo.get("texto") or "")
        salida = carpeta_salida / f"voz_{tid}.wav"
        if str(salida.resolve()) in hechos:
            res = {"ok": True, "duracion_s": _duracion_wav(salida), "error": ""}
        else:
            res = hablar(texto, salida, voz, velocidad, correr=correr)
        if not res["ok"]:
            return {
                "ok": False,
                "trozos": resultado,
                "total_s": round(t, 3),
                "error": f"trozo {tid}: {res['error'] or 'no se pudo generar'}",
            }
        fin = t + res["duracion_s"]
        resultado.append({
            "id": tid, "texto": texto, "archivo": str(salida),
            "inicio": round(t, 3), "fin": round(fin, 3),
        })
        t = fin + pausa_s
    total = resultado[-1]["fin"] if resultado else 0.0
    return {"ok": True, "trozos": resultado, "total_s": round(total, 3)}


def unir_voz(trozos, salida, pausa_s=0.35) -> list[str]:
    """El argv fijo de ffmpeg que coloca cada trozo en su «inicio» (adelay por trozo + amix)."""
    trozos = list(trozos)
    if not trozos:
        raise ValueError("no hay trozos para unir")
    salida = str(salida)
    if not salida.lower().endswith(".wav"):
        raise ValueError(f"el audio unido tiene que terminar en .wav: {salida}")
    from . import ffmpeg as _ffmpeg
    argv = [_ffmpeg.exe(), "-y"]
    for trozo in trozos:
        argv += ["-i", str(trozo["archivo"])]
    partes = []
    for i, trozo in enumerate(trozos):
        milisegundos = int(round(float(trozo["inicio"]) * 1000))
        partes.append(f"[{i}:a]adelay={milisegundos}:all=1[a{i}]")
    entradas = "".join(f"[a{i}]" for i in range(len(trozos)))
    partes.append(f"{entradas}amix=inputs={len(trozos)}:normalize=0[out]")
    argv += ["-filter_complex", ";".join(partes), "-map", "[out]", salida]
    return argv


def _lineas(texto: str, max_caracteres: int) -> list[str]:
    """Parte un texto en líneas de hasta `max_caracteres` sin cortar palabras."""
    lineas = []
    actual = ""
    for palabra in texto.split():
        while len(palabra) > max_caracteres:
            if actual:
                lineas.append(actual)
                actual = ""
            lineas.append(palabra[:max_caracteres])
            palabra = palabra[max_caracteres:]
        candidato = (actual + " " + palabra) if actual else palabra
        if len(candidato) <= max_caracteres:
            actual = candidato
        else:
            lineas.append(actual)
            actual = palabra
    if actual:
        lineas.append(actual)
    return lineas


def _tiempo(segundos: float) -> str:
    total_ms = int(round(segundos * 1000))
    horas, resto = divmod(total_ms, 3600000)
    minutos, resto = divmod(resto, 60000)
    segundos, milis = divmod(resto, 1000)
    return f"{horas:02d}:{minutos:02d}:{segundos:02d},{milis:03d}"


def srt(trozos, max_caracteres=42) -> str:
    """Subtítulos .srt: cada trozo en bloques de ≤2 líneas de ≤`max_caracteres`, tiempo repartido
    en proporción a los caracteres."""
    if isinstance(max_caracteres, bool) or not isinstance(max_caracteres, int) or max_caracteres < 1:
        raise ValueError("max_caracteres tiene que ser un entero positivo")
    bloques_srt = []
    numero = 0
    for trozo in trozos:
        texto = str(trozo.get("texto") or "").strip()
        if not texto:
            continue
        inicio = float(trozo.get("inicio", 0.0))
        fin = float(trozo.get("fin", inicio))
        lineas = _lineas(texto, max_caracteres)
        if not lineas:
            continue
        bloques = [lineas[i:i + 2] for i in range(0, len(lineas), 2)]
        total_chars = sum(len(l) for l in lineas)
        duracion = max(fin - inicio, 0.0)
        acumulado = 0.0
        for bloque in bloques:
            chars = sum(len(l) for l in bloque)
            desde = inicio + duracion * (acumulado / total_chars)
            acumulado += chars
            hasta = inicio + duracion * (acumulado / total_chars)
            numero += 1
            bloques_srt.append(f"{numero}\n{_tiempo(desde)} --> {_tiempo(hasta)}\n" + "\n".join(bloque))
    return "\n\n".join(bloques_srt)
