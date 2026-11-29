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
from .config import CONFIG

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


def _motor(voz: str) -> str:
    return "kokoro" if voz in VOCES_KOKORO else "piper"


def todas_las_voces() -> dict:
    """Piper y Kokoro juntas, para listarlas y validar el nombre."""
    return {**VOCES, **VOCES_KOKORO}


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


def estado() -> dict:
    """Qué hay de la voz local en este equipo (Piper y Kokoro). No ejecuta nada: solo mira archivos."""
    base = carpeta()
    piper = None
    voces = []
    kokoro = _kokoro(base)
    if base:
        exe = base / "piper" / "piper.exe"
        piper = str(exe) if exe.is_file() else None
        for voz in VOCES:
            onnx, json_ = _voz_archivos(base, voz)
            if piper and onnx.is_file() and json_.is_file():
                voces.append(voz)
        if kokoro["instalado"]:
            voces += list(VOCES_KOKORO)
    return {
        "instalado": bool(voces),
        "carpeta": str(base) if base else None,
        "piper": piper,
        "kokoro": kokoro,
        "voces": voces,
        "por_omision": voz_por_omision(voces),
    }


def voz_por_omision(voces: list | None = None) -> str:
    """La de la config (voz_local.voz) si está; si no, Dora (Kokoro) si está instalada; si no, Claude (Piper)."""
    voces = estado()["voces"] if voces is None else voces
    pedida = str((CONFIG.get("voz_local") or {}).get("voz") or "")
    for voz in (pedida, "dora", "claude"):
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
           "UV_PYTHON_INSTALL_DIR": str(Path(base) / "uv-python")}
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
    if _motor(voz) == "kokoro":
        k = info["kokoro"]
        return [k["python"], str(Path(k["carpeta"]) / "hablar_kokoro.py"), "--voz", VOCES_KOKORO[voz]["id"],
                "--velocidad", f"{velocidad:g}", "--silencio", f"{silencio:g}", "--salida", salida]
    onnx, _ = _voz_archivos(Path(info["carpeta"]), voz)
    return [
        info["piper"],
        "--model", str(onnx),
        "--output_file", salida,
        "--length_scale", f"{1.0 / velocidad:.3f}",
        "--sentence_silence", f"{silencio:g}",
    ]


def _duracion_wav(ruta: Path) -> float:
    try:
        with wave.open(str(ruta), "rb") as w:
            return round(w.getnframes() / float(w.getframerate()), 3)
    except (wave.Error, OSError, ValueError, EOFError):
        return 0.0


def hablar(texto, salida, voz=None, velocidad=1.0, silencio_s=0.3, correr=subprocess.run) -> dict:
    """Narra un texto con Piper o Kokoro: el texto entra por stdin (utf-8) y se espera el .wav de salida."""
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
        argv = argv_hablar(salida, voz, velocidad, silencio_s)
        info = estado()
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
        "timeout": 300,
    }
    if _motor(voz or voz_por_omision(info["voces"])) == "kokoro":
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
        resultado["error"] = "se pasó del tiempo (300 s)"
        return resultado
    except OSError as error:
        resultado["segundos"] = round(time.monotonic() - inicio, 1)
        resultado["error"] = str(error)
        return resultado
    resultado["segundos"] = round(time.monotonic() - inicio, 1)

    codigo = getattr(proceso, "returncode", None)
    if codigo != 0:
        texto_salida = f"{getattr(proceso, 'stdout', '') or ''}{getattr(proceso, 'stderr', '') or ''}".strip()
        resultado["error"] = (texto_salida or f"código {codigo}")[-800:]
        return resultado
    resultado["duracion_s"] = _duracion_wav(salida_path)
    resultado["ok"] = salida_path.is_file()
    return resultado


def narrar(trozos, carpeta_salida, voz=None, velocidad=1.0, pausa_s=0.35, correr=subprocess.run) -> dict:
    """Narra cada trozo en su propio .wav y arma la línea de tiempo acumulando duración + pausa."""
    carpeta_salida = Path(carpeta_salida)
    carpeta_salida.mkdir(parents=True, exist_ok=True)
    resultado = []
    t = 0.0
    for trozo in trozos:
        tid = str(trozo["id"])
        texto = str(trozo.get("texto") or "")
        salida = carpeta_salida / f"voz_{tid}.wav"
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
