"""Voces propias: clonar una voz con el permiso de su dueño (2026-12-22, tablero #179).

Qwen3-TTS (puente/voz_local.py) habla imitando un audio corto y su texto exacto. Aquí se agregan, listan y borran esas
voces de referencia. Todo es local: el audio no sale del equipo.

Reglas, que el código exige y no solo recomienda:
- La agrega una persona desde el Estudio, declarando de quién es la voz y con qué permiso. El MCP solo la usa.
- Grabarla en el Estudio leyendo FRASE deja la autorización dicha con la propia voz.
- Se guarda en la bóveda (datos/voz/referencias), que no va a git, ni a la copia pública, ni a OneDrive.
- Lo que se genera lleva anotado que es una voz sintética (metadatos del .wav y ficha al lado).
- Se borra cuando la persona lo pida, con su audio.
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import wave
from array import array
from datetime import datetime
from pathlib import Path

from .config import DATOS

CARPETA = DATOS / "voz" / "referencias"
PREFIJO = "ref-"
FRASE = ("Hola. Autorizo que Neutron use mi voz para narrar mis videos y explicaciones. Hoy quiero contar una historia "
         "con calma: cada idea tiene su pausa, su fuerza y su intención. ¿Se escucha bien? ¡Perfecto, empecemos!")
PERMISOS = {
    "propia": "Es mi voz",
    "autorizada": "Es de otra persona y tengo su permiso",
    "licencia": "Tiene una licencia abierta que permite imitarla",
}
MIN_S, MAX_S = 5.0, 30.0
MAX_BYTES = 25 * 1024 * 1024
_ID = re.compile(r"^ref-[a-z0-9]+(?:-[a-z0-9]+)*$")
# Mono a 24 kHz (lo que espera Qwen3), sin silencio al principio ni al final y a un volumen parejo.
_LIMPIAR = ("highpass=f=60,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,areverse,"
            "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.2,areverse,loudnorm=I=-20:TP=-2")


def _id(nombre: str) -> str:
    plano = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    return PREFIJO + re.sub(r"[^a-z0-9]+", "-", plano).strip("-")[:32].strip("-")


def listar() -> dict[str, dict]:
    """{id: ficha} de las voces completas (audio, texto y ficha). Una carpeta dañada se ignora."""
    voces = {}
    if not CARPETA.is_dir():
        return voces
    for c in sorted(CARPETA.iterdir()):
        wav, txt = c / "voz.wav", c / "voz.txt"
        if not (_ID.match(c.name) and wav.is_file() and txt.is_file()):
            continue
        try:
            ficha = json.loads((c / "ficha.json").read_text(encoding="utf-8"))
            nombre, permiso = str(ficha["nombre"]), str(ficha["permiso"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if permiso in PERMISOS:
            voces[c.name] = {**ficha, "nombre": nombre, "wav": str(wav), "txt": str(txt)}
    return voces


def como_voces() -> dict[str, dict]:
    """Las voces propias con la forma de voz_local.VOCES_QWEN. Sin respaldo: si la tarjeta está ocupada se dice, no se
    cambia por otra voz."""
    return {vid: {"nombre": f"{f['nombre']} (voz propia, sintética)", "licencia": PERMISOS[f["permiso"]],
                  "motor": "qwen", "wav": f["wav"], "txt": f["txt"], "respaldo": (),
                  "tratamiento": "loudnorm=I=-16:TP=-2", "credito": credito(f)}
            for vid, f in listar().items()}


def credito(ficha: dict) -> str:
    return f"Voz sintética hecha con IA, imitando la voz de {ficha.get('persona') or ficha['nombre']} con autorización."


def _medir(wav: Path) -> tuple[float, float, float]:
    """(segundos, pico 0-1, fracción de muestras saturadas) de un WAV PCM de 16 bits."""
    with wave.open(str(wav), "rb") as w:
        muestras = array("h", w.readframes(w.getnframes()))
        segundos = w.getnframes() / w.getframerate()
    if not muestras:
        return 0.0, 0.0, 0.0
    pico = max(max(muestras), -min(muestras)) / 32768
    return segundos, pico, sum(1 for m in muestras if abs(m) >= 32700) / len(muestras)


def _ffmpeg(origen: Path, destino: Path, filtro: str, correr) -> None:
    from . import ffmpeg
    argv = [ffmpeg.exe(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(origen), "-vn"]
    argv += (["-af", filtro] if filtro else []) + ["-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(destino)]
    try:
        r = correr(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError(f"FFmpeg no pudo leer el audio: {e}") from e
    if r.returncode != 0 or not destino.is_file():
        raise ValueError("No pude leer ese audio. Prueba con un .wav, .mp3 o .m4a.")


def agregar(nombre: str, audio: bytes, texto: str, permiso: str, persona: str = "", confirmo: bool = False,
            correr=subprocess.run) -> dict:
    """Guarda una voz de referencia y devuelve {"id", "nombre", "segundos"}. ValueError dice qué falta o qué corregir."""
    nombre, texto, persona = " ".join(nombre.split()), " ".join(texto.split()), " ".join(persona.split())
    if permiso not in PERMISOS:
        raise ValueError("Di de quién es la voz.")
    if confirmo is not True:
        raise ValueError("Falta confirmar el permiso para usar esta voz.")
    if permiso != "propia" and not persona:
        raise ValueError("Escribe de quién es la voz (o de dónde sale, si tiene licencia abierta).")
    if not 2 <= len(nombre) <= 40:
        raise ValueError("El nombre de la voz va de 2 a 40 letras.")
    if not 20 <= len(texto) <= 600:
        raise ValueError("Escribe exactamente lo que dice el audio (de 20 a 600 letras).")
    if not audio or len(audio) > MAX_BYTES:
        raise ValueError("El audio está vacío o pesa más de 25 MB.")
    vid = _id(nombre)
    if not _ID.match(vid):
        raise ValueError("El nombre tiene que llevar letras o números.")
    destino = CARPETA / vid
    if destino.exists():
        raise ValueError(f"Ya hay una voz «{nombre}». Usa otro nombre o borra la anterior.")
    with tempfile.TemporaryDirectory(prefix="neutron_voz_") as t:
        crudo, plano, limpio = Path(t) / "crudo", Path(t) / "plano.wav", Path(t) / "voz.wav"
        crudo.write_bytes(audio)
        _ffmpeg(crudo, plano, "", correr)
        _, pico, saturado = _medir(plano)   # antes de emparejar el volumen: después ya no se nota
        if pico < 0.02:
            raise ValueError("Casi no se oye: acércate al micrófono y graba otra vez.")
        if saturado > 0.002:
            raise ValueError("El audio está saturado (demasiado fuerte): aléjate un poco y graba otra vez.")
        _ffmpeg(plano, limpio, _LIMPIAR, correr)
        segundos = _medir(limpio)[0]
        if not MIN_S <= segundos <= MAX_S:
            raise ValueError(f"Hay {segundos:.0f} s de voz y se necesitan entre {MIN_S:.0f} y {MAX_S:.0f}; "
                             "lo mejor es de 10 a 20.")
        # Texto y audio que no se corresponden arruinan la imitación: al hablar salen unas 8 a 25 letras por segundo.
        if not 5 <= len(texto) / segundos <= 30:
            raise ValueError("El texto no parece ser el del audio: escribe exactamente lo que se dice, completo.")
        destino.mkdir(parents=True)
        try:
            shutil.copyfile(limpio, destino / "voz.wav")
            (destino / "voz.txt").write_text(texto, encoding="utf-8")
            (destino / "ficha.json").write_text(json.dumps(
                {"nombre": nombre, "permiso": permiso, "persona": persona, "segundos": round(segundos, 1),
                 "creada": datetime.now().astimezone().isoformat(timespec="seconds")},
                ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            shutil.rmtree(destino, ignore_errors=True)
            raise
    return {"id": vid, "nombre": nombre, "segundos": round(segundos, 1)}


def borrar(vid: str) -> bool:
    """Borra una voz propia y su audio. False si no existe."""
    destino = CARPETA / vid
    if not _ID.match(vid or "") or not destino.is_dir():
        return False
    shutil.rmtree(destino)
    return True
