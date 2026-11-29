"""Selección ligera de contexto para lanzar tareas."""
import ast, re, unicodedata
from collections import Counter
from pathlib import Path
from .config import CONFIG
IGNORADAS = {
    "para", "como", "cuando", "debe", "deben", "poder", "antes", "desde",
    "quien", "donde", "este", "esta", "esto", "cada", "todo", "toda", "sobre",
    "entre", "hacer", "agregar", "agrega", "cambiar", "cambia", "nuevo", "nueva",
}

def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    return "".join(letra for letra in texto if not unicodedata.combining(letra))
def _palabras(texto: str) -> set[str]:
    return {p for p in re.findall(r"[a-z0-9]+", _normalizar(texto)) if len(p) >= 4}
def _exacto(simbolo: dict, pedido: str) -> bool:
    corto = _normalizar(simbolo["corto"])
    return re.search(rf"(?<![a-z0-9_]){re.escape(corto)}(?![a-z0-9_])", _normalizar(pedido)) is not None
def _llamadas(nodo: ast.AST) -> set[tuple[str | None, str]]:
    nombres = set()
    for hijo in ast.walk(nodo):
        if isinstance(hijo, ast.Call):
            funcion = hijo.func
            if isinstance(funcion, ast.Name):
                nombres.add((None, funcion.id))
            elif isinstance(funcion, ast.Attribute) and isinstance(funcion.value, ast.Name):
                nombres.add((funcion.value.id, funcion.attr))
    return nombres
def _agregar(indice: list[dict], ruta: str, nodo: ast.AST, nombre: str, corto: str,
             clase: str | None = None) -> None:
    doc = ast.get_docstring(nodo, clean=True) or ""
    indice.append({"ruta": ruta, "linea": nodo.lineno, "nombre": nombre, "corto": corto,
                   "modulo": Path(ruta).stem, "clase": clase,
                   "doc": doc.splitlines()[0] if doc else "", "llamadas": _llamadas(nodo)})
def _indice(repo: Path, archivos: list[str]) -> list[dict]:
    indice = []
    for ruta in archivos:
        ruta = ruta.replace("\\", "/")
        if not ruta.endswith(".py"):
            continue
        try:
            arbol = ast.parse((repo / ruta).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, SyntaxError, ValueError):
            continue
        for nodo in arbol.body:
            if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _agregar(indice, ruta, nodo, nodo.name, nodo.name)
            elif isinstance(nodo, ast.ClassDef):
                _agregar(indice, ruta, nodo, nodo.name, nodo.name)
                for metodo in nodo.body:
                    if isinstance(metodo, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        nombre = f"{nodo.name}.{metodo.name}"
                        _agregar(indice, ruta, metodo, nombre, metodo.name, nodo.name)
    return indice
def _enlazar(indice: list[dict]) -> None:
    relacionables = [s for s in indice if not s["ruta"].startswith("tests/")]
    cantidades = Counter(s["corto"] for s in relacionables)
    unicos = {s["corto"]: s for s in relacionables if cantidades[s["corto"]] == 1}
    for origen in indice:
        destinos = []
        for receptor, nombre in origen["llamadas"]:
            if receptor is None:
                if nombre in unicos:
                    destinos.append(unicos[nombre])
            elif receptor in ("self", "cls"):
                destinos += [s for s in relacionables if s["clase"] is not None
                             and s["clase"] == origen["clase"] and s["ruta"] == origen["ruta"]
                             and s["corto"] == nombre]
            else:
                destinos += [s for s in relacionables if s["clase"] is None
                             and s["modulo"] == receptor and s["corto"] == nombre]
        origen["destinos"] = destinos
def _puntaje(simbolo: dict, pedido: str, palabras: set[str]) -> int:
    nombre, ruta, doc = (_palabras(simbolo[campo]) for campo in ("nombre", "ruta", "doc"))
    puntos = sum(3 * (p in nombre) + 2 * (p in ruta) + (p in doc) for p in palabras)
    return puntos + 10 * _exacto(simbolo, pedido)
def _linea(simbolo: dict) -> str:
    return f'{simbolo["ruta"]}:{simbolo["linea"]}'
def _salto(elegidos: list[dict], indice: list[dict]) -> tuple[list[str], list[str]]:
    llaman, llama = [], []
    relacionables = [s for s in indice if not s["ruta"].startswith("tests/")]
    for elegido in elegidos:
        origenes = [s for s in relacionables if s is not elegido
                    and any(d is elegido for d in s["destinos"])]
        if origenes:
            datos = ", ".join(f"{_linea(s)} {s['nombre']}" for s in origenes[:3])
            llaman.append(f"LLAMAN A {elegido['nombre']}: {datos}")
        if elegido["destinos"]:
            datos = ", ".join(f"{_linea(s)} {s['nombre']}" for s in elegido["destinos"][:3])
            llama.append(f"LLAMA {elegido['nombre']}: {datos}")
    return llaman, llama
def _formatear(elegidos: list[dict], indice: list[dict], tope_caracteres: int,
               encabezado: str = "CONTEXTO DEL PEDIDO (generado sin modelo; las líneas son una pista, confírmalas)") -> str:
    principales = [f"PRINCIPAL {_linea(s)} {s['nombre']}" + (f" · {s['doc']}" if s["doc"] else "")
                   for s in elegidos]
    simbolos = [s for s in elegidos if not s.get("html")]
    llaman, llama = _salto(simbolos, indice)
    pruebas = []
    for s in indice:
        es_prueba = s["ruta"].startswith("tests/") and s["corto"].startswith("test")
        relacionada = any(d is e for d in s["destinos"] for e in simbolos)
        if es_prueba and relacionada and s["ruta"] not in pruebas and len(pruebas) < 4:
            pruebas.append(s["ruta"])
    grupos = [principales, llaman, llama, [f"PRUEBAS: {', '.join(pruebas)}"] if pruebas else []]
    lineas = [encabezado]
    for descartar in (2, 1, 3):
        texto = "\n".join(lineas + [linea for grupo in grupos for linea in grupo])
        if len(texto) <= tope_caracteres:
            return texto
        grupos[descartar] = []
    while len(grupos[0]) > 1 and len("\n".join(lineas + grupos[0])) > tope_caracteres:
        grupos[0].pop()
    texto = "\n".join(lineas + grupos[0])
    return texto if len(texto) <= tope_caracteres else ""


def seleccionar(repo: Path, pedido: str, archivos: list[str], tope_caracteres: int = 5500) -> str:
    """Arma un paquete breve de símbolos relacionados con el pedido."""
    indice = _indice(repo, archivos)
    _enlazar(indice)
    palabras = _palabras(pedido) - IGNORADAS
    puntuados = [(_puntaje(s, pedido, palabras), s) for s in indice
                 if not s["ruta"].startswith("tests/")]
    ordenados = sorted((p for p in puntuados if p[0] > 0),
                       key=lambda p: (-p[0], p[1]["ruta"], p[1]["linea"]))
    if not ordenados:
        return ""
    corte = ordenados[0][0] * 0.4
    ordenados = [p for p in ordenados if p[0] >= corte]
    exactos = [p for p in ordenados if _exacto(p[1], pedido)]
    if exactos:
        primero = exactos[0][1]
        elegidos, mismo_archivo = [primero], 0
        for _, simbolo in ordenados:
            if simbolo is primero:
                continue
            if simbolo["ruta"] == primero["ruta"]:
                if mismo_archivo == 2:
                    continue
                mismo_archivo += 1
            elegidos.append(simbolo)
            if len(elegidos) == 6:
                break
    else:
        elegidos = [s for _, s in ordenados[:6]]
    return _formatear(elegidos, indice, tope_caracteres)


def _citado(simbolo: dict, pedido: str) -> bool:
    corto = simbolo["corto"]
    if f"`{corto}`" in pedido:
        return True
    if "_" not in corto and not any(letra.isupper() for letra in corto[1:]):
        return False
    return re.search(rf"(?<!\w){re.escape(corto)}(?!\w)", pedido) is not None


def para_tarea(repo: Path, pedido: str, archivos: list[str]) -> str:
    """Da contexto por símbolo citado o, si está activo, por significado."""
    indice = _indice(repo, archivos)
    if any(_citado(simbolo, pedido) for simbolo in indice):
        return seleccionar(repo, pedido, archivos)
    if not CONFIG["ollama"].get("paquete_semantico"):
        return ""
    from . import semantica
    return semantica.para_pedido(repo, pedido, archivos)
