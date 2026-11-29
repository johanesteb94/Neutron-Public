"""Música local: ACE-Step opcional, en la carpeta (y el disco) que elija el dueño.

ACE-Step se instala aparte, con uv, en una carpeta propia que Neutron recuerda SOLO en este equipo
(%LOCALAPPDATA%\\Neutron\\paquetes.json): esa ruta no puede viajar por OneDrive como equipo.yaml, porque
en el otro equipo no existe. Este módulo arma el argv fijo de cada orden, valida lo que llega de fuera
(textos, rutas y números) y corre con tiempo límite, igual que video_local con HVE.

La música la genera un runner que corre DENTRO del .venv de ACE-Step (puente/paquetes/acestep_runner.py):
así Neutron no gana dependencias (torch no entra en su .venv). Nada sale a la nube: al generar se
apaga la descarga del Hub (HF_HUB_OFFLINE=1).

Ningún modelo elige ejecutables: lo único que llega de fuera son textos, rutas y números, validados antes
de usarse. También pone música a un video con FFmpeg y abre el resultado en VLC (o en el programa por
defecto de Windows).
"""

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import ffmpeg as _ffmpeg
from .config import RAIZ

REPO = "https://github.com/ace-step/ACE-Step-1.5"
COMMIT = "ca1e85fe9430179831e6bc6be790c332190a3866"
ESPACIO_MIN_GB = 25
RUNNER = Path(__file__).parent / "paquetes" / "acestep_runner.py"

# Tiempo límite de cada paso de la instalación, por nombre de paso.
_TIEMPOS = {
    "descargar código": 900,
    "fijar versión": 900,
    "instalar dependencias": 3600,
    "descargar pesos": 7200,
}

# Lo único que `abrir` acepta: videos, audios e imágenes. Nunca .exe, .bat, .html...
_MEDIOS = {".mp4", ".mov", ".mkv", ".webm", ".wav", ".mp3", ".flac", ".m4a", ".ogg", ".gif", ".png"}

_AVISO_SISTEMA = "Está en el disco del sistema: ocupa unos 15–20 GB"


def archivo_local() -> Path:
    """Dónde vive lo de ESTE equipo: %LOCALAPPDATA%\\Neutron\\paquetes.json (o ~/.neutron sin LOCALAPPDATA)."""
    base = os.environ.get("LOCALAPPDATA")
    if base:
        return Path(base) / "Neutron" / "paquetes.json"
    return Path.home() / ".neutron" / "paquetes.json"


def leer_paquetes() -> dict:
    """Los paquetes recordados en este equipo; {} si el archivo no existe o está dañado."""
    try:
        datos = json.loads(archivo_local().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def guardar_paquete(nombre, datos) -> dict:
    """Apunta la ruta de un paquete para este equipo, con escritura atómica (.tmp y replace)."""
    archivo = archivo_local()
    paquetes = leer_paquetes()
    paquetes[str(nombre)] = datos
    archivo.parent.mkdir(parents=True, exist_ok=True)
    temporal = archivo.parent / (archivo.name + ".tmp")
    temporal.write_text(json.dumps(paquetes, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(archivo)
    return paquetes


def carpeta() -> Path | None:
    """La carpeta de ACE-Step guardada, si todavía existe en este disco; si no, None."""
    datos = leer_paquetes().get("audio")
    ruta = datos.get("carpeta") if isinstance(datos, dict) else None
    if not ruta:
        return None
    base = Path(str(ruta))
    return base if base.is_dir() else None


def reproductor() -> str | None:
    """VLC si está instalado (Program Files o el PATH); si no, None (se abre con el programa por defecto)."""
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(variable)
        if not base:
            continue
        exe = Path(base) / "VideoLAN" / "VLC" / "vlc.exe"
        if exe.is_file():
            return str(exe)
    return shutil.which("vlc")


def estado() -> dict:
    """Qué hay de ACE-Step, FFmpeg, uv y VLC en este equipo. No ejecuta nada: solo mira archivos y el PATH."""
    base = carpeta()
    python = None
    pesos = False
    if base:
        exe = base / ".venv" / "Scripts" / "python.exe"
        python = str(exe) if exe.is_file() else None
        pesos = (base / "checkpoints" / "acestep-v15-turbo").is_dir()
    return {
        "instalado": bool(python and pesos),
        "carpeta": str(base) if base else None,
        "python": python,
        "pesos": pesos,
        "ffmpeg": _ffmpeg.ruta(),
        "uv": shutil.which("uv"),
        "reproductor": reproductor(),
    }


def _absoluta(ruta) -> Path:
    """La ruta tal cual, sin preguntarle al disco si existe."""
    return Path(os.path.abspath(str(ruta)))


def _dentro(hijo: Path, padre: Path) -> bool:
    """Si `hijo` está dentro de `padre` (sin distinguir mayúsculas en Windows)."""
    h = os.path.normcase(str(hijo)).rstrip("\\/")
    p = os.path.normcase(str(padre)).rstrip("\\/")
    return h == p or h.startswith(p + os.sep)


def _libre_gb(base: Path) -> float:
    """Espacio libre de la unidad, mirando el ancestro que exista (la carpeta puede no existir todavía)."""
    actual = base
    while True:
        try:
            uso = shutil.disk_usage(str(actual))
            return round(uso.free / 1024**3, 1)
        except OSError:
            if actual.parent == actual:
                return 0.0
            actual = actual.parent


def _es_acestep(base: Path) -> bool:
    """Si la carpeta ya es una instalación de ACE-Step (pyproject.toml con «acestep»)."""
    pyproject = base / "pyproject.toml"
    try:
        return "acestep" in pyproject.read_text(encoding="utf-8", errors="replace").lower()
    except OSError:
        return False


def revisar_destino(destino) -> dict:
    """Valida la carpeta que eligió el dueño ANTES de instalar y dice cuánto espacio hay.

    Rechaza (ValueError, con mensaje en español) rutas relativas, carpetas dentro de Neutron (al
    actualizar se borrarían) y carpetas del sistema o con cosas de otro programa. Estar en C: no es
    error: es un aviso, y el dueño decide."""
    texto = str(destino or "").strip()
    if not texto:
        raise ValueError("elige una carpeta para instalar la música")
    if not Path(texto).is_absolute():
        raise ValueError(f"la carpeta tiene que ser una ruta completa, con la letra del disco: {texto}")
    ruta = _absoluta(texto)

    try:
        raiz = Path(RAIZ).resolve()
    except OSError:
        raiz = Path(RAIZ)
    if _dentro(ruta, raiz):
        raise ValueError("esa carpeta está dentro de Neutron: al actualizar se borraría. Elige otra, fuera de Neutron")

    protegidas = [os.environ.get(v) for v in ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)")]
    protegidas += ["C:\\Windows", "C:\\Program Files", "C:\\Program Files (x86)"]
    for protegida in protegidas:
        if protegida and _dentro(ruta, _absoluta(protegida)):
            raise ValueError(f"esa carpeta es del sistema ({protegida}): elige otra")

    if ruta.exists() and not ruta.is_dir():
        raise ValueError(f"ahí hay un archivo, no una carpeta: {ruta}")
    if ruta.is_dir():
        try:
            tiene_cosas = any(ruta.iterdir())
        except OSError:
            tiene_cosas = True
        if tiene_cosas and not _es_acestep(ruta):
            raise ValueError("esa carpeta ya tiene cosas de otro programa: elige una vacía o una ACE-Step ya instalada")

    unidad = ruta.drive or (ruta.anchor or "")
    libre = _libre_gb(ruta)
    sistema = os.environ.get("SystemRoot") or "C:\\Windows"
    aviso = ""
    disco_sistema = Path(sistema).drive
    if unidad and disco_sistema and os.path.normcase(unidad) == os.path.normcase(disco_sistema):
        aviso = _AVISO_SISTEMA
    return {
        "destino": str(ruta),
        "unidad": unidad,
        "libre_gb": libre,
        "alcanza": libre >= ESPACIO_MIN_GB,
        "aviso": aviso,
    }


def _commit_actual(destino) -> str | None:
    """El commit que ya tiene esa carpeta, si es un repositorio git; None si no lo es o git no responde."""
    base = Path(destino)
    if not (base / ".git").exists():
        return None
    opciones = {"capture_output": True, "text": True, "timeout": 60}
    if sys.platform == "win32":
        opciones["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proceso = subprocess.run(["git", "-C", str(base), "rev-parse", "HEAD"], **opciones)
    except (OSError, subprocess.SubprocessError):
        return None
    if getattr(proceso, "returncode", 1) != 0:
        return None
    return (getattr(proceso, "stdout", "") or "").strip() or None


def pasos_instalar(destino) -> list[tuple[str, list[str], dict]]:
    """Los pasos fijos de la instalación, en orden: (nombre, argv, env extra).

    Si la carpeta ya trae el commit exacto, se saltan los dos pasos de git: solo faltan dependencias y
    pesos. Los hooks de git se apagan (core.hooksPath=NUL) porque el repo es de fuera."""
    base = _absoluta(destino)
    entorno_uv = {
        "UV_CACHE_DIR": str(base / ".uv-cache"),
        "UV_PYTHON_INSTALL_DIR": str(base / ".uv-python"),
        "_cwd": str(base),
    }
    entorno_pesos = dict(entorno_uv)
    entorno_pesos["HF_HUB_DISABLE_TELEMETRY"] = "1"
    entorno_git = {"GIT_TERMINAL_PROMPT": "0"}

    pasos: list[tuple[str, list[str], dict]] = []
    if _commit_actual(base) != COMMIT:
        pasos.append((
            "descargar código",
            ["git", "-c", "core.symlinks=false", "clone", "--no-checkout", "--filter=blob:none",
             REPO, str(base)],
            entorno_git,
        ))
        pasos.append((
            "fijar versión",
            ["git", "-c", "core.symlinks=false", "-C", str(base), "-c", "core.hooksPath=NUL",
             "checkout", "--detach", COMMIT],
            entorno_git,
        ))
    pasos.append((
        "instalar dependencias",
        ["uv", "sync", "--no-dev", "--python", "3.11"],
        entorno_uv,
    ))
    pasos.append((
        "descargar pesos",
        ["uv", "run", "--no-sync", "acestep-download", "--model", "main", "--dir",
         str(base / "checkpoints")],
        entorno_pesos,
    ))
    return pasos


def instalar(destino, avance=None, correr=subprocess.run) -> dict:
    """Instala ACE-Step en la carpeta elegida: git, uv sync y los pesos, con tiempo límite.

    `correr` es quien lanza cada proceso (en las pruebas, uno falso que no toca la red). `avance` se
    llama con el nombre del paso antes de empezarlo, para que el panel diga por dónde va."""
    inicio = time.monotonic()
    try:
        info = revisar_destino(destino)
    except ValueError as error:
        return {"ok": False, "error": str(error)}
    if not info["alcanza"]:
        return {
            "ok": False,
            "error": (f"no hay espacio en {info['unidad'] or 'ese disco'}: quedan {info['libre_gb']} GB "
                      f"y la música pide unos {ESPACIO_MIN_GB} GB"),
        }

    base = Path(info["destino"])
    for nombre, argv, extra in pasos_instalar(base):
        if avance:
            try:
                avance(nombre)
            except Exception:
                pass  # un panel que falla no puede tumbar la instalación
        entorno = {**os.environ, **{k: v for k, v in extra.items() if not k.startswith("_")}}
        opciones = {
            "capture_output": True,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "timeout": _TIEMPOS.get(nombre, 900),
            "env": entorno,
        }
        if extra.get("_cwd"):
            opciones["cwd"] = extra["_cwd"]
        if sys.platform == "win32":
            opciones["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            proceso = correr(argv, **opciones)
        except subprocess.TimeoutExpired:
            return {"ok": False, "paso": nombre, "error": f"se pasó del tiempo ({_TIEMPOS.get(nombre, 900)} s)"}
        except OSError as error:
            return {"ok": False, "paso": nombre, "error": str(error)[-800:]}
        codigo = getattr(proceso, "returncode", None)
        if codigo != 0:
            texto = f"{getattr(proceso, 'stdout', '') or ''}{getattr(proceso, 'stderr', '') or ''}".strip()
            return {"ok": False, "paso": nombre, "error": (texto or f"código {codigo}")[-800:]}

    guardar_paquete("audio", {
        "carpeta": str(base),
        "instalado": datetime.now().astimezone().isoformat(timespec="seconds"),
        "commit": COMMIT,
    })
    return {"ok": True, "carpeta": str(base), "segundos": round(time.monotonic() - inicio, 1)}


def _entero(valor) -> bool:
    return isinstance(valor, int) and not isinstance(valor, bool)


def argv_musica(descripcion, salida, duracion=30, letra="", semilla=-1, bpm=0) -> list[str]:
    """El comando fijo que genera música con el runner dentro del .venv de ACE-Step, ya validado.

    La letra NO viaja en el argv (podría ser larga y llevar de todo): se escribe en
    `<salida>.letra.txt` y el argv solo lleva esa ruta."""
    descripcion = str(descripcion or "").strip()
    if not 1 <= len(descripcion) <= 500:
        raise ValueError("la descripción tiene que tener entre 1 y 500 caracteres")
    if any(ord(c) < 32 for c in descripcion):
        raise ValueError("la descripción no puede llevar saltos de línea ni caracteres de control")
    if not _entero(duracion) or not 5 <= duracion <= 180:
        raise ValueError(f"la duración tiene que ser un entero entre 5 y 180 segundos: {duracion!r}")
    if not _entero(semilla) or not -1 <= semilla <= 2**31 - 1:
        raise ValueError(f"la semilla tiene que ser un entero entre -1 y 2147483647: {semilla!r}")
    if not _entero(bpm) or not (bpm == 0 or 40 <= bpm <= 240):
        raise ValueError(f"el bpm tiene que ser 0 (libre) o un entero entre 40 y 240: {bpm!r}")
    letra = str(letra or "")
    if len(letra) > 4000:
        raise ValueError("la letra no puede pasar de 4000 caracteres")
    salida = str(salida)
    if not salida.lower().endswith((".wav", ".mp3")):
        raise ValueError(f"la música tiene que terminar en .wav o .mp3: {salida}")

    info = estado()
    if not info["instalado"] or not info["carpeta"]:
        raise RuntimeError(
            'La música local no está instalada: instálala desde el panel o con audio_local(accion="instalar")'
        )

    argv = [
        str(info["python"]),
        str(RUNNER),
        "--carpeta", info["carpeta"],
        "--descripcion", descripcion,
        "--duracion", str(duracion),
        "--salida", salida,
        "--semilla", str(semilla),
        "--bpm", str(bpm),
    ]
    if letra.strip():
        archivo_letra = Path(f"{salida}.letra.txt")
        archivo_letra.parent.mkdir(parents=True, exist_ok=True)
        archivo_letra.write_text(letra, encoding="utf-8")
        argv += ["--letra-archivo", str(archivo_letra)]
    return argv


def generar_musica(descripcion, salida, duracion=30, letra="", semilla=-1, bpm=0,
                   tiempo_max_s=1200, correr=subprocess.run) -> dict:
    """Genera música y devuelve cómo salió. El runner avisa al final con `NEUTRON_RESULTADO {json}`."""
    salida = str(salida)
    resultado = {"ok": False, "salida": salida, "segundos": 0.0, "log": "", "error": ""}
    try:
        argv = argv_musica(descripcion, salida, duracion, letra, semilla, bpm)
    except (ValueError, RuntimeError) as error:
        resultado["error"] = str(error)
        return resultado

    base = Path(estado()["carpeta"])
    Path(salida).parent.mkdir(parents=True, exist_ok=True)
    opciones = {
        "cwd": str(base),
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",  # ACE-Step escribe UTF-8; con cp1252 el lector de la salida se caía (2026-11-20)
        "timeout": tiempo_max_s,
        # Nada sale a internet al generar: los pesos ya están en disco.
        "env": {**os.environ,
                "ACESTEP_CHECKPOINTS_DIR": str(base / "checkpoints"),
                "HF_HUB_OFFLINE": "1"},
    }
    if sys.platform == "win32":
        opciones["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    inicio = time.monotonic()
    try:
        proceso = correr(argv, **opciones)
    except subprocess.TimeoutExpired:
        resultado["segundos"] = round(time.monotonic() - inicio, 1)
        resultado["error"] = f"se pasó del tiempo ({tiempo_max_s} s)"
        return resultado
    except OSError as error:
        resultado["segundos"] = round(time.monotonic() - inicio, 1)
        resultado["error"] = str(error)
        return resultado
    resultado["segundos"] = round(time.monotonic() - inicio, 1)

    texto = f"{getattr(proceso, 'stdout', '') or ''}{getattr(proceso, 'stderr', '') or ''}"
    resultado["log"] = texto[-2000:]
    codigo = getattr(proceso, "returncode", None)

    datos = {}
    for linea in reversed(texto.splitlines()):
        limpia = linea.strip()
        if limpia.startswith("NEUTRON_RESULTADO"):
            try:
                datos = json.loads(limpia[len("NEUTRON_RESULTADO"):].strip())
            except ValueError:
                datos = {}
            break

    if datos:
        resultado["ok"] = bool(datos.get("ok"))
        resultado["salida"] = str(datos.get("salida") or salida)
        if datos.get("error"):
            resultado["error"] = str(datos["error"])
    else:
        resultado["ok"] = codigo == 0 and Path(salida).is_file()
        resultado["error"] = "" if resultado["ok"] else f"no avisó cómo salió (código {codigo})"
    return resultado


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


def argv_mezclar(video, audio, salida, volumen=1.0, fundido_s=2.0, duracion_video=None) -> list[str]:
    """El comando fijo que le pone la música a un video con FFmpeg, sin recodificar el video.

    El fundido de entrada es fijo (0.5 s). El de salida necesita saber cuánto dura el video: solo se
    añade si llega `duracion_video` (> 0)."""
    video, audio, salida = str(video), str(audio), str(salida)
    if not video.lower().endswith((".mp4", ".mov", ".mkv")):
        raise ValueError(f"el video tiene que terminar en .mp4, .mov o .mkv: {video}")
    if not Path(video).is_file():
        raise ValueError(f"no existe el video: {video}")
    if not audio.lower().endswith((".wav", ".mp3", ".flac", ".m4a")):
        raise ValueError(f"la música tiene que terminar en .wav, .mp3, .flac o .m4a: {audio}")
    if not Path(audio).is_file():
        raise ValueError(f"no existe la música: {audio}")
    if not salida.lower().endswith(".mp4"):
        raise ValueError(f"el video final tiene que terminar en .mp4: {salida}")
    volumen = _numero(volumen, "el volumen", 0.0, 2.0)
    fundido = _numero(fundido_s, "el fundido", 0.0, 10.0)

    filtro = f"volume={volumen:g},afade=t=in:d=0.5"
    if fundido > 0 and duracion_video is not None:
        duracion = _numero(duracion_video, "la duración del video", 0.001, 86400.0)
        desde = duracion - fundido
        if desde <= 0:
            raise ValueError("el fundido de salida no puede durar más que el video")
        filtro += f",afade=t=out:st={desde:g}:d={fundido:g}"

    return [
        _ffmpeg.exe(), "-y",
        "-i", video,
        "-i", audio,
        "-map", "0:v",
        "-map", "1:a",
        "-c:v", "copy",
        "-c:a", "aac",
        "-b:a", "192k",
        "-shortest",
        "-af", filtro,
        salida,
    ]


def abrir(ruta, correr_popen=subprocess.Popen, abrir_defecto=os.startfile) -> dict:
    """Abre un video, audio o imagen en VLC o, si no está, con el programa por defecto de Windows.

    Solo medios: un .exe, un .bat o un .html no se abren nunca desde aquí."""
    archivo = Path(str(ruta))
    if archivo.suffix.lower() not in _MEDIOS:
        return {"ok": False, "con": None, "error": "solo abro videos, audios e imágenes"}
    if not archivo.is_file():
        return {"ok": False, "con": None, "error": f"no existe: {archivo}"}

    vlc = reproductor()
    if vlc:
        try:
            correr_popen([vlc, str(archivo)])
        except OSError as error:
            return {"ok": False, "con": None, "error": str(error)}
        return {"ok": True, "con": "vlc"}
    try:
        abrir_defecto(str(archivo))
    except OSError as error:
        return {"ok": False, "con": None, "error": str(error)}
    return {"ok": True, "con": "windows"}
