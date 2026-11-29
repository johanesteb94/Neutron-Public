"""Radar tecnológico: qué versión usa un proyecto y cuánto se atrasó.

Solo lógica determinista y HTTP inyectable: no decide nada por su cuenta,
solo compara lo que declara el proyecto con lo último publicado.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx
import yaml

from .dependencias_seguras import parsear

TIEMPO_LIMITE = 15
CABECERAS = {"User-Agent": "neutron-radar"}
URL_PYPI = "https://pypi.org/pypi/{nombre}/json"
URL_NPM = "https://registry.npmjs.org/{nombre}/latest"
URL_GITHUB = "https://api.github.com/repos/{nombre}/releases/latest"

_NUMERO = re.compile(r"(\d+(?:\.\d+)*)")
_SUELTA = re.compile(r"^[\s\^~=<>!v]+")
_INICIO_DEPENDENCIAS = re.compile(r"^\s*dependencies\s*=\s*\[")
_REPO_GITHUB = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")


def version_tupla(version: str) -> tuple[int, ...]:
    """Convierte «v3.18.4» o «2.32.3rc1» en (3, 18, 4) o (2, 32, 3)."""
    encontrado = _NUMERO.search(version or "")
    if not encontrado:
        return ()
    return tuple(int(parte) for parte in encontrado.group(1).split("."))


def _rellenar(a: tuple[int, ...], b: tuple[int, ...]) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """Iguala el largo de dos tuplas para poder compararlas."""
    largo = max(len(a), len(b))
    return a + (0,) * (largo - len(a)), b + (0,) * (largo - len(b))


def atraso(actual: str, ultima: str) -> str:
    """Dice qué tan atrasada está la versión actual frente a la última."""
    tupla_actual = version_tupla(actual)
    tupla_ultima = version_tupla(ultima)
    if not tupla_actual or not tupla_ultima:
        return "desconocido"
    tupla_actual, tupla_ultima = _rellenar(tupla_actual, tupla_ultima)
    if tupla_actual >= tupla_ultima:
        return "al_dia"
    for indice, (vieja, nueva) in enumerate(zip(tupla_actual, tupla_ultima)):
        if vieja != nueva:
            return ("mayor", "menor")[indice] if indice < 2 else "parche"
    return "parche"


def _url(fuente: str, nombre: str) -> str:
    """Arma la URL de consulta según la fuente."""
    if fuente == "pypi":
        return URL_PYPI.format(nombre=nombre)
    if fuente == "npm":
        return URL_NPM.format(nombre=nombre)
    if fuente == "github":
        return URL_GITHUB.format(nombre=nombre)
    raise ValueError(f"fuente desconocida: {fuente}")


def ultima_version(fuente: str, nombre: str, cliente=None) -> str:
    """Última versión publicada de un paquete o repositorio, sin la «v»."""
    url = _url(fuente, nombre)
    cabeceras = dict(CABECERAS)
    if fuente == "github":
        cabeceras["Accept"] = "application/vnd.github+json"
    cliente = cliente or httpx
    try:
        respuesta = cliente.get(url, timeout=TIEMPO_LIMITE, headers=cabeceras)
    except Exception as exc:  # red caída o cliente que falla
        raise RuntimeError(
            f"no se pudo consultar {nombre}: revisa la red e inténtalo de nuevo"
        ) from exc

    codigo = getattr(respuesta, "status_code", 200)
    if codigo == 404:
        return ""
    if codigo >= 400:
        raise RuntimeError(f"no se pudo consultar {nombre}: respondió {codigo}")
    try:
        datos = respuesta.json()
    except Exception as exc:
        raise RuntimeError(f"{nombre} devolvió una respuesta que no se entiende") from exc
    if not isinstance(datos, dict):
        raise RuntimeError(f"{nombre} devolvió una respuesta inesperada")

    if fuente == "github":
        version = datos.get("tag_name") or ""
    else:
        info = datos.get("info")
        version = (info.get("version") if isinstance(info, dict) else "") or datos.get("version") or ""
    return str(version).lstrip("vV").strip()


def _agregar(
    elementos: list[dict],
    vistos: set[tuple[str, str]],
    nombre: str,
    fuente: str,
    version: str,
    repo: str = "",
) -> None:
    """Agrega un elemento si no estaba ya (misma fuente y nombre o repo)."""
    if not nombre:
        return
    clave = (fuente, repo or nombre)
    if clave in vistos:
        return
    vistos.add(clave)
    elementos.append({"nombre": nombre, "fuente": fuente, "version": version, "repo": repo})


def _lineas_requirements(archivo: Path) -> list[str]:
    """Líneas útiles de un requirements, sin comentarios."""
    try:
        return archivo.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def _dependencias_pyproject(archivo: Path) -> list[str]:
    """Líneas dentro del bloque dependencies = [ ... ] de pyproject.toml."""
    lineas: list[str] = []
    dentro = False
    try:
        contenido = archivo.read_text(encoding="utf-8").splitlines()
    except OSError:
        return lineas
    for linea in contenido:
        if not dentro:
            inicio = _INICIO_DEPENDENCIAS.match(linea)
            if not inicio:
                continue
            dentro = True
            resto = linea[inicio.end():]
        else:
            resto = linea
        if "]" in resto:
            resto = resto.split("]", 1)[0]
            dentro = False
        for trozo in resto.split(","):
            if trozo.strip():
                lineas.append(trozo)
    return lineas


def _leer_requirements(archivo: Path, elementos: list[dict], vistos: set[tuple[str, str]]) -> None:
    """Suma las dependencias exactas de un requirements."""
    for linea in _lineas_requirements(archivo):
        parseado = parsear(linea)
        if parseado:
            _agregar(elementos, vistos, parseado[0], "pypi", parseado[1])


def _leer_pyproject(archivo: Path, elementos: list[dict], vistos: set[tuple[str, str]]) -> None:
    """Suma las dependencias del bloque dependencies de pyproject.toml."""
    for linea in _dependencias_pyproject(archivo):
        parseado = parsear(linea)
        if parseado:
            _agregar(elementos, vistos, parseado[0], "pypi", parseado[1])


def _leer_package_json(archivo: Path, elementos: list[dict], vistos: set[tuple[str, str]]) -> None:
    """Suma dependencies y devDependencies de package.json."""
    try:
        datos = json.loads(archivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(datos, dict):
        return
    for seccion in ("dependencies", "devDependencies"):
        grupo = datos.get(seccion)
        if not isinstance(grupo, dict):
            continue
        for nombre, version in grupo.items():
            limpia = _SUELTA.sub("", str(version or "")).strip()
            if limpia in ("*", "latest", ""):
                limpia = ""
            _agregar(elementos, vistos, str(nombre), "npm", limpia)


def _leer_radar(archivo: Path, elementos: list[dict], vistos: set[tuple[str, str]]) -> None:
    """Suma las herramientas declaradas en neutron-radar.yaml."""
    try:
        datos = yaml.safe_load(archivo.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return
    if not isinstance(datos, dict):
        return
    herramientas = datos.get("herramientas")
    if not isinstance(herramientas, list):
        return
    for herramienta in herramientas:
        if not isinstance(herramienta, dict):
            continue
        nombre = str(herramienta.get("nombre") or "").strip()
        fuente = str(herramienta.get("fuente") or "").strip().lower()
        version = str(herramienta.get("version") or "").strip()
        repo = str(herramienta.get("repo") or "").strip()
        if fuente not in ("pypi", "npm", "github"):
            continue
        if fuente == "github":
            if not _REPO_GITHUB.match(repo):
                continue
        _agregar(elementos, vistos, nombre, fuente, version, repo)


def leer_proyecto(repo) -> list[dict]:
    """Dependencias y herramientas que declara un proyecto."""
    raiz = Path(repo)
    elementos: list[dict] = []
    vistos: set[tuple[str, str]] = set()

    for nombre_archivo in ("requirements.txt", "requirements-dev.txt"):
        archivo = raiz / nombre_archivo
        if archivo.is_file():
            _leer_requirements(archivo, elementos, vistos)
    archivo = raiz / "pyproject.toml"
    if archivo.is_file():
        _leer_pyproject(archivo, elementos, vistos)
    archivo = raiz / "package.json"
    if archivo.is_file():
        _leer_package_json(archivo, elementos, vistos)
    archivo = raiz / "neutron-radar.yaml"
    if archivo.is_file():
        _leer_radar(archivo, elementos, vistos)
    return elementos


def _aviso(elemento: dict, ultima: str, estado: str) -> str:
    """Texto legible de un atraso."""
    return (
        f"{elemento['nombre']} {elemento['version']} → {ultima}: "
        f"atraso {estado}"
    )


def revisar(repo, cliente=None) -> dict:
    """Revisa cada dependencia y devuelve últimas versiones, avisos y errores."""
    elementos: list[dict] = []
    avisos_mayor: list[str] = []
    avisos_menor: list[str] = []
    avisos_otros: list[str] = []
    errores: list[str] = []

    for elemento in leer_proyecto(repo):
        nombre = elemento["nombre"]
        if not elemento["version"]:
            avisos_otros.append(
                f"{nombre} no tiene versión fija: no se puede saber si está atrasada"
            )
        try:
            if elemento["fuente"] == "github":
                objetivo = elemento["repo"] or nombre
            else:
                objetivo = nombre
            ultima = ultima_version(elemento["fuente"], objetivo, cliente)
        except RuntimeError as exc:
            errores.append(str(exc))
            ultima = None
        if ultima == "":
            # En vivo (2026-11-12): un repo de GitHub sin «release» publicada quedaba callado como «desconocido».
            avisos_otros.append(f"{nombre}: no encontré su última versión publicada en {elemento['fuente']}; "
                                "revisa a mano o corrige el nombre o el repo")
        ultima = ultima or ""
        estado = atraso(elemento["version"], ultima)
        if estado == "mayor":
            avisos_mayor.append(_aviso(elemento, ultima, estado))
        elif estado == "menor":
            avisos_menor.append(_aviso(elemento, ultima, estado))
        elementos.append({**elemento, "ultima": ultima, "atraso": estado})

    return {
        "elementos": elementos,
        "avisos": avisos_mayor + avisos_menor + avisos_otros,
        "errores": errores,
    }
