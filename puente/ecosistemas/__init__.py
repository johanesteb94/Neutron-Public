"""Adaptadores de ecosistema: una interfaz común para detectar, preparar, probar y verificar proyectos de cualquier
tecnología (el dueño, 2026-11-24, tablero #130; criticado por Gemini, DeepSeek, ChatGPT, Nemotron y MiniMax).

Regla: **cada proyecto administra sus propias dependencias y herramientas** (lockfile, versión del runtime, sus
scripts); Neutron solo las coordina y supervisa. De ahí salen las demás:
- se detecta por ARCHIVOS, nunca con un modelo (uv.lock → Python, package-lock.json → Node, Cargo.lock → Rust…);
- el comando de pruebas lo declara el proyecto (su perfil en proyectos.yaml o un script suyo, como «test» en
  package.json); un modelo nunca lo inventa. Sin comando declarado, se dice en palabras simples y no se adivina;
- preparar no ejecuta código de terceros: nada de scripts de instalación (postinstall, build.rs) al preparar;
- cada dependencia nueva, de cualquier ecosistema, se aprueba antes de integrar;
- antes de preparar se revisa qué le falta al equipo (Node, Cargo…) y se dice cómo conseguirlo;
- Android es la excepción honesta a «preparar no ejecuta código de terceros»: Gradle evalúa los scripts del
  proyecto, así que se corre solo con el wrapper fijado por sha256 y la verificación después va sin red.

Un proyecto puede tener varios ecosistemas (monorepo: un frontend en Node y un backend en Python): se detectan todos.
Cualquier otra tecnología (COBOL, C++, Java…) entra por el adaptador genérico: su perfil dice cómo se prepara
(`entorno`), cómo se prueba (`verificacion`) y qué archivos de dependencias vigilar (`dependencias`).

Cada adaptador es un módulo de esta carpeta con:
    NOMBRE: str
    detectar(carpeta: Path) -> Deteccion | None
    faltantes(carpeta: Path) -> list[str]          # lo que le falta al equipo, en palabras simples
    preparar(repo: Path, destino: Path) -> dict    # {modo, segundos, detalle}; sin scripts de terceros
    comando_pruebas(carpeta: Path) -> list[str] | None   # solo lo que el proyecto declara
    dependencias_nuevas(directorio: Path, base: str) -> list[str]
"""

from __future__ import annotations

import importlib
import time
from dataclasses import dataclass, field
from pathlib import Path

# El orden importa: el primero que reconoce la carpeta raíz decide el «principal». estatico va al final (cualquier
# proyecto web tiene un index.html) y generico no detecta: solo actúa con el perfil.
ADAPTADORES = ("python", "node", "rust", "android", "estatico")
SUBCARPETAS_MAX = 2   # monorepos: también se mira un par de niveles abajo, sin entrar a lo que git ignora
IGNORAR = {".git", ".venv", "venv", "node_modules", "target", "dist", "build", "__pycache__", ".neutron",
           "worktrees", "datos", ".pytest-tmp", ".gradle"}


@dataclass
class Deteccion:
    ecosistema: str
    carpeta: str = "."                       # relativa a la raíz del proyecto
    manifiestos: list[str] = field(default_factory=list)
    lockfile: str = ""
    gestor: str = ""                         # npm, pnpm, yarn, uv, cargo…

    def como_dict(self) -> dict:
        return {"ecosistema": self.ecosistema, "carpeta": self.carpeta, "manifiestos": self.manifiestos,
                "lockfile": self.lockfile, "gestor": self.gestor}


def adaptador(nombre: str):
    """El módulo del adaptador, o None si no existe (todavía) en esta versión."""
    try:
        return importlib.import_module(f"{__name__}.{nombre}")
    except ModuleNotFoundError:
        return None


def _carpetas(raiz: Path):
    yield raiz, 0
    pendientes = [(raiz, 0)]
    while pendientes:
        actual, nivel = pendientes.pop(0)
        if nivel >= SUBCARPETAS_MAX:
            continue
        try:
            hijas = sorted(p for p in actual.iterdir() if p.is_dir() and p.name not in IGNORAR
                           and not p.name.startswith("."))
        except OSError:
            continue
        for hija in hijas:
            yield hija, nivel + 1
            pendientes.append((hija, nivel + 1))


def detectar(raiz) -> list[Deteccion]:
    """Todos los ecosistemas del proyecto, la raíz primero. Solo archivos: no ejecuta nada."""
    raiz = Path(raiz)
    hallados: list[Deteccion] = []
    for carpeta, nivel in _carpetas(raiz):
        for nombre in ADAPTADORES:
            mod = adaptador(nombre)
            if mod is None:
                continue
            if nombre == "estatico" and (hallados or nivel):
                continue  # un index.html junto a otro ecosistema es parte de ese, no un proyecto aparte
            try:
                d = mod.detectar(carpeta)
            except OSError:
                d = None
            if d:
                d.carpeta = "." if carpeta == raiz else carpeta.relative_to(raiz).as_posix()
                hallados.append(d)
                break  # una carpeta, un ecosistema
    return hallados


def faltantes(raiz) -> list[str]:
    """Lo que le falta a este equipo para trabajar el proyecto, en palabras simples (sin repetir)."""
    raiz, salida = Path(raiz), []
    for d in detectar(raiz):
        mod = adaptador(d.ecosistema)
        for f in (mod.faltantes(raiz / d.carpeta) if mod else []):
            if f not in salida:
                salida.append(f)
    return salida


def preparar(repo, destino, perfil: dict | None = None) -> dict:
    """Prepara la copia de trabajo de una tarea. Con `entorno` en el perfil, manda el perfil (adaptador genérico),
    como siempre. Si no, cada ecosistema detectado prepara lo suyo. Devuelve el resultado del principal con la forma
    de siempre ({modo, segundos, detalle}) y, en «ecosistemas», el de cada uno."""
    repo, destino, perfil = Path(repo), Path(destino), perfil or {}
    if perfil.get("entorno"):
        from . import generico
        r = generico.preparar(repo, destino, perfil["entorno"])
        return r | {"ecosistemas": [{"ecosistema": "generico", "carpeta": "."} | r]}
    inicio, resultados = time.time(), []
    detecciones = detectar(destino)
    if not any(d.ecosistema == "python" and d.carpeta == "." for d in detecciones) and (repo / ".venv").is_dir():
        # Un proyecto con .venv y sin requirements ni pyproject: Python decide, como siempre (copia su entorno).
        detecciones.insert(0, Deteccion("python", gestor="uv"))
    for d in detecciones:
        mod = adaptador(d.ecosistema)
        if mod is None:
            continue
        sub = "." if d.carpeta == "." else d.carpeta
        try:
            r = mod.preparar(repo / sub, destino / sub)
        except Exception as e:  # noqa: BLE001 — un ecosistema que falla no tumba a los demás
            r = {"modo": "fallo", "segundos": 0, "detalle": f"{type(e).__name__}: {e}"[:300]}
        resultados.append(d.como_dict() | r)
    python = next((r for r in resultados if r["ecosistema"] == "python" and r["carpeta"] == "."), None)
    principal = python or next(iter(resultados), None) or {"modo": "ninguno", "detalle": ""}
    return {"modo": principal["modo"], "segundos": round(time.time() - inicio, 1),
            "detalle": principal.get("detalle", ""), "ecosistemas": resultados}


def comando_pruebas(raiz, perfil: dict | None = None) -> tuple[str, str]:
    """(comando, origen). Origen: «perfil» (proyectos.yaml), «proyecto» (un script que el proyecto declara) o «» si
    no hay ninguno declarado. Nunca se inventa: sin comando, la verificación se dice «sin pruebas configuradas»."""
    perfil = perfil or {}
    if perfil.get("verificacion"):
        return perfil["verificacion"], "perfil"
    raiz = Path(raiz)
    for d in detectar(raiz):
        mod = adaptador(d.ecosistema)
        argv = mod.comando_pruebas(raiz / d.carpeta) if mod else None
        if argv:
            comando = " ".join(f'"{a}"' if " " in a else a for a in argv)
            return (comando if d.carpeta == "." else f'cd /d "{d.carpeta}" && {comando}'), "proyecto"
    return "", ""


def dependencias_nuevas(directorio, base: str, perfil: dict | None = None) -> list[str]:
    """Lo que la tarea agregó a las dependencias de CUALQUIER ecosistema del proyecto, para aprobarlo antes de
    integrar (instalar ejecuta código de terceros). Python va sin prefijo, como siempre; los demás con el suyo
    («npm: express@4.21.0», «cargo: serde 1.0»)."""
    if not base:
        return []
    directorio, nuevas = Path(directorio), []
    detecciones = detectar(directorio)
    if perfil and perfil.get("dependencias"):
        detecciones.append(Deteccion("generico"))
    for d in detecciones:
        mod = adaptador(d.ecosistema)
        if mod is None:
            continue
        if d.ecosistema == "generico":
            lineas = mod.dependencias_nuevas(directorio, base, perfil.get("dependencias") or [])
        else:
            lineas = mod.dependencias_nuevas(directorio / d.carpeta, base)
        nuevas += [l for l in lineas if l not in nuevas]
    return nuevas


def resumen(raiz) -> str:
    """Una línea para la bitácora o el panel: «python (uv) · node en web/ (pnpm)»."""
    partes = []
    for d in detectar(raiz):
        donde = "" if d.carpeta == "." else f" en {d.carpeta}/"
        partes.append(f"{d.ecosistema}{donde}" + (f" ({d.gestor})" if d.gestor else ""))
    return " · ".join(partes) or "sin ecosistema reconocido"
