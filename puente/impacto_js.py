"""impacto_js.py — ¿quién usa este archivo o esta función? (JavaScript/TypeScript)

Versión JS de impacto.py: responde sin modelo, sin red y sin ejecutar nada. Lee el
texto y resuelve solo los imports relativos por expresiones regulares; lo que no se
puede seguir (un require o un import dinámico con variable) va a "sin_verificar".
"""

import os
import posixpath
import re
import subprocess
from pathlib import Path

EXTENSIONES = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".mts", ".cts")

# Carpetas que no se recorren (se saltan completas).
_SALTAR = {"node_modules", "dist", "build", ".git", "coverage", ".next", "out", "worktrees"}

_MOTIVO_DINAMICO = "import dinámico que no se puede seguir sin correr el código ({archivo}:{linea})"

# --- Lectura de texto -------------------------------------------------------

_RE_IMPORT_FROM = re.compile(r"(?m)^[ \t]*import\s+([^'\";]*?)\s+from\s+(['\"])([^'\"]+)\2")
_RE_IMPORT_SOLA = re.compile(r"(?m)^[ \t]*import\s+(?!\()(['\"])([^'\"]+)\1")
_RE_EXPORT_FROM = re.compile(r"(?m)^[ \t]*export\s+([^'\";]*?)\s+from\s+(['\"])([^'\"]+)\2")
_RE_CONST_REQUIRE = re.compile(
    r"(?m)^[ \t]*(?:export\s+)?(?:const|let|var)\s+"
    r"([A-Za-z_$][\w$]*|\{[^}]*\})\s*=\s*require\s*\(\s*(['\"])([^'\"]+)\2\s*\)"
)
_RE_REQUIRE_LIT = re.compile(r"(?<![\w$.])require\s*\(\s*(['\"])([^'\"]+)\1\s*\)")
_RE_DINAMICO_LIT = re.compile(r"(?<![\w$.])import\s*\(\s*(['\"])([^'\"]+)\1\s*\)")
_RE_REQUIRE = re.compile(r"(?<![\w$.])require\s*\(\s*([^)]*?)\s*\)")
_RE_DINAMICO = re.compile(r"(?<![\w$.])import\s*\(\s*([^)]*?)\s*\)")

_RE_CLASE = re.compile(r"(?m)^[ \t]*(?:export\s+)?(?:default\s+)?class\s+([A-Za-z_$][\w$]*)")
_RE_FUNCION = re.compile(
    r"(?m)^[ \t]*(export\s+)?(default\s+)?(async\s+)?"
    r"function\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(([^)]*)\)"
)
_RE_VAR = re.compile(
    r"(?m)^[ \t]*(export\s+)?(const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*"
    r"(async\s+)?(function\s*\*?\s*)?\(([^)]*)\)\s*(=>)?"
)


def _sin_comentarios(fuente: str) -> str:
    """Quita // y /* */ respetando cadenas y conservando los saltos de línea (y sus números)."""
    salida: list[str] = []
    i, n = 0, len(fuente)
    cadena: str | None = None
    while i < n:
        c = fuente[i]
        if cadena:
            salida.append(c)
            if c == "\\" and i + 1 < n:
                salida.append(fuente[i + 1])
                i += 2
                continue
            if c == cadena:
                cadena = None
            i += 1
            continue
        if c in "'\"`":
            cadena = c
            salida.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n:
            if fuente[i + 1] == "/":
                fin = fuente.find("\n", i)
                if fin == -1:
                    break
                salida.append("\n")
                i = fin + 1
                continue
            if fuente[i + 1] == "*":
                fin = fuente.find("*/", i + 2)
                bloque = fuente[i:fin + 2] if fin != -1 else fuente[i:]
                salida.append("".join("\n" if ch == "\n" else " " for ch in bloque))
                i = fin + 2 if fin != -1 else n
                continue
        salida.append(c)
        i += 1
    return "".join(salida)


def _linea_de(texto: str, pos: int) -> int:
    return texto.count("\n", 0, pos) + 1


def _norm(ruta: str) -> str:
    limpio = posixpath.normpath(str(ruta).replace("\\", "/").strip())
    return limpio[2:] if limpio.startswith("./") else limpio


def _se_salta(nombre: str) -> bool:
    return nombre in _SALTAR or nombre.startswith(".venv")


def _de_git(repo: Path) -> list[str] | None:
    try:
        r = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    return [p for p in r.stdout.decode("utf-8", "replace").split("\0") if p]


def archivos(repo: Path) -> list[str]:
    """Rutas relativas con «/» de los archivos con EXTENSIONES, sin carpetas que no interesan."""
    repo = Path(repo)
    rutas: list[str] = []
    de_git = _de_git(repo)
    if de_git is not None:
        for bruta in de_git:
            rel = bruta.replace("\\", "/")
            if any(_se_salta(p) for p in rel.split("/")[:-1]):
                continue
            if rel.endswith(EXTENSIONES):
                rutas.append(rel)
    else:
        for raiz, dirs, nombres in os.walk(str(repo)):
            dirs[:] = [d for d in dirs if not _se_salta(d)]
            for nombre in nombres:
                if nombre.endswith(EXTENSIONES):
                    rutas.append((Path(raiz) / nombre).relative_to(repo).as_posix())
    return sorted(set(rutas))


# --- Resolución de imports --------------------------------------------------

def _relativo(spec: str) -> bool:
    return spec.startswith("./") or spec.startswith("../")


def _candidatos(base: str, spec: str):
    ruta = _norm(posixpath.join(base, spec))
    yield ruta
    for ext in EXTENSIONES:
        yield ruta + ext
    for ext in EXTENSIONES:
        yield _norm(ruta + "/index" + ext)
    # ESM de TypeScript: './x.js' puede ser el fuente './x.ts'.
    if ruta.endswith(".js"):
        yield ruta[:-3] + ".ts"
        yield ruta[:-3] + ".tsx"


def _resolver(repo: Path, desde_rel: str, spec: str, conocidos: set[str]) -> str | None:
    base = posixpath.dirname(desde_rel)
    for candidato in _candidatos(base, spec):
        if candidato in conocidos:
            return candidato
        try:
            if (repo / candidato).is_file():
                return candidato
        except OSError:
            pass
    return None


# --- Cláusulas de import ----------------------------------------------------

def _nombres(texto: str, destino: dict[str, str]) -> None:
    interior = texto.strip()
    if interior.startswith("{"):
        interior = interior[1:]
    if interior.endswith("}"):
        interior = interior[:-1]
    for parte in interior.split(","):
        m = re.fullmatch(
            r"\s*([A-Za-z_$][\w$]*)\s*(?:(?:as|:)\s*([A-Za-z_$][\w$]*))?\s*", parte
        )
        if m:
            destino[m.group(2) or m.group(1)] = m.group(1)


def _parse_clausula(clausula: str) -> tuple[set[str], dict[str, str], str | None]:
    """Devuelve (alias del módulo, nombres locales -> importado, nombre del default)."""
    texto = re.sub(r"\s+", " ", clausula).strip()
    espacios: set[str] = set()
    nombrados: dict[str, str] = {}
    defecto: str | None = None
    if not texto:
        return espacios, nombrados, defecto
    if texto.startswith("*"):
        m = re.match(r"\*\s*as\s+([A-Za-z_$][\w$]*)", texto)
        if m:
            espacios.add(m.group(1))
        return espacios, nombrados, defecto
    if texto.startswith("{"):
        _nombres(texto, nombrados)
        return espacios, nombrados, defecto
    primero = texto.split(",", 1)[0].strip()
    if re.fullmatch(r"[A-Za-z_$][\w$]*", primero):
        defecto = primero
        resto = texto[len(primero):].strip()
        if resto.startswith(","):
            resto = resto[1:].strip()
        if resto.startswith("{"):
            _nombres(resto, nombrados)
        elif resto.startswith("*"):
            m = re.match(r"\*\s*as\s+([A-Za-z_$][\w$]*)", resto)
            if m:
                espacios.add(m.group(1))
    return espacios, nombrados, defecto


def _eventos(txt: str) -> list[dict]:
    eventos: list[dict] = []
    for m in _RE_IMPORT_FROM.finditer(txt):
        espacios, nombrados, defecto = _parse_clausula(m.group(1))
        eventos.append({"linea": _linea_de(txt, m.start()), "spec": m.group(3),
                        "espacios": espacios, "nombrados": nombrados, "defecto": defecto})
    for m in _RE_IMPORT_SOLA.finditer(txt):
        eventos.append({"linea": _linea_de(txt, m.start()), "spec": m.group(2),
                        "espacios": set(), "nombrados": {}, "defecto": None})
    for m in _RE_EXPORT_FROM.finditer(txt):
        eventos.append({"linea": _linea_de(txt, m.start()), "spec": m.group(3),
                        "espacios": set(), "nombrados": {}, "defecto": None})
    for m in _RE_CONST_REQUIRE.finditer(txt):
        lhs = m.group(1)
        espacios: set[str] = set()
        nombrados: dict[str, str] = {}
        if lhs.startswith("{"):
            _nombres(lhs, nombrados)
        else:
            espacios.add(lhs)
        eventos.append({"linea": _linea_de(txt, m.start()), "spec": m.group(3),
                        "espacios": espacios, "nombrados": nombrados, "defecto": None})
    for m in _RE_REQUIRE_LIT.finditer(txt):
        eventos.append({"linea": _linea_de(txt, m.start()), "spec": m.group(2),
                        "espacios": set(), "nombrados": {}, "defecto": None})
    for m in _RE_DINAMICO_LIT.finditer(txt):
        eventos.append({"linea": _linea_de(txt, m.start()), "spec": m.group(2),
                        "espacios": set(), "nombrados": {}, "defecto": None})
    return eventos


def _dinamicos(txt: str) -> list[int]:
    """Líneas de require(...) o import(...) cuyo argumento no es un literal."""
    lineas = set()
    for patron in (_RE_REQUIRE, _RE_DINAMICO):
        for m in patron.finditer(txt):
            arg = m.group(1).strip()
            if arg and not arg.startswith(("'", '"')):
                lineas.add(_linea_de(txt, m.start()))
    return sorted(lineas)


def _nombres_default(fuente: str) -> set[str]:
    txt = _sin_comentarios(fuente or "")
    nombres: set[str] = set()
    m = re.search(
        r"\bexport\s+default\s+(?:async\s+)?(?:function|class)\s*\*?\s*([A-Za-z_$][\w$]*)", txt
    )
    if m:
        nombres.add(m.group(1))
    m = re.search(r"\bexport\s+default\s+([A-Za-z_$][\w$]*)\s*(?:;|\n|$)", txt)
    if m and m.group(1) not in {"function", "class", "async"}:
        nombres.add(m.group(1))
    return nombres


# --- Llamadas ---------------------------------------------------------------

def _llamadas(fuente: str, txt: str, rel: str, funcion: str, alias_modulo: set[str],
              nombrados: dict[str, str], defectos: set[str], default_names: set[str],
              lineas_import: set[int]) -> list[dict]:
    patrones = []
    for alias in alias_modulo:
        patrones.append(re.compile(
            r"(?<![\w$.])" + re.escape(alias) + r"\s*\.\s*" + re.escape(funcion) + r"\s*\("
        ))
    for local, original in nombrados.items():
        if original == funcion:
            patrones.append(re.compile(r"(?<![\w$.])" + re.escape(local) + r"\s*\("))
    if funcion in default_names or funcion == "default":
        for alias in defectos:
            patrones.append(re.compile(r"(?<![\w$.])" + re.escape(alias) + r"\s*\("))

    lineas_fuente = fuente.splitlines()
    vistas: set[int] = set()
    salida: list[dict] = []
    for patron in patrones:
        for m in patron.finditer(txt):
            linea = _linea_de(txt, m.start())
            if linea in lineas_import or linea in vistas:
                continue
            vistas.add(linea)
            codigo = lineas_fuente[linea - 1].strip()[:160] if 0 < linea <= len(lineas_fuente) else ""
            salida.append({"archivo": rel, "linea": linea, "codigo": codigo})
    return salida


# --- API --------------------------------------------------------------------

def analizar(repo: Path, ruta_obj: str, funcion: str, lista: list[str]) -> dict:
    """Quién importa `ruta_obj` y, si `funcion` no es "", quién la llama. Sin modelo ni red."""
    repo = Path(repo)
    objetivo = _norm(ruta_obj)
    funcion = (funcion or "").strip()
    conocidos = {_norm(x) for x in lista}
    conocidos.add(objetivo)

    fuente_obj = ""
    try:
        fuente_obj = (repo / objetivo).read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass
    default_names = _nombres_default(fuente_obj)

    importan: dict[str, int] = {}
    llaman: list[dict] = []
    sin_verificar: list[str] = []

    for rel in sorted(conocidos):
        if rel == objetivo:
            continue  # el objetivo no se cuenta a sí mismo
        try:
            fuente = (repo / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        txt = _sin_comentarios(fuente)

        lineas_import: set[int] = set()
        espacios: set[str] = set()
        nombrados: dict[str, str] = {}
        defectos: set[str] = set()
        importa = False
        primera: int | None = None
        for ev in _eventos(txt):
            lineas_import.add(ev["linea"])
            if not _relativo(ev["spec"]):
                continue
            if _resolver(repo, rel, ev["spec"], conocidos) != objetivo:
                continue
            importa = True
            if primera is None or ev["linea"] < primera:
                primera = ev["linea"]
            espacios.update(ev["espacios"])
            nombrados.update(ev["nombrados"])
            if ev["defecto"]:
                defectos.add(ev["defecto"])

        if importa:
            importan[rel] = primera if primera is not None else 1
        for linea in _dinamicos(txt):
            sin_verificar.append(_MOTIVO_DINAMICO.format(archivo=rel, linea=linea))
        if importa and funcion:
            llaman.extend(_llamadas(fuente, txt, rel, funcion, espacios | defectos,
                                    nombrados, defectos, default_names, lineas_import))

    resultado = {
        "importan": [{"archivo": a, "linea": l} for a, l in sorted(importan.items())],
        "llaman": sorted(llaman, key=lambda x: (x["archivo"], x["linea"])),
        "pruebas": [],
        "sin_verificar": sorted(set(sin_verificar)),
    }
    pruebas: list[str] = []
    for x in resultado["importan"] + resultado["llaman"]:
        if es_prueba(x["archivo"]) and x["archivo"] not in pruebas:
            pruebas.append(x["archivo"])
    resultado["pruebas"] = sorted(pruebas)
    return resultado


def _params(texto: str) -> str:
    limpio = re.sub(r"\s+", " ", texto).strip()
    return re.sub(r"\s*,\s*", ", ", limpio)


def firmas(fuente: str) -> dict[str, str]:
    """Funciones de nivel superior: nombre -> firma normalizada, sin el cuerpo."""
    txt = _sin_comentarios(fuente or "")
    salida: dict[str, str] = {}

    for m in _RE_CLASE.finditer(txt):
        salida[m.group(1)] = "class " + m.group(1)

    for m in _RE_FUNCION.finditer(txt):
        partes = []
        if m.group(1):
            partes.append("export")
        if m.group(2):
            partes.append("default")
        if m.group(3):
            partes.append("async")
        partes.append("function")
        nombre = m.group(4)
        salida[nombre] = " ".join(partes) + " " + nombre + "(" + _params(m.group(5)) + ")"

    for m in _RE_VAR.finditer(txt):
        partes = []
        if m.group(1):
            partes.append("export")
        partes.extend([m.group(2), m.group(3)])
        firma = " ".join(partes) + " ="
        if m.group(4):
            firma += " " + m.group(4).strip()
        if m.group(5):
            firma += " function"
        firma += " (" + _params(m.group(6)) + ")"
        if m.group(7):
            firma += " =>"
        salida[m.group(3)] = firma

    return salida


def es_prueba(rel: str) -> bool:
    """True si está en test/, tests/ o __tests__/, o el nombre lleva .test. / .spec."""
    partes = str(rel).replace("\\", "/").split("/")
    if any(p in {"test", "tests", "__tests__"} for p in partes[:-1]):
        return True
    return re.search(r"\.(test|spec)\.[^./]+$", partes[-1]) is not None
