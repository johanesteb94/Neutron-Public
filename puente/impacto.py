"""impacto.py — ¿qué pasa si cambio X?

Responde sin modelo y sin red, para un proyecto Python: quién importa y llama a un
módulo o función, qué pruebas lo cubren, qué rutas del panel y herramientas MCP
dependen, qué tablas toca, qué decisiones (ADR) y lecciones lo nombran, y qué no se
pudo comprobar. Después del cambio, comparar() contrasta lo planeado con los archivos
que de verdad cambiaron.

Guía: la skill change-impact de ECC (MIT): probar la superficie de impacto con
dependencias reales (no adivinar por nombres de carpetas), marcar lo desconocido como
sin verificar, y al terminar comparar el plan con el diff real.
"""

import ast
import os
import re
from pathlib import Path

# Carpetas que no se recorren (se saltan completas).
_SALTAR = {".git", ".venv", "venv", "worktrees", "dist", "build", "node_modules",
           "historial", "__pycache__"}

_METODOS = {"GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"}

_PATRONES_TABLA = (
    re.compile(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][\w]*)", re.I),
    re.compile(r"ALTER\s+TABLE\s+([A-Za-z_][\w]*)", re.I),
    re.compile(r"INSERT\s+INTO\s+([A-Za-z_][\w]*)", re.I),
    re.compile(r"\bUPDATE\s+([A-Za-z_][\w]*)"),
    re.compile(r"\bFROM\s+([A-Za-z_][\w]*)"),
)

_MOTIVO_DINAMICO = ("hay imports o accesos dinámicos que no se pueden seguir sin "
                    "correr el código ({archivo}:{linea})")


def _modulo_de(rel: str) -> str:
    """'puente/llamados.py' -> 'puente.llamados'; un __init__ se quita del nombre."""
    rel = rel.replace("\\", "/")
    if rel.endswith(".py"):
        rel = rel[:-3]
    partes = [p for p in rel.split("/") if p]
    if partes and partes[-1] == "__init__":
        partes = partes[:-1]
    return ".".join(partes)


def _paquete_dir(modulo: str) -> list[str]:
    """El paquete de la carpeta donde vive el módulo (para resolver imports relativos)."""
    partes = modulo.split(".")
    if partes and partes[-1] == "__init__":
        partes = partes[:-1]
    return partes[:-1]


def _se_salta(nombre: str) -> bool:
    return nombre in _SALTAR or nombre.startswith(".venv-")


def _de_git(repo: Path) -> list[Path] | None:
    """Los .py que git conoce (con seguimiento y nuevos sin ignorar), o None si no es un repo de git. En la carpeta de
    Neutron recorrerlo todo tardaba más de 2 minutos (cache-uv, releases, datos): git ya sabe qué es código."""
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(repo), "ls-files", "-z", "--cached", "--others", "--exclude-standard",
                            "--", "*.py"], capture_output=True, timeout=30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    rutas = [repo / p for p in r.stdout.decode("utf-8", "replace").split("\0") if p]
    return [p for p in rutas if p.is_file() and not any(_se_salta(parte) for parte in p.relative_to(repo).parts[:-1])]


def _archivos_py(repo: Path):
    """Los .py del repo, sin entrar en carpetas que no interesan (ni .venv-*). En un repo de git, los que git conoce."""
    de_git = _de_git(repo)
    if de_git is not None:
        yield from de_git
        return
    for raiz, dirs, archivos in os.walk(str(repo)):
        dirs[:] = [d for d in dirs if not _se_salta(d)]
        for nombre in archivos:
            if nombre.endswith(".py"):
                yield Path(raiz) / nombre


def _separar(objetivo: str) -> tuple[str, str]:
    """'puente/x.py' -> (ruta, ''); 'puente/x.py:f' -> (ruta, 'f')."""
    if ":" in objetivo:
        ruta, posible = objetivo.rsplit(":", 1)
        if re.fullmatch(r"[A-Za-z_]\w*", posible):
            return ruta, posible
    return objetivo, ""


def _dotted(nodo) -> str:
    """Reconstruye 'a.b.c' a partir de un Name o una cadena de Attribute."""
    if isinstance(nodo, ast.Name):
        return nodo.id
    if isinstance(nodo, ast.Attribute):
        base = _dotted(nodo.value)
        return f"{base}.{nodo.attr}" if base else nodo.attr
    return ""


def _eventos_import(nodo, dir_pkg: list[str]) -> list[dict]:
    """Las lecturas posibles de un import: (módulo, alias, nombre traído).

    Cada `from S import nombre` se lee de dos formas: «nombre» viene del módulo S, o
    «nombre» es el submódulo S.nombre. El que importa y llama decide cuál encaja.
    """
    eventos = []
    if isinstance(nodo, ast.Import):
        for a in nodo.names:
            eventos.append({"modulo": a.name, "alias": a.asname or a.name, "nombre": None})
    elif isinstance(nodo, ast.ImportFrom):
        level = nodo.level
        if level == 0:
            base = nodo.module or ""
        else:
            base_parts = dir_pkg[: len(dir_pkg) - (level - 1)] if level > 1 else dir_pkg
            base = ".".join(base_parts + nodo.module.split(".")) if nodo.module else ".".join(base_parts)
        for a in nodo.names:
            alias = a.asname or a.name
            if a.name == "*":
                eventos.append({"modulo": base, "alias": "*", "nombre": None})
            else:
                eventos.append({"modulo": base, "alias": alias, "nombre": a.name})
                eventos.append({"modulo": (base + "." + a.name).strip("."), "alias": alias, "nombre": None})
    return eventos


def _linea(lineas: list[str], numero: int) -> str:
    if 1 <= numero <= len(lineas):
        return lineas[numero - 1].strip()[:120]
    return ""


def _prefijo_de(call) -> str:
    for kw in call.keywords:
        if kw.arg == "prefix" and isinstance(kw.value, ast.Constant):
            return str(kw.value.value)
    return ""


def _rutas_de(arbol, rel: str) -> list[dict]:
    """Las rutas HTTP del archivo: junta el prefix del APIRouter con el camino."""
    prefijos = {}
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.Assign):
            continue
        v = nodo.value
        if not isinstance(v, ast.Call) or not isinstance(v.func, ast.Name):
            continue
        if v.func.id == "APIRouter":
            prefijo = _prefijo_de(v)
        elif v.func.id == "FastAPI":
            prefijo = ""
        else:
            continue
        for t in nodo.targets:
            if isinstance(t, ast.Name):
                prefijos[t.id] = prefijo
    rutas = []
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in nodo.decorator_list:
            if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                continue
            metodo = dec.func.attr.upper()
            if metodo not in _METODOS:
                continue
            var = _dotted(dec.func.value)
            if var not in prefijos:
                continue
            camino = str(dec.args[0].value) if dec.args and isinstance(dec.args[0], ast.Constant) else ""
            usa = {n.id for n in ast.walk(nodo) if isinstance(n, ast.Name)}
            rutas.append({"metodo": metodo, "ruta": prefijos[var] + camino,
                          "archivo": rel, "linea": dec.lineno, "usa": usa})
    return rutas


def _menciona(texto: str, aliases, funcion: str) -> bool:
    for a in aliases:
        if re.search(r"\b" + re.escape(a) + r"\b", texto):
            return True
    return bool(funcion) and bool(re.search(r"\b" + re.escape(funcion) + r"\b", texto))


def _herramientas_de(arbol, fuente: str, aliases, funcion: str) -> list[dict]:
    """Funciones `async def` con @herramienta cuyo cuerpo menciona el módulo o la función."""
    salida = []
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.AsyncFunctionDef):
            continue
        if not any(isinstance(d, ast.Name) and d.id == "herramienta" for d in nodo.decorator_list):
            continue
        # Por el código, no por el texto (Claude, 2026-11-17): con la función «revisar» salían todas las herramientas
        # que dicen «revisar» en su descripción. Cuenta si usa el módulo por su alias y, con función, si la llama.
        nombres = {n.id for n in ast.walk(nodo) if isinstance(n, ast.Name)}
        llamadas = {n.func.attr for n in ast.walk(nodo) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and _dotted(n.func.value) in aliases}
        usa_modulo = bool(nombres & set(aliases))
        if (funcion and (funcion in llamadas or funcion in nombres)) or (not funcion and usa_modulo):
            salida.append({"nombre": nodo.name, "linea": nodo.lineno})
    return salida


def _tablas_de(fuente: str) -> list[str]:
    """Los nombres de tabla que el texto SQL del archivo objetivo menciona."""
    nombres = []
    for patron in _PATRONES_TABLA:
        for m in patron.finditer(fuente):
            nombre = m.group(1).strip("`\"'[]")
            if nombre and nombre not in nombres:
                nombres.append(nombre)
    return nombres


def _analizar_archivo(ruta: Path, rel: str, modulo_objetivo: str, funcion: str) -> dict:
    info = {"importa": False, "linea_import": None, "aliases": set(), "nombres": set(),
            "llamadas": [], "motivos": [], "rutas": [], "herramientas": []}
    try:
        fuente = ruta.read_text(encoding="utf-8", errors="replace")
        arbol = ast.parse(fuente)
    except (SyntaxError, ValueError):
        info["motivos"].append(f"no se pudo analizar {rel}: error de sintaxis")
        return info
    except OSError:
        info["motivos"].append(f"no se pudo leer {rel}")
        return info

    lineas = fuente.splitlines()
    dir_pkg = _paquete_dir(_modulo_de(rel))

    for nodo in ast.walk(arbol):
        if not isinstance(nodo, (ast.Import, ast.ImportFrom)):
            continue
        for ev in _eventos_import(nodo, dir_pkg):
            if ev["modulo"] != modulo_objetivo:
                continue
            info["importa"] = True
            if info["linea_import"] is None:
                info["linea_import"] = nodo.lineno
            if ev["alias"] == "*":
                continue
            if ev["nombre"]:
                info["nombres"].add(ev["nombre"])
            else:
                info["aliases"].add(ev["alias"])

    if funcion:
        for nodo in ast.walk(arbol):
            if not isinstance(nodo, ast.Call):
                continue
            f = nodo.func
            if isinstance(f, ast.Attribute) and f.attr == funcion:
                if _dotted(f.value) in info["aliases"]:
                    info["llamadas"].append({"linea": nodo.lineno, "codigo": _linea(lineas, nodo.lineno)})
            elif isinstance(f, ast.Name) and f.id == funcion and funcion in info["nombres"]:
                info["llamadas"].append({"linea": nodo.lineno, "codigo": _linea(lineas, nodo.lineno)})

    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.Call):
            continue
        f = nodo.func
        if (isinstance(f, ast.Attribute) and f.attr == "import_module"
                and isinstance(f.value, ast.Name) and f.value.id == "importlib"
                and nodo.args and not isinstance(nodo.args[0], ast.Constant)):
            info["motivos"].append(_MOTIVO_DINAMICO.format(archivo=rel, linea=nodo.lineno))
        elif (isinstance(f, ast.Name) and f.id == "getattr" and nodo.args
              and _dotted(nodo.args[0]) in info["aliases"]):
            info["motivos"].append(_MOTIVO_DINAMICO.format(archivo=rel, linea=nodo.lineno))

    info["rutas"] = _rutas_de(arbol, rel)
    # De un archivo que importa el objetivo, solo las rutas cuya función lo usa (Claude, 2026-11-17): panel.py importa
    # medio puente y salían sus 40 rutas para cualquier módulo.
    propios = info["aliases"] | info["nombres"]
    info["rutas_que_usan"] = [{k: v for k, v in rt.items() if k != "usa"} for rt in info["rutas"] if rt["usa"] & propios]
    info["rutas"] = [{k: v for k, v in rt.items() if k != "usa"} for rt in info["rutas"]]
    if Path(rel).name == "servidor_mcp.py":
        info["herramientas"] = _herramientas_de(arbol, fuente, info["aliases"] | info["nombres"], funcion)
    return info


def _es_panel(rel: str) -> bool:
    rel = rel.replace("\\", "/")
    return rel.startswith("puente/rutas/") or Path(rel).name == "panel.py"


def _decisiones(repo: Path, ruta_obj: str) -> list[dict]:
    try:
        from . import decisiones
        return [{"numero": adr["numero"], "titulo": adr["titulo"]}
                for adr in decisiones.por_archivo(repo, ruta_obj)]
    except Exception:  # no hay carpeta o no se puede leer: no se adivina
        return []


def _nombra(texto: str, ruta_obj: str, modulo: str, funcion: str) -> bool:
    t = str(texto).lower()
    if ruta_obj and ruta_obj.lower() in t:
        return True
    if modulo and modulo.lower() in t:
        return True
    if ruta_obj and Path(ruta_obj).name.lower() in t:
        return True
    return bool(funcion) and bool(re.search(r"\b" + re.escape(funcion) + r"\b", t, re.I))


def _lecciones(lecciones_por_proyecto, ruta_obj: str, modulo: str, funcion: str) -> list[str]:
    if lecciones_por_proyecto is None:
        try:
            from . import lecciones
            lecciones_por_proyecto = lecciones.listar()
        except Exception:
            lecciones_por_proyecto = {}
    salida = []
    for lista in lecciones_por_proyecto.values():
        for x in lista:
            if isinstance(x, dict) and x.get("texto") and _nombra(x["texto"], ruta_obj, modulo, funcion):
                salida.append(x["texto"])
    return salida


def _riesgo(r: dict) -> str:
    pruebas = bool(r["pruebas"])
    toca = bool(r["tablas"] or r["rutas_panel"] or r["herramientas_mcp"])
    if toca and not pruebas:
        return "alto"
    archivos = {x["archivo"] for x in r["importan"]}
    archivos.update(x["archivo"] for x in r["llaman"])
    if len(archivos) >= 3:
        return "medio"
    return "bajo"


_LENGUAJES = ("impacto_js", "impacto_rust")   # cada uno: EXTENSIONES, archivos, analizar, firmas, es_prueba


def _lenguaje(ruta: str):
    """El analizador de otro lenguaje para `ruta` (por extensión), o None si es Python o no hay analizador."""
    import importlib
    sufijo = Path(ruta).suffix.lower()
    for nombre in _LENGUAJES:
        try:
            mod = importlib.import_module(f"{__package__}.{nombre}")
        except ModuleNotFoundError:
            continue
        if sufijo in getattr(mod, "EXTENSIONES", ()):
            return mod
    return None


def _analizar_otro(mod, repo: Path, ruta_obj: str, funcion: str, resultado: dict,
                   lecciones_por_proyecto) -> dict:
    """JS/TS, Rust…: el analizador del lenguaje da importan, llaman, pruebas y lo no verificable; lo común (tablas,
    decisiones, lecciones, riesgo) se arma aquí igual que en Python."""
    try:
        r = mod.analizar(repo, ruta_obj, funcion, mod.archivos(repo))
    except Exception as exc:  # un analizador roto no tumba el informe: se dice
        r = {"sin_verificar": [f"no se pudo analizar {ruta_obj}: {exc}"]}
    for clave in ("importan", "llaman", "pruebas", "sin_verificar"):
        resultado[clave] = list(r.get(clave) or [])
    try:
        resultado["tablas"] = _tablas_de((repo / ruta_obj).read_text(encoding="utf-8", errors="replace"))
    except OSError:
        pass
    resultado["decisiones"] = _decisiones(repo, ruta_obj)
    resultado["lecciones"] = _lecciones(lecciones_por_proyecto, ruta_obj, "", funcion)
    resultado["riesgo"] = _riesgo(resultado)
    return resultado


def analizar(repo, objetivo: str, lecciones_por_proyecto: dict | None = None) -> dict:
    """Qué toca el cambio de `objetivo` (ruta relativa, o ruta:función), sin modelo ni red. Python con ast; JS/TS y
    Rust con su analizador (impacto_js, impacto_rust)."""
    repo = Path(repo)
    objetivo = str(objetivo).replace("\\", "/")
    ruta_obj, funcion = _separar(objetivo)
    otro = _lenguaje(ruta_obj)
    modulo_objetivo = "" if otro else _modulo_de(ruta_obj)

    resultado = {"objetivo": objetivo, "modulo": modulo_objetivo, "funcion": funcion,
                 "importan": [], "llaman": [], "pruebas": [], "rutas_panel": [],
                 "herramientas_mcp": [], "tablas": [], "decisiones": [], "lecciones": [],
                 "sin_verificar": [], "riesgo": "bajo"}
    if otro:
        return _analizar_otro(otro, repo, ruta_obj, funcion, resultado, lecciones_por_proyecto)

    archivos = {}
    for ruta in _archivos_py(repo):
        rel = ruta.relative_to(repo).as_posix()
        archivos[rel] = _analizar_archivo(ruta, rel, modulo_objetivo, funcion)

    if ruta_obj in archivos:
        try:
            fuente = (repo / ruta_obj).read_text(encoding="utf-8", errors="replace")
            resultado["tablas"] = _tablas_de(fuente)
        except OSError:
            pass

    for rel, info in archivos.items():
        resultado["sin_verificar"].extend(info["motivos"])
        if rel == ruta_obj:
            continue  # el objetivo no se importa a sí mismo
        if info["importa"]:
            resultado["importan"].append({"archivo": rel, "linea": info["linea_import"]})
        for llamada in info["llamadas"]:
            resultado["llaman"].append({"archivo": rel, "linea": llamada["linea"],
                                        "codigo": llamada["codigo"]})

    resultado["importan"].sort(key=lambda x: x["archivo"])
    resultado["llaman"].sort(key=lambda x: (x["archivo"], x["linea"]))

    vistos = set()
    for x in resultado["importan"] + resultado["llaman"]:
        if x["archivo"].startswith("tests/") and x["archivo"] not in vistos:
            vistos.add(x["archivo"])
            resultado["pruebas"].append(x["archivo"])
    resultado["pruebas"].sort()

    rutas = []
    if ruta_obj in archivos and _es_panel(ruta_obj):
        rutas.extend(archivos[ruta_obj]["rutas"])
    for x in resultado["importan"]:
        if _es_panel(x["archivo"]):
            rutas.extend(archivos[x["archivo"]]["rutas_que_usan"])
    visto = set()
    for rt in rutas:
        clave = (rt["metodo"], rt["ruta"], rt["archivo"], rt["linea"])
        if clave not in visto:
            visto.add(clave)
            resultado["rutas_panel"].append(rt)

    if "servidor_mcp.py" in archivos:
        resultado["herramientas_mcp"] = archivos["servidor_mcp.py"]["herramientas"]

    resultado["decisiones"] = _decisiones(repo, ruta_obj)
    resultado["lecciones"] = _lecciones(lecciones_por_proyecto, ruta_obj, modulo_objetivo, funcion)
    resultado["riesgo"] = _riesgo(resultado)
    return resultado


def _norm(p) -> str:
    return str(p).replace("\\", "/").strip().strip("/").lower()


def comparar(plan: dict, archivos_cambiados: list[str]) -> dict:
    """Tras el cambio: lo que cambió fuera del plan, las pruebas del plan sin tocar y
    las decisiones a revisar. Rutas con «/» y sin distinguir mayúsculas."""
    objetivo = _norm(plan["objetivo"].split(":")[0])
    en_plan = {objetivo}
    for x in plan.get("importan", []):
        en_plan.add(_norm(x["archivo"]))
    for x in plan.get("llaman", []):
        en_plan.add(_norm(x["archivo"]))
    for p in plan.get("pruebas", []):
        en_plan.add(_norm(p))

    fuera = []
    for c in archivos_cambiados:
        if _norm(c) not in en_plan and _norm(c) not in {_norm(f) for f in fuera}:
            fuera.append(c)

    cambiados = {_norm(c) for c in archivos_cambiados}
    pruebas_sin_tocar = [p for p in plan.get("pruebas", []) if _norm(p) not in cambiados]

    return {"fuera_del_plan": fuera, "pruebas_sin_tocar": pruebas_sin_tocar,
            "decisiones_a_revisar": list(plan.get("decisiones", []))}


def texto(r: dict) -> str:
    """Un informe corto en español: una sección por tipo, solo las que tienen algo."""
    lineas = []
    if r["importan"]:
        lineas.append("Importan:")
        lineas += [f"  {x['archivo']}:{x['linea']}" for x in r["importan"]]
    if r["llaman"]:
        lineas.append("Llaman:")
        lineas += [f"  {x['archivo']}:{x['linea']}  {x['codigo']}" for x in r["llaman"]]
    if r["pruebas"]:
        lineas.append("Pruebas:")
        lineas += [f"  {p}" for p in r["pruebas"]]
    if r["rutas_panel"]:
        lineas.append("Rutas del panel:")
        lineas += [f"  {x['metodo']} {x['ruta']} ({x['archivo']}:{x['linea']})" for x in r["rutas_panel"]]
    if r["herramientas_mcp"]:
        lineas.append("Herramientas MCP:")
        lineas += [f"  {x['nombre']} (línea {x['linea']})" for x in r["herramientas_mcp"]]
    if r["tablas"]:
        lineas.append("Tablas:")
        lineas.append("  " + ", ".join(r["tablas"]))
    if r["decisiones"]:
        lineas.append("Decisiones:")
        lineas += [f"  ADR-{d['numero']}: {d['titulo']}" for d in r["decisiones"]]
    if r["lecciones"]:
        lineas.append("Lecciones:")
        lineas += [f"  {l}" for l in r["lecciones"]]
    lineas.append(f"Riesgo: {r['riesgo']}")
    if r["sin_verificar"]:
        lineas.append("Sin verificar:")
        lineas += [f"  {m}" for m in r["sin_verificar"]]
    return "\n".join(lineas)


# ── Al integrar: qué firmas cambió un diff y a quién puede romper (tablero #133) ──────────────────────────────────

def firmas_python(fuente: str) -> dict[str, str]:
    """Funciones y clases de nivel superior: nombre -> firma («def f(a, b=1) -> int», «class C(Base)»)."""
    try:
        arbol = ast.parse(fuente)
    except (SyntaxError, ValueError):
        return {}
    salida = {}
    for nodo in arbol.body:
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
            prefijo = "async def" if isinstance(nodo, ast.AsyncFunctionDef) else "def"
            firma = f"{prefijo} {nodo.name}({ast.unparse(nodo.args)})"
            if nodo.returns is not None:
                firma += f" -> {ast.unparse(nodo.returns)}"
            salida[nodo.name] = firma
        elif isinstance(nodo, ast.ClassDef):
            bases = ", ".join(ast.unparse(b) for b in nodo.bases)
            salida[nodo.name] = f"class {nodo.name}({bases})" if bases else f"class {nodo.name}"
    return salida


def _firmas_de(ruta: str, fuente: str | None) -> dict[str, str] | None:
    """Las firmas de un archivo de código, o None si no es código que se sepa leer."""
    otro = None if ruta.endswith(".py") else _lenguaje(ruta)
    if not ruta.endswith(".py") and otro is None:
        return None
    if fuente is None:
        return {}
    return firmas_python(fuente) if otro is None else otro.firmas(fuente)


def _es_prueba(ruta: str) -> bool:
    """¿Es un archivo de pruebas, por su RUTA? (En Rust las pruebas suelen vivir dentro del código, con #[cfg(test)]:
    ese archivo es código y sus firmas cuentan.)"""
    if ruta.endswith(".py"):
        partes = ruta.split("/")
        return "tests" in partes[:-1] or "test" in partes[:-1] or partes[-1].startswith("test_")
    otro = _lenguaje(ruta)
    return bool(otro and otro.es_prueba(ruta))


def _git(repo: Path, *args) -> str | None:
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def _cambiados(repo: Path, base: str) -> list[tuple[str, str]]:
    """(estado, ruta) de lo que cambió desde `base` hasta la copia de trabajo, incluidos los nuevos sin seguimiento.
    Un renombre cuenta como borrar el viejo y agregar el nuevo."""
    salida = []
    texto_diff = _git(repo, "diff", "--name-status", "--no-renames", base)
    if texto_diff is None:
        raise ValueError(f"No pude comparar contra «{base}»: no existe en el repositorio o la carpeta no es de git.")
    for linea in texto_diff.splitlines():
        partes = linea.split("\t")
        if len(partes) >= 2:
            salida.append((partes[0][:1], partes[-1].replace("\\", "/")))
    for ruta in (_git(repo, "ls-files", "--others", "--exclude-standard") or "").splitlines():
        if ruta.strip():
            salida.append(("A", ruta.strip().replace("\\", "/")))
    return salida


def lineas_agregadas(repo, base: str) -> dict[str, list[tuple[int, str]]]:
    """{archivo: [(número de línea en el archivo final, texto)]} de lo que agrega el diff de `base` a la copia de
    trabajo, incluidos los archivos nuevos sin seguimiento (enteros). Los binarios se saltan. Lo usan los secretos y la
    calidad: solo cuenta lo que el cambio trae, no lo que ya estaba."""
    repo = Path(repo)
    por_archivo: dict[str, list[tuple[int, str]]] = {}
    if not base:
        return por_archivo
    archivo, nuevo = "", 0
    # Diff sin contexto: cada hunk dice dónde empieza en el archivo nuevo y lo agregado va con «+».
    for linea in (_git(repo, "diff", "--unified=0", base, "--") or "").splitlines():
        if linea.startswith("+++ b/"):
            archivo, nuevo = linea[len("+++ b/"):].strip('"'), 0
        elif linea.startswith("@@"):
            m = re.search(r"\+(\d+)", linea)
            nuevo = int(m.group(1)) if m else 0
        elif linea.startswith("+") and archivo and nuevo:
            por_archivo.setdefault(archivo, []).append((nuevo, linea[1:]))
            nuevo += 1
    for rel in (_git(repo, "ls-files", "--others", "--exclude-standard") or "").splitlines():
        p = repo / rel
        try:
            datos = p.read_bytes() if p.is_file() else b""
        except OSError:
            continue
        if datos and b"\x00" not in datos[:8192]:
            por_archivo[rel] = list(enumerate(datos.decode("utf-8", errors="replace").splitlines(), 1))
    return por_archivo


def de_cambio(repo, base: str = "HEAD", lecciones_por_proyecto: dict | None = None) -> dict:
    """Lo que un diff (de `base` a la copia de trabajo de `repo`) le puede romper al resto del proyecto, sin modelo.

    Por cada archivo de código que cambió (Python, JS/TS, Rust), compara las firmas de nivel superior antes y después:
    una función o clase QUITADA (o un archivo borrado) que otro archivo fuera del diff todavía usa es «rompe»; una
    firma CAMBIADA con usuarios fuera del diff es «revisar» (puede ser compatible, p. ej. un parámetro con valor por
    omisión: lo deciden las pruebas). Devuelve {"nivel": "bien"|"revisar"|"rompe", "hallazgos": [...],
    "sin_verificar": [...], "archivos": n}. Cada hallazgo: archivo, simbolo, tipo («quitada», «cambiada», «borrado»),
    antes, despues, usan (fuera del diff: archivo, linea, codigo) y pruebas (las que lo cubren)."""
    repo = Path(repo)
    cambios = _cambiados(repo, base)
    tocados = {_norm(r) for _, r in cambios}
    hallazgos, sin_verificar = [], []
    leidos = 0

    for estado, ruta in cambios:
        if estado == "A":
            continue  # lo nuevo no rompe a nadie que ya existiera
        antes_txt = _git(repo, "show", f"{base}:{ruta}")
        despues_txt = None
        if estado != "D":
            try:
                despues_txt = (repo / ruta).read_text(encoding="utf-8", errors="replace")
            except OSError:
                despues_txt = None
        antes = _firmas_de(ruta, antes_txt)
        if antes is None or _es_prueba(ruta):
            continue  # no es código que sepamos leer, o es una prueba
        leidos += 1
        despues = _firmas_de(ruta, despues_txt) or {}

        objetivos = []
        if estado == "D":
            objetivos.append(("", "borrado", "", ""))
        else:
            for nombre, firma in antes.items():
                if nombre not in despues:
                    objetivos.append((nombre, "quitada", firma, ""))
                elif (_espacios(despues[nombre]) != _espacios(firma)
                      and not (ruta.endswith(".py") and _compatible_python(firma, despues[nombre]))):
                    objetivos.append((nombre, "cambiada", firma, despues[nombre]))

        for nombre, tipo, firma_antes, firma_despues in objetivos:
            objetivo = f"{ruta}:{nombre}" if nombre else ruta
            plan = analizar(repo, objetivo, lecciones_por_proyecto=lecciones_por_proyecto or {})
            sin_verificar.extend(m for m in plan["sin_verificar"] if m not in sin_verificar)
            usos = list(plan["llaman"]) if nombre else list(plan["importan"])
            if nombre and tipo == "quitada":
                # Quitar algo que se importa por nombre rompe aunque no se vea la llamada (from x import f).
                con_llamada = {y["archivo"] for y in usos}
                usos += [x for x in plan["importan"] if x["archivo"] not in con_llamada
                         and _importa_nombre(repo, x["archivo"], nombre)]
            usan = [x for x in usos if _norm(x["archivo"]) not in tocados]
            if not usan:
                continue
            hallazgos.append({"archivo": ruta, "simbolo": nombre, "tipo": tipo, "antes": firma_antes,
                              "despues": firma_despues, "usan": usan[:12], "pruebas": plan["pruebas"]})

    nivel = "bien"
    if any(h["tipo"] in ("quitada", "borrado") for h in hallazgos):
        nivel = "rompe"
    elif hallazgos:
        nivel = "revisar"
    return {"nivel": nivel, "hallazgos": hallazgos, "sin_verificar": sin_verificar, "archivos": leidos}


def _compatible_python(antes: str, despues: str) -> bool:
    """¿Quien llamaba con la firma de antes sigue funcionando? Sí si los parámetros de antes siguen en el mismo orden,
    con el mismo nombre y sin perder su valor por omisión, y todo lo nuevo tiene valor por omisión (o es *args /
    **kwargs). Lo demás (y lo que no se pueda leer) no es compatible: lo deciden las pruebas."""
    def args(firma):
        try:
            nodo = ast.parse(firma.split(" -> ")[0] + ": pass").body[0]
        except (SyntaxError, ValueError, IndexError):
            return None
        return nodo.args if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)) else None

    a, d = args(antes), args(despues)
    if a is None or d is None:
        return False
    pos_a, pos_d = a.posonlyargs + a.args, d.posonlyargs + d.args
    if [x.arg for x in pos_d[:len(pos_a)]] != [x.arg for x in pos_a]:
        return False
    con_omision_a = len(pos_a) - len(a.defaults)
    con_omision_d = len(pos_d) - len(d.defaults)
    if con_omision_d > con_omision_a:          # un parámetro que antes era opcional ahora es obligatorio, o uno nuevo sin valor
        return False
    if a.vararg and not d.vararg or a.kwarg and not d.kwarg:
        return False
    kw_a = {x.arg: v is not None for x, v in zip(a.kwonlyargs, a.kw_defaults)}
    kw_d = {x.arg: v is not None for x, v in zip(d.kwonlyargs, d.kw_defaults)}
    if any(n not in kw_d or (tenia and not kw_d[n]) for n, tenia in kw_a.items()):
        return False
    return all(tiene for n, tiene in kw_d.items() if n not in kw_a)


def _importa_nombre(repo: Path, archivo: str, nombre: str) -> bool:
    """¿La línea de import de `archivo` nombra `nombre`? (a un import de módulo entero no le afecta quitar una función
    que no llama)."""
    try:
        fuente = (repo / archivo).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    patron = re.compile(r"^\s*(from|import|use|const|let|var|export)\b[^\n]*\b" + re.escape(nombre) + r"\b", re.M)
    return bool(patron.search(fuente))


def _espacios(texto: str) -> str:
    return " ".join(str(texto).split())


def texto_cambio(r: dict) -> str:
    """El resultado de de_cambio en palabras simples, con el detalle técnico debajo."""
    if r["nivel"] == "bien":
        cabeza = (f"Puedes traerlo: revisé {r['archivos']} archivo(s) de código y ningún cambio de firma afecta a "
                  "otras partes del proyecto.")
    else:
        h = r["hallazgos"][0]
        quien = h["usan"][0]["archivo"]
        que = f"«{h['simbolo']}» de {h['archivo']}" if h["simbolo"] else h["archivo"]
        if r["nivel"] == "rompe":
            accion = "se borra" if h["tipo"] == "borrado" else "se quita"
            cabeza = f"No lo traigas: {que} {accion} y {quien} todavía lo usa."
        else:
            cabeza = f"Revisa esto antes: cambia {que} y {quien} lo usa con la forma anterior."
        if len(r["hallazgos"]) > 1:
            cabeza += f" ({len(r['hallazgos'])} cambios con usuarios fuera del diff.)"
    lineas = [cabeza]
    for h in r["hallazgos"]:
        nombre = f"{h['archivo']}:{h['simbolo']}" if h["simbolo"] else h["archivo"]
        lineas.append(f"- {nombre} ({h['tipo']})")
        if h["antes"]:
            lineas.append(f"    antes:   {h['antes']}")
        if h["despues"]:
            lineas.append(f"    después: {h['despues']}")
        for u in h["usan"]:
            lineas.append(f"    lo usa {u['archivo']}:{u['linea']}" + (f"  {u['codigo']}" if u.get("codigo") else ""))
        lineas.append("    pruebas que lo cubren: " + (", ".join(h["pruebas"]) if h["pruebas"] else "ninguna"))
    if r["sin_verificar"]:
        lineas.append("Sin verificar:")
        lineas += [f"  {m}" for m in r["sin_verificar"][:8]]
    return "\n".join(lineas)
