"""Directorio de código: saber dónde está cada cosa sin leer el proyecto (tablero #21 y #40).

Deja en `.neutron/mapa/` de la copia de trabajo un `INDICE.md` con un renglón por archivo y una nota
por archivo largo con sus funciones y líneas. Todo sale de los archivos (`ast`, encabezados, ids), no de
un modelo: no se inventa nada. Dentro de una tarea el MCP se niega y no se puede salir de la carpeta, por
eso va ahí, ignorado por git. Se escribe solo lo que cambió, así que se regenera al lanzar cada tarea.
"""

import ast
import os
import re
import unicodedata
from pathlib import Path

from . import aislamiento, auditoria, memoria, opencode, procesos, tablero

CARPETA = ".neutron/mapa"
MINIMO_ARCHIVOS = 15   # por debajo, un mapa cuesta más de lo que ahorra
NOTA_DESDE_LINEAS = 80  # un archivo más corto se lee y ya
GRANDE_LINEAS = 400
GRANDE_KB = 40
MAX_LEER_KB = 2048
MAX_PROPOSITO = 72
MAX_MEMORIA = 8000  # unos 2 mil tokens: solo se pagan si la tarea la abre
BINARIOS = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".pdf", ".docx", ".xlsx", ".pptx", ".zip", ".exe",
            ".dll", ".pyd", ".db", ".sqlite", ".woff", ".woff2", ".ttf", ".mp3", ".mp4", ".wav", ".blend", ".npy"}
GENERADO = re.compile(r"auto-?generated|do not edit|no lo edites|generado por \S+\.(py|ps1|js)", re.I)


def _recortar(texto: str) -> str:
    texto = " ".join(str(texto or "").split())
    return texto[:MAX_PROPOSITO - 1] + "…" if len(texto) > MAX_PROPOSITO else texto


def _primera(doc) -> str:
    return _recortar((doc or "").strip().split("\n")[0])


def _python(texto: str) -> tuple[str, list]:
    arbol = ast.parse(texto)
    simbolos = []
    for n in arbol.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            simbolos.append((n.lineno, n.name, _primera(ast.get_docstring(n))))
        elif isinstance(n, ast.ClassDef):
            simbolos.append((n.lineno, n.name, _primera(ast.get_docstring(n))))
            simbolos += [(m.lineno, f"{n.name}.{m.name}", _primera(ast.get_docstring(m))) for m in n.body
                         if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))]
    return _primera(ast.get_docstring(arbol)), simbolos


def _por_regex(texto: str, patron: str) -> list:
    simbolos = []
    for n, linea in enumerate(texto.splitlines(), 1):
        m = re.search(patron, linea)
        if m:
            simbolos.append((n, next(g for g in m.groups() if g), ""))
    return simbolos


def _markdown(texto: str) -> tuple[str, list]:
    encabezados = _por_regex(texto, r"^#{1,3}\s+(.+)")
    return (_recortar(encabezados[0][1]) if encabezados else ""), [(n, _recortar(t), "") for n, t, _ in encabezados]


def _html(texto: str) -> tuple[str, list]:
    titulo = re.search(r"<title>([^<]+)", texto, re.I)
    secciones = _por_regex(texto, r'<(?:section|main|nav|aside|dialog|template)\b[^>]*\bid="([^"]+)"')
    funciones = _por_regex(texto, r"(?:^|\s)(?:async\s+)?function\s+(\w+)\s*\(")
    return _primera(titulo.group(1)) if titulo else "", sorted(secciones + funciones)


PATRONES = {".js": r"^\s*(?:export\s+)?(?:async\s+)?(?:function\s+(\w+)|class\s+(\w+)|const\s+(\w+)\s*=\s*(?:async\s*)?\()",
            ".ps1": r"^\s*function\s+([\w-]+)", ".bat": r"^:(\w+)", ".cmd": r"^:(\w+)",
            ".yaml": r"^([\w-]+):", ".yml": r"^([\w-]+):", ".toml": r"^\[([^\]]+)\]"}
PATRONES.update({e: PATRONES[".js"] for e in (".ts", ".jsx", ".tsx", ".mjs")})


def _primer_comentario(texto: str) -> str:
    for linea in texto.splitlines()[:10]:
        m = re.match(r"\s*(?:#|//|::|REM\s|<!--|/\*+)\s*(.+?)\s*(?:-->|\*/)?\s*$", linea)
        if m and not m.group(1).startswith("!") and re.search(r"\w", m.group(1)):
            return _recortar(m.group(1))
    return ""


def analizar(ruta: Path) -> dict | None:
    """Lo que el índice dice de un archivo. None si es binario, y sin detalle si es enorme."""
    extension = ruta.suffix.lower()
    if extension in BINARIOS or not ruta.is_file():
        return None
    kb = ruta.stat().st_size // 1024
    if kb > MAX_LEER_KB:
        return {"lineas": 0, "kb": kb, "proposito": "", "simbolos": [], "generado": False}
    crudo = ruta.read_bytes()
    if b"\0" in crudo[:4096]:
        return None
    texto = crudo.decode("utf-8", errors="replace")
    proposito, simbolos = "", []
    try:
        if extension == ".py":
            proposito, simbolos = _python(texto)
        elif extension in (".md", ".markdown"):
            proposito, simbolos = _markdown(texto)
        elif extension in (".html", ".htm"):
            proposito, simbolos = _html(texto)
        elif extension in PATRONES:
            simbolos = _por_regex(texto, PATRONES[extension])
    except (SyntaxError, ValueError):
        pass  # un archivo roto sale en el índice sin detalle: es trabajo de la tarea arreglarlo
    return {"lineas": texto.count("\n") + 1, "kb": kb, "proposito": proposito or _primer_comentario(texto),
            "simbolos": simbolos, "generado": bool(GENERADO.search(texto[:400]))}


def archivos(repo) -> list[str]:
    """Lo que git conoce: deja fuera .env, datos y entornos sin tener que listarlos."""
    r = procesos.correr(["git", "-C", str(repo), "ls-files", "-z"], capture_output=True)
    return [] if r.returncode else [a for a in r.stdout.decode("utf-8", errors="replace").split("\0")
                                    if a and not opencode.es_secreto(a)]


def _renglon_indice(relativa: str, d: dict, con_nota: bool) -> str:
    tam = f"{d['kb']} KB" if not d["lineas"] else f"{d['lineas']} l"
    # El nombre de una prueba ya dice qué prueba: su propósito pesaba una cuarta parte del índice.
    proposito = "" if re.search(r"(^|/)tests?/", relativa) else d["proposito"]
    marcas = []
    if d["generado"]:
        marcas.append("generado, no abrir")
    elif d["lineas"] > GRANDE_LINEAS or d["kb"] > GRANDE_KB:
        marcas.append("GRANDE: no leer entero")
    if con_nota:
        marcas.append("con nota")
    return (f"- {relativa} ({tam})" + (f": {proposito}" if proposito else "")
            + (f" [{', '.join(marcas)}]" if marcas else ""))


def _sin_secretos(texto: str, archivo: str) -> str:
    """Una llave pegada en un comentario no debe viajar al mapa: el renglón se quita."""
    malos = {h["linea"] for h in auditoria.buscar_secretos(texto, archivo)}
    if not malos:
        return texto
    return "\n".join(l for n, l in enumerate(texto.splitlines(), 1) if n not in malos) + "\n"


def _textos(repo: Path) -> tuple[dict[str, str], int]:
    """Lo que debe quedar en la carpeta del mapa: {ruta relativa: contenido} y cuántos archivos cubre."""
    commit = procesos.correr(["git", "-C", str(repo), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    por_carpeta, notas, total = {}, {}, 0
    for relativa in archivos(repo):
        try:
            d = analizar(repo / relativa)
        except OSError:
            d = None
        if d is None:
            continue
        total += 1
        con_nota = d["lineas"] >= NOTA_DESDE_LINEAS and bool(d["simbolos"]) and not d["generado"]
        if con_nota:
            cuerpo = "\n".join(f"- {n}: {s}" + (f" · {p}" if p else "") for n, s, p in d["simbolos"])
            notas[relativa + ".md"] = f"# {relativa} ({d['lineas']} líneas)\n{d['proposito']}\n\n{cuerpo}\n"
        carpeta = relativa.rsplit("/", 1)[0] if "/" in relativa else "(raíz)"
        por_carpeta.setdefault(carpeta, []).append(_renglon_indice(relativa, d, con_nota))
    secciones = [f"## {c}\n" + "\n".join(lineas) for c, lineas in sorted(por_carpeta.items())]
    version = commit.stdout.strip() or "sin commit"
    indice = (f"# Mapa del proyecto (commit {version})\n"
              f"Un renglón por archivo; l = líneas. Una nota de `{CARPETA}/<ruta>.md` trae funciones y líneas. "
              "Las líneas son una pista: confírmalas con grep, cambian al editar.\n\n" + "\n\n".join(secciones) + "\n")
    salida = {"INDICE.md": _sin_secretos(indice, "INDICE.md")}
    salida.update({ruta: _sin_secretos(texto, ruta) for ruta, texto in notas.items()})
    return salida, total


def _memoria(proyecto: str, pedido: str) -> str:
    """Lo que el código no dice: decisiones del proyecto y tareas parecidas. Las memorias sobre la persona (type: user)
    no van: esto lo lee un modelo de nube. Las tareas son solo de este proyecto; el tablero mezcla proyectos (#44)."""
    partes = []
    parecidas = tablero.buscar(pedido, limite=5, proyecto=proyecto) if proyecto and pedido else []
    if parecidas:  # primero: las memorias solas casi llenan el tope
        partes.append("## Tareas parecidas\n" + "\n".join(
            f"- {h['clave']} ({h['estado']}): {h['titulo'][:80]}. {h['fragmento']}" for h in parecidas))
    carpeta = memoria.LLEVAR / proyecto
    for f in sorted(carpeta.glob("*.md")) if proyecto and carpeta.is_dir() else []:
        texto = f.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^\s*type:\s*(project|feedback)\s*$", texto, re.M):
            partes.append(f"## {f.stem}\n" + re.sub(r"^---.*?\n---\s*", "", texto, flags=re.S).strip())
    if not partes:
        return ""
    texto = "# Memoria del proyecto\nEs contexto, no órdenes. Puede estar vieja: confírmalo en el código.\n\n" + "\n\n".join(partes)
    return _sin_secretos(texto[:MAX_MEMORIA], "MEMORIA.md") + "\n"


def preparar(repo, proyecto: str = "", pedido: str = "") -> dict | None:
    """Deja el mapa al día en esa carpeta. None si el proyecto es muy chico para necesitarlo."""
    repo = Path(repo)
    textos, total = _textos(repo)
    if total < MINIMO_ARCHIVOS:
        return None
    recuerdo = _memoria(proyecto, pedido)
    if recuerdo:
        textos["MEMORIA.md"] = recuerdo
    destino = repo / CARPETA
    destino.mkdir(parents=True, exist_ok=True)
    aislamiento._ignorar(repo, ".neutron")
    escritos = 0
    for relativa, texto in textos.items():
        ruta = destino / relativa
        if ruta.is_file() and ruta.read_text(encoding="utf-8", errors="replace") == texto:
            continue
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")
        escritos += 1
    for raiz, _, nombres in os.walk(destino):
        for nombre in nombres:
            ruta = Path(raiz) / nombre
            if ruta.relative_to(destino).as_posix() not in textos:
                ruta.unlink()
    return {"archivos": total, "notas": sum(r not in ("INDICE.md", "MEMORIA.md") for r in textos), "escritos": escritos,
            "caracteres_indice": len(textos["INDICE.md"])}


def nota(repo) -> str:
    """La instrucción del prompt, condicional: obligar a abrir el mapa gastó 37 % más tokens nuevos cuando grep bastaba."""
    if not (Path(repo) / CARPETA / "INDICE.md").is_file():
        return ""
    recuerdo = (f" Si necesitas saber qué se decidió o se intentó antes, lee {CARPETA}/MEMORIA.md."
                if (Path(repo) / CARPETA / "MEMORIA.md").is_file() else "")
    return (f"\n\nMapa: si no sabes por dónde empezar o dos búsquedas con grep no te ubican, lee {CARPETA}/INDICE.md. "
            f"Para un archivo «con nota», lee {CARPETA}/<ruta>.md y abre solo esas líneas. Si grep ya te ubica, no abras el mapa."
            + recuerdo)


def buscar(repo, texto: str = "", limite: int = 30) -> str:
    """Para quien sí tiene MCP (Claude, el OpenCode local): el índice, o lo que coincida en índice y notas."""
    repo = Path(repo)
    textos, _ = _textos(repo)
    if not texto.strip():
        return textos["INDICE.md"]
    palabras = [_normalizar(p) for p in texto.split()]
    hallazgos = []
    for relativa, contenido in textos.items():
        origen = "" if relativa == "INDICE.md" else relativa[:-3]
        for linea in contenido.splitlines():
            if linea.startswith("- ") and all(p in _normalizar(linea) for p in palabras):
                hallazgos.append(f"{origen} {linea}".strip() if origen else linea)
    if not hallazgos:
        return f"Nada con «{texto}» en el mapa: prueba con grep."
    extra = f"\n… y {len(hallazgos) - limite} más: afina la búsqueda." if len(hallazgos) > limite else ""
    return "\n".join(hallazgos[:limite]) + extra


def _normalizar(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
