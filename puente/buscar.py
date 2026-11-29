"""Una sola búsqueda para «¿dónde está X?» que junta lo exacto y lo aproximado.

Antes eran tres caminos sueltos: grep (lo exacto), `directorio.buscar` (índice por nombre
y propósito, sin modelo) y `guia.buscar` (por significado, con Ollama). Aquí se juntan en
una sola respuesta: lo exacto sale de `git grep` (seguimiento y nuevos, sin binarios,
respeta .gitignore), el directorio por nombre y propósito, y la guía por significado si ya
existe. Cada renglón dice qué fuentes lo encontraron y no se repite nada.
"""

import re
import subprocess
import threading
from pathlib import Path

from . import directorio, guia, procesos

TIEMPO_GREP = 10        # el grep exacto no debe colgarse
TIEMPO_GUIA = 20        # la guía por significado puede tardar; más de esto se omite
TOPE_RESULTADOS = 500   # una palabra común no debe traer el repo entero a memoria
PALABRA_MINIMA = 4      # para buscar cada palabra de la frase por separado
TOPE_FRAGMENTO = 140    # un renglón más largo no ayuda a ubicarse

_DEFINICION = re.compile(r"\b(def|class|function)\s+([A-Za-z_]\w*)", re.I)
_NOTA_DIRECTORIO = re.compile(r"^(?P<ruta>.+?) - (?P<linea>\d+): (?P<desc>.+)$")
_INDICE_DIRECTORIO = re.compile(r"^- (?P<ruta>.+?) \((?P<tam>[^)]*)\)(?:: (?P<desc>.*))?$")
ORDEN_FUENTES = ("texto", "directorio", "guía")


def _recortar(texto: str, tope: int = TOPE_FRAGMENTO) -> str:
    texto = " ".join(str(texto or "").split())
    return texto[: tope - 1] + "…" if len(texto) > tope else texto


def _grep(repo: Path, texto: str, tope: int = TOPE_RESULTADOS) -> list[tuple[str, int, str]]:
    """`git grep` literal y sin distinción de mayúsculas: seguimiento y nuevos, sin binarios,
    respeta .gitignore. Sin shell (lista de argumentos). Devuelve [(ruta, línea, contenido)]."""
    try:
        resultado = procesos.correr(
            ["git", "-C", str(repo), "grep", "-n", "-I", "-i", "-F", "--untracked", "-e", texto],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TIEMPO_GREP,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    if resultado.returncode not in (0, 1):
        return []
    hallazgos = []
    for linea in resultado.stdout.splitlines()[:tope]:
        ruta, sep, resto = linea.partition(":")
        if not sep:
            continue
        numero, sep, contenido = resto.partition(":")
        if not sep or not numero.isdigit():
            continue
        hallazgos.append((ruta, int(numero), contenido))
    return hallazgos


def _agregar(hallazgos: dict, clave: tuple, desc: str, fuente: str, puntaje: int) -> None:
    """Añade o fusiona un hallazgo por (ruta, línea). Lo exacto manda: su fragmento es lo más útil."""
    if clave in hallazgos:
        encontrado = hallazgos[clave]
        encontrado["fuentes"].add(fuente)
        if fuente == "texto":
            encontrado["desc"] = _recortar(desc)
        encontrado["puntaje"] = max(encontrado["puntaje"], puntaje)
    else:
        hallazgos[clave] = {"desc": _recortar(desc), "fuentes": {fuente}, "puntaje": puntaje}


def _es_definicion(desc: str, objetivo: str) -> bool:
    """Una definición (`def`, `class`, `function`) cuyo nombre contiene el texto buscado."""
    m = _DEFINICION.search(desc)
    return bool(m) and objetivo in m.group(2).lower()


def _guia_linea(linea: str) -> tuple[tuple[str, int | None], str] | None:
    """De una línea de la guía (`- nombre — qué — ruta:línea`) saca ((ruta, línea), descripción)."""
    cuerpo = linea[2:] if linea.startswith("- ") else linea
    partes = cuerpo.split(" — ")
    if len(partes) < 2:
        return None
    nombre = partes[0].strip()
    donde = partes[-1].strip()
    if donde.endswith(" [m]"):
        donde = donde[:-4].rstrip()
    que = " — ".join(partes[1:-1]).strip() if len(partes) > 2 else ""
    ruta, _, numero = donde.rpartition(":")
    if numero.isdigit() and ruta:
        clave = (ruta, int(numero))
    else:
        clave = (donde, None)
    desc = nombre if not que or que == "?" else f"{nombre} — {que}"
    return clave, desc


def _con_tiempo(funcion, segundos: int) -> tuple:
    """Corre `funcion()` en un hilo y espera como mucho `segundos`. Devuelve (resultado, motivo):
    uno de los dos es None (None = sin problema, o sin resultado si hubo problema)."""
    caja = {}

    def _correr():
        try:
            caja["resultado"] = funcion()
        except Exception as error:  # la guía no puede frenar la búsqueda
            caja["error"] = str(error) or type(error).__name__

    hilo = threading.Thread(target=_correr, daemon=True)
    hilo.start()
    hilo.join(segundos)
    if hilo.is_alive():
        return None, f"tardó más de {segundos} s"
    return caja.get("resultado"), caja.get("error")


def _ordenar(grupo: list) -> list:
    """Dentro de un grupo, por cuántas palabras de la frase tiene la línea y luego por ruta/línea."""
    return sorted(grupo, key=lambda item: (-item[1]["puntaje"], item[0][0], item[0][1] or 0))


def _renglon(clave: tuple, encontrado: dict) -> str:
    ruta, linea = clave
    ubicacion = f"{ruta}:{linea}" if linea is not None else ruta
    fuentes = ", ".join(f for f in ORDEN_FUENTES if f in encontrado["fuentes"])
    return f"{ubicacion} — {encontrado['desc']} [{fuentes}]"


def buscar(repo, texto: str, limite: int = 15, significado: bool = True) -> str:
    """«¿Dónde está X?»: lo exacto (git grep), lo del índice por nombre y propósito y lo de la
    guía por significado, juntos y sin repetir. Hasta `limite` renglones; cada uno dice sus fuentes."""
    repo = Path(repo)
    texto = texto.strip()
    if not texto:
        return directorio.buscar(repo, "")
    palabras = texto.split()

    hallazgos = {}  # (ruta, línea) -> {"desc", "fuentes", "puntaje"}

    # Lo exacto: la frase entera y cada palabra larga, puntuando cada línea por cuántas palabras tiene.
    busquedas = [texto] + ([p for p in palabras if len(p) >= PALABRA_MINIMA]
                           if len(palabras) > 1 else [])
    for busqueda in busquedas:
        for ruta, linea, contenido in _grep(repo, busqueda):
            puntaje = sum(1 for p in palabras if p.lower() in contenido.lower())
            _agregar(hallazgos, (ruta, linea), contenido.strip(), "texto", puntaje)

    # Por nombre y propósito: el índice (ya viene filtrado por las palabras del texto).
    for linea in directorio.buscar(repo, texto).splitlines():
        nota = _NOTA_DIRECTORIO.match(linea)
        if nota:
            _agregar(hallazgos, (nota.group("ruta"), int(nota.group("linea"))),
                     nota.group("desc"), "directorio", 0)
            continue
        indice = _INDICE_DIRECTORIO.match(linea)
        if indice:
            _agregar(hallazgos, (indice.group("ruta"), None),
                     (indice.group("desc") or "").strip(), "directorio", 0)

    # Por significado: solo si la guía ya existe; si falla o tarda, se omite y se dice.
    nota_guia = ""
    guia_existe = (repo / ".neutron" / "guia" / "GUIA.md").is_file()
    if significado and guia_existe:
        resultado, error = _con_tiempo(lambda: guia.buscar(repo, texto), TIEMPO_GUIA)
        if error:
            nota_guia = f"(sin búsqueda por significado: {error})"
        else:
            for linea in resultado.splitlines():
                parseada = _guia_linea(linea)
                if parseada:
                    _agregar(hallazgos, parseada[0], parseada[1], "guía", 0)
    elif significado and not guia_existe:
        nota_guia = "(sin búsqueda por significado: no hay guía)"

    # Primero las definiciones, luego lo de directorio/guía, luego el resto del texto exacto.
    definiciones, por_indice, resto = [], [], []
    objetivo = texto.lower()
    for clave, encontrado in hallazgos.items():
        if _es_definicion(encontrado["desc"], objetivo):
            definiciones.append((clave, encontrado))
        elif "directorio" in encontrado["fuentes"] or "guía" in encontrado["fuentes"]:
            por_indice.append((clave, encontrado))
        else:
            resto.append((clave, encontrado))

    renglones = []
    for grupo in (definiciones, por_indice, resto):
        renglones.extend(_renglon(clave, encontrado) for clave, encontrado in _ordenar(grupo))

    salida = "\n".join(renglones[:limite])
    if not salida:
        salida = f"Nada con «{texto}»."
    if nota_guia:
        salida = (salida + "\n" if salida else "") + nota_guia
    return salida
