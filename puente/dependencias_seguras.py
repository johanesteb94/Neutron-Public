"""Revisión de dependencias nuevas antes de integrarlas.

Consulta OSV.dev (base pública de vulnerabilidades) y avisa de nombres
sospechosos (typosquatting). No instala nada.

Python (PyPI), Node (npm) y Rust (crates.io), tablero #135. En npm y Cargo la versión que se
instala la fija el LOCKFILE (package-lock.json, Cargo.lock), no el manifiesto («^4.21» no fija
nada): se toma de ahí, y sin lockfile se pide uno. Con red, también se avisa de paquetes
creados hace menos de NUEVO_DIAS días (un paquete recién publicado es la forma típica de un
ataque a la cadena de suministro).
"""

from __future__ import annotations

import difflib
import re

import httpx

URL_OSV = "https://api.osv.dev/v1/querybatch"
ECOSISTEMA = "PyPI"
TIEMPO_LIMITE = 15

# Paquetes populares de PyPI con los que comparar nombres parecidos.
CONOCIDOS: tuple[str, ...] = (
    "requests",
    "numpy",
    "pandas",
    "flask",
    "django",
    "fastapi",
    "httpx",
    "pydantic",
    "sqlalchemy",
    "pytest",
    "pillow",
    "matplotlib",
    "scipy",
    "beautifulsoup4",
    "selenium",
    "playwright",
    "openai",
    "anthropic",
    "boto3",
    "pyyaml",
    "jinja2",
    "click",
    "rich",
    "typer",
    "uvicorn",
    "aiohttp",
    "cryptography",
    "paramiko",
    "psutil",
    "python-dotenv",
    "tqdm",
    "colorama",
    "setuptools",
    "wheel",
    "urllib3",
    "certifi",
    "idna",
    "charset-normalizer",
    "lxml",
    "openpyxl",
)

_LIMPIAS = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_ASIGNACION_TOML = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*\s*=\s*(\[|$|\{|\")")
_EXTRAS = re.compile(r"\[[^\]]*\]")
_VERSION_VALIDA = re.compile(r"^[A-Za-z0-9.+!*-]+$")


def _normalizar(nombre: str) -> str:
    """Normaliza como PEP 503: minúsculas y separadores a guion."""
    return re.sub(r"[-_.]+", "-", nombre).lower()


def parsear(linea: str) -> tuple[str, str] | None:
    """Devuelve (nombre normalizado, versión exacta o "") de una línea."""
    limpia = linea.split("#", 1)[0].strip()
    if not limpia:
        return None
    if limpia.startswith("["):
        return None
    limpia = limpia.strip(",").strip()
    while limpia[:1] in {'"', "'"}:
        limpia = limpia[1:]
    while limpia[-1:] in {'"', "'"}:
        limpia = limpia[:-1]
    limpia = limpia.strip().strip(",").strip()
    if not limpia or limpia.startswith("["):
        return None
    limpia = limpia.split(";", 1)[0].strip()
    if _ASIGNACION_TOML.match(limpia):
        return None

    version = ""
    if "==" in limpia:
        nombre, resto = limpia.split("==", 1)
        version = resto.strip().split(",", 1)[0].strip()
        if not _VERSION_VALIDA.match(version):
            version = ""
    else:
        nombre = re.split(r"[<>=!~]", limpia, maxsplit=1)[0]

    nombre = _EXTRAS.sub("", nombre).strip().strip(",").strip()
    if not nombre or not _LIMPIAS.match(nombre):
        return None
    return _normalizar(nombre), version


def parecido_a(nombre: str) -> str | None:
    """Devuelve un paquete conocido muy parecido, o None."""
    normalizado = _normalizar(nombre)
    if normalizado in CONOCIDOS:
        return None
    mejor = None
    mejor_ratio = 0.0
    for conocido in CONOCIDOS:
        ratio = difflib.SequenceMatcher(None, normalizado, conocido).ratio()
        if ratio > mejor_ratio:
            mejor, mejor_ratio = conocido, ratio
    return mejor if mejor_ratio >= 0.85 else None


def _consultas(paquetes: list[tuple]) -> list[dict]:
    """Arma el cuerpo de querybatch para OSV. Cada paquete: (nombre, versión) de PyPI o (nombre, versión, ecosistema
    de OSV: «npm», «crates.io»)."""
    consultas = []
    for paquete in paquetes:
        nombre, version = paquete[0], paquete[1]
        consulta: dict = {"package": {"name": nombre, "ecosystem": paquete[2] if len(paquete) > 2 else ECOSISTEMA}}
        if version:
            consulta["version"] = version
        consultas.append(consulta)
    return consultas


def consultar_osv(
    paquetes: list[tuple[str, str]], cliente=None
) -> list[list[str]]:
    """Ids de vulnerabilidades por paquete, en una sola petición a OSV."""
    if not paquetes:
        return []
    cliente = cliente or httpx
    try:
        respuesta = cliente.post(
            URL_OSV,
            json={"queries": _consultas(paquetes)},
            timeout=TIEMPO_LIMITE,
        )
        if hasattr(respuesta, "raise_for_status"):
            respuesta.raise_for_status()
        datos = respuesta.json()
    except Exception as exc:  # red caída, HTTP de error o JSON roto
        raise RuntimeError(
            "no se pudo consultar OSV: revisa la red e inténtalo de nuevo"
        ) from exc
    if not isinstance(datos, dict):
        raise RuntimeError("OSV devolvió una respuesta inesperada")

    resultados = datos.get("results") or []
    encontradas: list[list[str]] = []
    for indice in range(len(paquetes)):
        resultado = resultados[indice] if indice < len(resultados) else {}
        if not isinstance(resultado, dict):
            resultado = {}
        ids = [
            vuln["id"]
            for vuln in (resultado.get("vulns") or [])
            if isinstance(vuln, dict) and vuln.get("id")
        ]
        encontradas.append(ids)
    return encontradas


def _alerta_vulnerabilidades(nombre: str, version: str, ids: list[str]) -> str:
    """Texto legible de un paquete con vulnerabilidades."""
    cuantas = len(ids)
    plural = "vulnerabilidad conocida" if cuantas == 1 else "vulnerabilidades conocidas"
    etiqueta = f"{nombre} {version}".strip()
    return f"{etiqueta}: {cuantas} {plural} ({', '.join(ids)})"


NUEVO_DIAS = 30

# Populares de npm y crates.io, para los nombres parecidos (typosquatting).
CONOCIDOS_NPM: tuple[str, ...] = (
    "react", "react-dom", "express", "lodash", "axios", "vue", "next", "typescript", "webpack", "vite", "eslint",
    "prettier", "jest", "vitest", "chalk", "commander", "dotenv", "moment", "dayjs", "uuid", "cors", "body-parser",
    "jsonwebtoken", "bcrypt", "mongoose", "pg", "mysql2", "sqlite3", "socket.io", "ws", "node-fetch", "cross-env",
    "nodemon", "tailwindcss", "postcss", "autoprefixer", "electron", "puppeteer", "playwright", "zod", "yargs",
)
CONOCIDOS_CRATES: tuple[str, ...] = (
    "serde", "serde_json", "tokio", "rand", "clap", "anyhow", "thiserror", "reqwest", "log", "env_logger", "regex",
    "chrono", "lazy_static", "once_cell", "futures", "hyper", "axum", "tracing", "uuid", "itertools", "bytes",
    "libc", "syn", "quote", "proc-macro2", "rayon", "walkdir", "tempfile", "base64", "sha2",
)
_OSV = {"npm": "npm", "cargo": "crates.io"}
_EXACTA = re.compile(r"^=?\s*v?(\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?)$")


def _parsear_otro(linea: str) -> tuple[str, str, str, str] | None:
    """«npm: express@^4.21.0» o «cargo: serde 1.0» → (prefijo, nombre, especificación, versión exacta o "")."""
    m = re.match(r"^\s*(npm|cargo):\s*(.+?)\s*$", linea or "")
    if not m:
        return None
    prefijo, resto = m.group(1), m.group(2)
    if prefijo == "npm":
        arroba = resto.rfind("@")
        nombre, spec = (resto[:arroba], resto[arroba + 1:]) if arroba > 0 else (resto, "")
    else:
        nombre, _, spec = resto.partition(" ")
    nombre, spec = nombre.strip(), spec.strip()
    if not nombre:
        return None
    exacta = _EXACTA.match(spec)
    return prefijo, nombre, spec, exacta.group(1) if exacta else ""


def versiones_bloqueadas(directorio) -> dict[str, dict[str, str]]:
    """Las versiones exactas que fijan los lockfiles de la carpeta (y un nivel abajo, para monorepos):
    {"npm": {nombre: versión}, "cargo": {nombre: versión}}. Solo package-lock.json (npm) y Cargo.lock."""
    import json
    import tomllib
    from pathlib import Path
    salida: dict[str, dict[str, str]] = {"npm": {}, "cargo": {}}
    raiz = Path(directorio) if directorio else None
    if raiz is None or not raiz.is_dir():
        return salida
    carpetas = [raiz] + [c for c in sorted(raiz.iterdir()) if c.is_dir() and not c.name.startswith(".")
                         and c.name not in ("node_modules", "target")]
    for carpeta in carpetas:
        lock = carpeta / "package-lock.json"
        if lock.is_file():
            try:
                datos = json.loads(lock.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                datos = {}
            for clave, info in (datos.get("packages") or {}).items():
                if clave.startswith("node_modules/") and isinstance(info, dict) and info.get("version"):
                    nombre = clave[len("node_modules/"):]
                    if "/node_modules/" not in nombre:
                        salida["npm"].setdefault(nombre, str(info["version"]))
            for nombre, info in (datos.get("dependencies") or {}).items():  # lockfile v1
                if isinstance(info, dict) and info.get("version"):
                    salida["npm"].setdefault(nombre, str(info["version"]))
        lock = carpeta / "Cargo.lock"
        if lock.is_file():
            try:
                datos = tomllib.loads(lock.read_text(encoding="utf-8"))
            except (OSError, tomllib.TOMLDecodeError):
                datos = {}
            for paquete in datos.get("package") or []:
                if isinstance(paquete, dict) and paquete.get("name") and paquete.get("version"):
                    salida["cargo"].setdefault(str(paquete["name"]), str(paquete["version"]))
    return salida


def _parecido(nombre: str, conocidos: tuple[str, ...]) -> str | None:
    n = nombre.lower()
    if n in conocidos:
        return None
    mejor, ratio = None, 0.0
    for c in conocidos:
        r = difflib.SequenceMatcher(None, n, c).ratio()
        if r > ratio:
            mejor, ratio = c, r
    return mejor if ratio >= 0.85 else None


def _creado_hace_dias(ecosistema: str, nombre: str, cliente) -> int | None:
    """Días desde que el paquete apareció en su registro (npm o crates.io), o None si no se pudo saber."""
    from datetime import datetime, timezone
    from urllib.parse import quote
    if ecosistema == "npm":
        url = f"https://registry.npmjs.org/{quote(nombre, safe='@')}"
    else:
        url = f"https://crates.io/api/v1/crates/{quote(nombre)}"
    try:
        r = cliente.get(url, timeout=TIEMPO_LIMITE, headers={"User-Agent": "neutron-dependencias"})
        if hasattr(r, "raise_for_status"):
            r.raise_for_status()
        datos = r.json()
        creado = (datos.get("time") or {}).get("created") if ecosistema == "npm" else \
            (datos.get("crate") or {}).get("created_at")
        fecha = datetime.fromisoformat(str(creado).replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001 — sin red, sin registro o formato raro: no se adivina
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - fecha).days


def revisar(lineas: list[str], cliente=None, consultar_red: bool = True, directorio=None) -> dict:
    """Revisa líneas de dependencias: vulnerabilidades y nombres parecidos. Con consultar_red=False (proyecto
    solo_local: ni los nombres de sus paquetes salen de la máquina) solo se miran los nombres parecidos.
    Las líneas «npm: nombre@versión» y «cargo: nombre versión» (las de puente/ecosistemas) se revisan en su
    ecosistema; con `directorio`, su versión exacta sale del lockfile."""
    paquetes: list[tuple] = []
    vistos: set[tuple] = set()
    otros: list[tuple[str, str, str, str]] = []
    for linea in lineas:
        otro = _parsear_otro(linea)
        if otro:
            if otro not in otros:
                otros.append(otro)
            continue
        parseado = parsear(linea)
        if parseado and parseado not in vistos:
            vistos.add(parseado)
            paquetes.append(parseado)

    alertas: list[str] = []
    sin_red = False
    # Sin versión exacta OSV devuelve las vulnerabilidades de TODAS las versiones (en vivo, 2026-11-12, «httpx>=0.27»
    # daba 2 de versiones viejas): no se consulta; se pide fijar la versión para poder auditarla.
    for nombre, version in paquetes:
        if not version:
            alertas.append(f"{nombre} no tiene versión fija (==): fíjala para poder revisar sus vulnerabilidades")

    # npm y Cargo: la versión exacta la fija el lockfile.
    bloqueadas = versiones_bloqueadas(directorio) if otros else {"npm": {}, "cargo": {}}
    sin_lock = set()
    for prefijo, nombre, spec, exacta in otros:
        version = bloqueadas[prefijo].get(nombre, "") or exacta
        if version:
            paquetes.append((nombre, version, _OSV[prefijo]))
        elif not bloqueadas[prefijo]:
            if prefijo not in sin_lock:
                sin_lock.add(prefijo)
                lock = "package-lock.json" if prefijo == "npm" else "Cargo.lock"
                alertas.append(f"{prefijo}: no hay {lock}: sin él no se sabe qué versión se instala ni se puede "
                               "revisar (guárdalo en el proyecto)")
            paquetes.append((nombre, "", _OSV[prefijo]))
        else:
            alertas.append(f"{nombre} ({prefijo}) no aparece en el lockfile: actualízalo para fijar qué se instala")
            paquetes.append((nombre, "", _OSV[prefijo]))

    fijos = [p for p in paquetes if p[1]]
    if not consultar_red:
        fijos = []
        if paquetes:
            alertas.append("proyecto solo_local: no se consultó OSV (revisa sus vulnerabilidades a mano)")
    try:
        encontradas = dict(zip(fijos, consultar_osv(fijos, cliente))) if fijos else {}
    except RuntimeError:
        encontradas = {}
        sin_red = True
        alertas.append("no se pudo consultar OSV: revisa a mano")

    detalle = []
    for paquete in paquetes:
        nombre, version = paquete[0], paquete[1]
        ecosistema = paquete[2] if len(paquete) > 2 else ECOSISTEMA
        ids = encontradas.get(paquete, [])
        if ecosistema == "npm":
            parecido = _parecido(nombre, CONOCIDOS_NPM)
        elif ecosistema == "crates.io":
            parecido = _parecido(nombre, CONOCIDOS_CRATES)
        else:
            parecido = parecido_a(nombre)
        detalle.append({"nombre": nombre, "version": version, "ecosistema": ecosistema,
                        "vulnerabilidades": list(ids), "parecido_a": parecido})
        if ids:
            alertas.append(_alerta_vulnerabilidades(nombre, version, ids))
        if parecido:
            alertas.append(f"{nombre} se parece a {parecido}: ¿error de escritura o paquete falso?")

    # Paquetes recién creados (npm y crates.io): solo con red y si OSV respondió.
    if consultar_red and not sin_red:
        red = cliente if cliente is not None and hasattr(cliente, "get") else (httpx if cliente is None else None)
        for paquete in paquetes:
            if red is None or len(paquete) < 3:
                continue
            dias = _creado_hace_dias(paquete[2], paquete[0], red)
            if dias is not None and dias < NUEVO_DIAS:
                alertas.append(f"{paquete[0]} se publicó hace {dias} día(s): un paquete tan nuevo puede ser una "
                               "imitación; confirma que es el que buscas")

    return {"paquetes": detalle, "alertas": alertas, "sin_red": sin_red}
