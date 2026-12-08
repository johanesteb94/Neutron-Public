"""Dónde están las herramientas de Android en este equipo (2026-12-08).

Java (Temurin), el SDK de Android con adb, la Android CLI de Google y la caché de Gradle viven en
`<unidad>:\\Neutron-paquetes\\android\\...`; la configuración puede apuntar a otra carpeta con
`android.base`. Así un equipo nuevo no necesita tocar el PATH para compilar o probar una app, ni
volver a bajar dependencias. Solo mira archivos: no descarga ni instala nada. Además sabe hablar con
un teléfono conectado por adb (listar, instalar un .apk y tomar una captura), siempre pasando el serial
validado al argv.
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

from .config import CONFIG

_CLAVES = ("base", "cli", "jdk", "java", "sdk", "adb", "gradle_home", "usuario")
_SERIAL = re.compile(r"[A-Za-z0-9._:-]{1,64}")
_PAQUETE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+")


def _unidades() -> list[Path]:
    if sys.platform != "win32":
        return [Path.home()]
    return [Path(f"{l}:\\") for l in "CDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{l}:\\").exists()]


def base() -> Path | None:
    """La carpeta de Android de este equipo, o None si no está. Barata: no cachea (la config cambia)."""
    configurada = str((CONFIG.get("android") or {}).get("base") or "").strip()
    if configurada:
        carpeta = Path(configurada)
        if carpeta.is_dir():
            return carpeta
    for unidad in _unidades():
        carpeta = unidad / "Neutron-paquetes" / "android"
        if (carpeta / "cli" / "android.exe").is_file() or (carpeta / "jdk" / "bin" / "java.exe").is_file():
            return carpeta
    return None


def _archivo(ruta: Path) -> str:
    return str(ruta) if ruta.is_file() else ""


def _carpeta(ruta: Path) -> str:
    return str(ruta) if ruta.is_dir() else ""


def rutas() -> dict:
    """Las rutas de cada pieza ("" si esa pieza no está). Crea la carpeta compartida del usuario."""
    raiz = base()
    if raiz is None:
        return {clave: "" for clave in _CLAVES}
    usuario = raiz / "usuario"
    try:
        usuario.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return {
        "base": str(raiz),
        "cli": _carpeta(raiz / "cli"),
        "jdk": _carpeta(raiz / "jdk"),
        "java": _archivo(raiz / "jdk" / "bin" / "java.exe"),
        "sdk": _carpeta(raiz / "sdk"),
        "adb": _archivo(raiz / "sdk" / "platform-tools" / "adb.exe"),
        "gradle_home": _carpeta(raiz / "gradle-home"),
        "usuario": _carpeta(usuario),
    }


def faltantes() -> list[str]:
    """Qué piezas faltan, en palabras simples (lista vacía si está todo)."""
    raiz = base()
    if raiz is None:
        return ["Falta el entorno de Android: <unidad>:\\Neutron-paquetes\\android con Java, el SDK y la Android CLI."]
    falta = []
    if not (raiz / "jdk" / "bin" / "java.exe").is_file():
        falta.append("Falta Java (jdk\\bin\\java.exe).")
    if not (raiz / "sdk" / "platform-tools" / "adb.exe").is_file():
        falta.append("Falta el SDK de Android con adb (sdk\\platform-tools\\adb.exe).")
    if not (raiz / "cli" / "android.exe").is_file():
        falta.append("Falta la Android CLI (cli\\android.exe).")
    return falta


def variables() -> dict:
    """Las variables de entorno de Android ({} si no hay entorno)."""
    raiz = base()
    if raiz is None:
        return {}
    r = rutas()
    env = {}
    if r["jdk"]:
        env["JAVA_HOME"] = r["jdk"]
    if r["sdk"]:
        env["ANDROID_HOME"] = r["sdk"]
        env["ANDROID_SDK_ROOT"] = r["sdk"]
    if r["gradle_home"]:
        env["GRADLE_USER_HOME"] = r["gradle_home"]
    if r["usuario"]:
        env["ANDROID_USER_HOME"] = r["usuario"]
    adelante = [str(c) for c in (raiz / "jdk" / "bin", raiz / "sdk" / "platform-tools", raiz / "cli")
                if c.is_dir()]
    if adelante:
        env["PATH_DELANTE"] = os.pathsep.join(adelante)
    return env


def entorno(env: dict | None = None) -> dict:
    """El entorno con las variables de Android puestas y sus carpetas al frente del PATH."""
    env = dict(os.environ if env is None else env)
    vars_android = variables()
    adelante = vars_android.pop("PATH_DELANTE", "")
    env.update(vars_android)
    if adelante:
        env["PATH"] = adelante + os.pathsep + env.get("PATH", "")
    return env


def _serial(serial: str) -> str:
    """El serial, vacío o con la forma que acepta adb: nunca se pasa texto libre al argv."""
    if serial and not _SERIAL.fullmatch(serial):
        raise ValueError(f"Serial de teléfono no válido: {serial!r}")
    return serial


def _sin_ventana() -> int:
    return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def _adb(correr, argv, **kw):
    """Corre adb y devuelve (resultado, error): si adb se cuelga o no arranca, el error en palabras, sin excepción."""
    try:
        return correr(argv, creationflags=_sin_ventana(), **kw), ""
    except subprocess.TimeoutExpired:
        return None, "adb no respondió a tiempo: revisa el cable o desbloquea el teléfono."
    except OSError as e:
        return None, f"No se pudo correr adb: {e}"


def dispositivos(correr=subprocess.run) -> list[dict]:
    """Los teléfonos conectados por adb: serial, estado y modelo ([] si no hay adb)."""
    r = rutas()
    if not r["adb"]:
        return []
    resultado, error = _adb(correr, [r["adb"], "devices", "-l"], timeout=20, capture_output=True, text=True)
    if resultado is None:
        return []
    equipos = []
    for linea in (resultado.stdout or "").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("List of devices") or linea.startswith("*"):
            continue
        partes = linea.split()
        if len(partes) < 2:
            continue
        equipo = {"serial": partes[0], "estado": partes[1], "modelo": ""}
        for trozo in partes[2:]:
            if trozo.startswith("model:"):
                equipo["modelo"] = trozo[len("model:"):]
        equipos.append(equipo)
    return equipos


def instalar(apk, serial: str = "", correr=subprocess.run) -> dict:
    """Instala un .apk en el teléfono (o en el serial indicado). No corre adb si el archivo no sirve."""
    serial = _serial(serial)
    ruta = Path(apk)
    if ruta.suffix.lower() != ".apk":
        return {"ok": False, "detalle": f"No es un archivo .apk: {ruta.name}"}
    if not ruta.is_file():
        return {"ok": False, "detalle": f"No existe el archivo: {ruta}"}
    r = rutas()
    if not r["adb"]:
        return {"ok": False, "detalle": "Falta adb: no hay SDK de Android."}
    argv = [r["adb"], *(["-s", serial] if serial else []), "install", "-r", str(ruta)]
    resultado, error = _adb(correr, argv, timeout=180, capture_output=True, text=True)
    if resultado is None:
        return {"ok": False, "detalle": error}
    salida = ((resultado.stdout or "") + (resultado.stderr or "")).strip()
    ok = resultado.returncode == 0 and "Success" in salida
    if not ok and "INSTALL_FAILED_UPDATE_INCOMPATIBLE" in salida:
        # Nunca se desinstala solo: desinstalar borra los datos de la app en el teléfono.
        return {"ok": False, "detalle": "En el teléfono ya hay esta app firmada con otra llave (otra compilación u "
                "otra tienda), y Android no deja actualizarla encima. Si sus datos no importan, desinstálala del "
                "teléfono y vuelve a instalar; si importan, no la desinstales: dímelo y lo vemos."}
    return {"ok": ok, "detalle": salida or f"adb terminó con {resultado.returncode}"}


def captura(salida, serial: str = "", correr=subprocess.run) -> dict:
    """Toma una captura de pantalla del teléfono y la guarda como .png."""
    serial = _serial(serial)
    destino = Path(salida)
    if destino.suffix.lower() != ".png":
        return {"ok": False, "salida": str(destino), "detalle": "La salida debe ser un archivo .png."}
    r = rutas()
    if not r["adb"]:
        return {"ok": False, "salida": str(destino), "detalle": "Falta adb: no hay SDK de Android."}
    argv = [r["adb"], *(["-s", serial] if serial else []), "exec-out", "screencap", "-p"]
    resultado, error = _adb(correr, argv, timeout=30, capture_output=True)
    if resultado is None:
        return {"ok": False, "salida": str(destino), "detalle": error}
    datos = resultado.stdout or b""
    if not datos.startswith(b"\x89PNG"):
        detalle = (resultado.stderr or b"").decode("utf-8", "replace").strip()
        return {"ok": False, "salida": str(destino), "detalle": detalle or "adb no devolvió una imagen PNG."}
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(datos)
    return {"ok": True, "salida": str(destino), "detalle": f"Guardada en {destino}"}


def apk_de_tarea(directorio) -> str:
    """El .apk más reciente (por fecha de modificación) que dejó la compilación de esa tarea.
    Solo mira dentro de `directorio`: si un enlace intenta salir, se ignora. "" si no hay."""
    raiz = Path(directorio).resolve()
    if not raiz.is_dir():
        return ""
    encontrados = []
    for ruta in raiz.glob("**/build/outputs/apk/**/*.apk"):
        try:
            real = ruta.resolve()
            if not real.is_relative_to(raiz) or not real.is_file():
                continue
            encontrados.append((real.stat().st_mtime, real))
        except OSError:
            continue
    if not encontrados:
        return ""
    return str(max(encontrados, key=lambda par: par[0])[1])


def layout(paquete: str, serial: str = "", correr=subprocess.run) -> dict:
    """El árbol de la interfaz SOLO de `paquete` (ventanas y nodos), con la Android CLI.

    Privacidad: `android layout` devuelve la pantalla COMPLETA del teléfono, con las notificaciones
    personales del dueño (medido: salían los avisos de sus apps de mensajes y redes). Por eso aquí se descarta
    todo lo que no sea del paquete pedido. Si la CLI no acepta --device, se usa el único teléfono
    conectado (solo se añade --device cuando hay un serial validado)."""
    if not _PAQUETE.fullmatch(paquete or ""):
        raise ValueError(f"Paquete de Android no válido: {paquete!r}")
    serial = _serial(serial)
    r = rutas()
    if not r["cli"]:
        return {"ok": False, "ventanas": [], "detalle": "Falta la Android CLI (cli\\android.exe)."}
    argv = [str(Path(r["cli"]) / "android.exe"), "--no-metrics", "layout"]
    if serial:
        argv += ["--device", serial]
    try:
        resultado = correr(argv, timeout=120, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=entorno(), creationflags=_sin_ventana())
    except subprocess.TimeoutExpired:
        return {"ok": False, "ventanas": [], "detalle": "La Android CLI no respondió en 120 s."}
    except OSError as err:
        return {"ok": False, "ventanas": [], "detalle": f"No se pudo ejecutar la Android CLI: {err}"}
    salida = resultado.stdout or ""
    inicio = salida.find("[")
    if inicio < 0:
        detalle = (resultado.stderr or "").strip() or "La Android CLI no devolvió el árbol de la pantalla."
        return {"ok": False, "ventanas": [], "detalle": detalle}
    try:
        ventanas, _ = json.JSONDecoder().raw_decode(salida, inicio)
    except json.JSONDecodeError as err:
        return {"ok": False, "ventanas": [], "detalle": f"El árbol de la pantalla llegó dañado: {err}"}
    if not isinstance(ventanas, list):
        return {"ok": False, "ventanas": [], "detalle": "El árbol de la pantalla llegó en un formato inesperado."}
    propias = [v for v in ventanas if isinstance(v, dict) and v.get("package") == paquete]
    if not propias:
        paquetes = {v.get("package") for v in ventanas if isinstance(v, dict)}
        if paquetes <= {"com.android.systemui"}:
            return {"ok": False, "ventanas": [], "detalle": "El teléfono está bloqueado o con la pantalla apagada: "
                    "desbloquéalo y deja la app abierta."}
        return {"ok": False, "ventanas": [], "detalle": "La app no está en pantalla."}
    return {"ok": True, "ventanas": propias, "detalle": f"{len(propias)} ventana(s) de {paquete}."}


def resumen(correr=subprocess.run) -> dict:
    """Todo el entorno Android en una sola consulta barata, sin excepciones.

    Versión de la CLI y de Java, los paquetes del SDK y los teléfonos conectados. Si una
    herramienta se cuelga o no arranca, ese campo queda vacío y lo demás sigue."""
    falta = faltantes()
    r = rutas()

    cli_version = ""
    if r["cli"]:
        try:
            resultado = correr(
                [str(Path(r["cli"]) / "android.exe"), "--no-metrics", "-V"],
                timeout=30, capture_output=True, text=True, creationflags=_sin_ventana())
            lineas = [linea.strip() for linea in (resultado.stdout or "").splitlines() if linea.strip()]
            if lineas:
                cli_version = lineas[-1]
        except (subprocess.TimeoutExpired, OSError):
            cli_version = ""

    java = ""
    if r["java"]:
        try:
            resultado = correr(
                [r["java"], "-version"],
                timeout=20, capture_output=True, text=True, creationflags=_sin_ventana())
            lineas = [linea.strip() for linea in (resultado.stderr or "").splitlines() if linea.strip()]
            if lineas:
                java = lineas[0]
        except (subprocess.TimeoutExpired, OSError):
            java = ""

    paquetes: list[str] = []
    if r["sdk"]:
        sdk = Path(r["sdk"])
        if (sdk / "platform-tools").is_dir():
            paquetes.append("platform-tools")
        for nombre, prefijo in (("platforms", "platforms/"), ("build-tools", "build-tools/")):
            try:
                hijas = sorted(hija.name for hija in (sdk / nombre).iterdir() if hija.is_dir())
            except OSError:
                hijas = []
            paquetes.extend(prefijo + hija for hija in hijas)

    return {
        "listo": not falta,
        "faltantes": falta,
        "base": r["base"],
        "cli_version": cli_version,
        "java": java,
        "sdk_paquetes": paquetes,
        "telefonos": dispositivos(correr),
    }
