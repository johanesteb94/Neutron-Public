"""Android: se detecta por settings.gradle(.kts) + gradlew(.bat) + un build.gradle(.kts) que declare un plugin de
Android (o su alias de libs.versions.toml). El proyecto fija su Gradle en el wrapper y sus dependencias en
gradle/libs.versions.toml; Neutron solo los coordina.

La regla del proyecto es «preparar no ejecuta código de terceros», y aquí hay una excepción honesta: Gradle no puede
resolver las dependencias sin evaluar los scripts del proyecto (y los plugins que ese mismo proyecto fija), así que
preparar corre Gradle. Para que la excepción sea segura: se corre con el entorno de la jaula sin llaves (jaula.entorno,
que ya trae Java y el SDK), solo con el wrapper que el proyecto fija por distributionSha256Sum, y la verificación de
después va con --offline: si preparar llenó la caché con red, probar no necesita internet.
"""

from __future__ import annotations

import re
import subprocess
import time
import tomllib
from pathlib import Path

from . import Deteccion
from .. import procesos

NOMBRE = "android"

_BUILDS = ("build.gradle", "build.gradle.kts")
_SETTINGS = ("settings.gradle", "settings.gradle.kts")
_WRAPPERS = ("gradlew.bat", "gradlew")
_MARCAS = ("com.android.application", "com.android.library", "android.application", "android.library")
_COORDENADA = re.compile(r"""["']([A-Za-z0-9_.\-]+:[A-Za-z0-9_.\-]+:[^"'\s]+)["']""")


def _builds_de_android(carpeta: Path) -> list[Path]:
    """Los build.gradle(.kts) de la carpeta y de sus subcarpetas directas que declaran un plugin de Android."""
    hallados = []
    candidatas = [carpeta]
    try:
        candidatas += sorted(p for p in carpeta.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return []
    for donde in candidatas:
        for nombre in _BUILDS:
            ruta = donde / nombre
            try:
                texto = ruta.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if any(marca in texto for marca in _MARCAS):
                hallados.append(ruta)
    return hallados


def detectar(carpeta: Path) -> Deteccion | None:
    if not any((carpeta / nombre).is_file() for nombre in _SETTINGS):
        return None
    if not any((carpeta / nombre).is_file() for nombre in _WRAPPERS):
        return None
    builds = _builds_de_android(carpeta)
    if not builds:
        return None
    settings = [carpeta / nombre for nombre in _SETTINGS if (carpeta / nombre).is_file()]
    manifiestos = [r.relative_to(carpeta).as_posix() for r in settings + builds]
    lock = "gradle/libs.versions.toml" if (carpeta / "gradle" / "libs.versions.toml").is_file() else ""
    return Deteccion(NOMBRE, manifiestos=manifiestos, lockfile=lock, gestor="gradle")


def faltantes(carpeta: Path) -> list[str]:
    from .. import android
    return android.faltantes()


def _escapar_sdk(ruta: str) -> str:
    """Como lo escribe Android en local.properties: E\\:\\\\ruta\\\\sdk (barras y dos puntos escapados)."""
    return ruta.replace("\\", "\\\\").replace(":", "\\:")


def preparar(repo: Path, destino: Path) -> dict:
    from .. import aislamiento, android, jaula
    inicio = time.time()
    fin = lambda modo, detalle="": {"modo": modo, "segundos": round(time.time() - inicio, 1), "detalle": detalle}
    properties = destino / "gradle" / "wrapper" / "gradle-wrapper.properties"
    try:
        texto = properties.read_text(encoding="utf-8", errors="replace")
    except OSError:
        texto = ""
    if not any(linea.strip().startswith("distributionSha256Sum=") for linea in texto.splitlines()):
        return fin("fallo", "el wrapper de Gradle no fija distributionSha256Sum: agrégalo para que Neutron sepa "
                            "qué Gradle se descarga")
    raiz = android.base()
    if raiz is None:
        return fin("sin_herramienta")
    sdk = raiz / "sdk"
    try:
        (destino / "local.properties").write_text(f"sdk.dir={_escapar_sdk(str(sdk))}\n", encoding="utf-8")
    except OSError as e:
        return fin("fallo", f"No se pudo escribir local.properties: {e}"[:300])
    for nombre in ("local.properties", ".gradle", "build"):
        aislamiento._ignorar(destino, nombre)
    try:
        r = procesos.correr([str(destino / "gradlew.bat"), "--no-daemon", "--max-workers=2", "assembleDebug",
                             "testDebugUnitTest"],
                            cwd=destino, env=android.entorno(jaula.entorno(f"preparar-{destino.name}", red=True)),
                            capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=1800,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as e:
        return fin("fallo", f"TimeoutExpired: {e}"[:300])
    if r.returncode == 0:
        return fin("propio")
    return fin("fallo", (r.stderr + r.stdout).strip()[-300:])


def comando_pruebas(carpeta: Path) -> list[str] | None:
    """El wrapper que el proyecto fija; --offline porque preparar ya llenó la caché con red."""
    if detectar(carpeta) is None or not (carpeta / "gradlew.bat").is_file():
        return None
    return [".\\gradlew.bat", "--offline", "--no-daemon", "--max-workers=2", "testDebugUnitTest", "assembleDebug"]


def _version(valor, versiones: dict) -> str:
    """La versión de una entrada de libs.versions.toml: cadena, {ref=...} o {version=...}."""
    if isinstance(valor, str):
        return valor
    if not isinstance(valor, dict):
        return ""
    if isinstance(valor.get("version"), str):
        return valor["version"]
    ref = valor.get("ref")
    if ref is None and isinstance(valor.get("version"), dict):
        ref = valor["version"].get("ref")
    if ref is None:
        return ""
    resuelta = versiones.get(str(ref))
    if isinstance(resuelta, str):
        return resuelta
    if isinstance(resuelta, dict):  # { strictly = "..." } o { require = "..." }
        for clave in ("strictly", "require", "prefer", "version"):
            if isinstance(resuelta.get(clave), str):
                return resuelta[clave]
    return ""


def _deps_toml(texto: str) -> dict[str, str]:
    """Coordenada → versión, de [libraries] y [plugins] de libs.versions.toml."""
    try:
        doc = tomllib.loads(texto)
    except tomllib.TOMLDecodeError:
        return {}
    versiones = doc.get("versions") if isinstance(doc.get("versions"), dict) else {}
    salida = {}
    bibliotecas = doc.get("libraries")
    if isinstance(bibliotecas, dict):
        for nombre, entrada in bibliotecas.items():
            if not isinstance(entrada, dict):
                continue
            coordenada = entrada.get("module")
            if not coordenada and entrada.get("group") and entrada.get("name"):
                coordenada = f"{entrada['group']}:{entrada['name']}"
            if not coordenada:
                continue
            salida[str(coordenada)] = _version(entrada.get("version", ""), versiones)
    plugins = doc.get("plugins")
    if isinstance(plugins, dict):
        for nombre, entrada in plugins.items():
            if not isinstance(entrada, dict) or not entrada.get("id"):
                continue
            salida[str(entrada["id"])] = _version(entrada.get("version", ""), versiones)
    return salida


def _git_show(directorio: Path, base: str, relativo: str) -> str | None:
    r = procesos.correr(["git", "-C", str(directorio), "show", f"{base}:./{relativo}"],
                        capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout if r.returncode == 0 else None


def _coordenadas(ruta: Path) -> set[str]:
    try:
        texto = ruta.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return set()
    return set(_COORDENADA.findall(texto))


def _formatear(coordenada: str, version: str) -> str:
    return f"gradle: {coordenada} {version}".rstrip()


def dependencias_nuevas(directorio: Path, base: str) -> list[str]:
    if not base:
        return []
    salida: list[str] = []
    actuales = _deps_toml((directorio / "gradle" / "libs.versions.toml").read_text(encoding="utf-8", errors="replace")
                          if (directorio / "gradle" / "libs.versions.toml").is_file() else "")
    anterior = _deps_toml(_git_show(directorio, base, "gradle/libs.versions.toml") or "")
    for coordenada in sorted(actuales):
        if anterior.get(coordenada) != actuales[coordenada]:
            salida.append(_formatear(coordenada, actuales[coordenada]))
    build = [directorio / nombre for nombre in _BUILDS if (directorio / nombre).is_file()]
    try:
        build += sorted(directorio / hija.name / nombre for hija in directorio.iterdir()
                        if hija.is_dir() and not hija.name.startswith(".")
                        for nombre in _BUILDS if (hija / nombre).is_file())
    except OSError:
        pass
    for ruta in build:
        relativo = ruta.relative_to(directorio).as_posix()
        antes = set(_COORDENADA.findall(_git_show(directorio, base, relativo) or ""))
        for coordenada in sorted(_coordenadas(ruta) - antes):
            salida.append(f"gradle: {coordenada}")
    return salida
