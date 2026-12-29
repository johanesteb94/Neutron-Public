"""calidad.py — ¿el cambio deja el código más difícil de mantener? Sin modelo, para el veredicto.

Reglas medibles tomadas de dos revisiones públicas con licencia MIT (atribución en skill/neutron/NOTICE.md):
- Thermos (cursor/plugins): un cambio no debe llevar un archivo de menos de 1000 líneas a más de 1000, ni copiar una
  función que ya existe. Las dos son «revisar»: frenan la cabeza del veredicto, no la integración.
- Anti-Slop (miqdadbadjuber/anti-slop): comentarios con adornos de IA (emojis, «Paso 1:», «Añadido…», «en una app
  real…»). Son solo una nota: no cambian la cabeza, porque marcar de más hace que se deje de leer el veredicto.
Una función muy larga también es nota. Lo que no se puede medir con código (si la estructura es la correcta) queda
para quien revisa, con la guía de skill/neutron/calidad-codigo.md.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from . import impacto

LIMITE_ARCHIVO = 1000      # Thermos: cruzar las 1000 líneas pide partir el archivo primero
FUNCION_LARGA = 150        # líneas de una función nueva o que creció: nota
MIN_DUPLICADO = 6          # sentencias: menos que esto es normal que se repita (getters, validaciones cortas)
_CODIGO = (".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".rs", ".css", ".html", ".kt", ".java", ".go", ".cs")

# Comentarios con adornos de IA (Anti-Slop, antislop-code). Solo se miran los COMENTARIOS de las líneas agregadas.
_COMENTARIO = re.compile(r"(?:^\s*\*|(?:^|\s)(?:#|//|/\*|<!--))\s?(.*)$")
_EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2705]")
_ADORNOS = [
    (re.compile(r"^(?:step|paso)\s*\d+\s*[:.)-]", re.I), "narra el paso a paso"),
    (re.compile(r"^(?:added|fixed|updated|removed|new:|añadid[oa]|agregad[oa]|corregid[oa]|nuevo:)\b", re.I),
     "cuenta la historia del cambio (eso va en el commit)"),
    (re.compile(r"in a real (?:production )?app|for brevity|simplified for|for demonstration|en una app real|"
                r"en producción real|para simplificar|por brevedad", re.I), "se disculpa por código a medias"),
    (re.compile(r"^(?:main|core|business) logic\b|^lógica principal\b|^todo:?\s*(?:improve|mejorar)\s*(?:this|esto)?\s*$",
                re.I), "etiqueta vacía"),
]


def _lineas(texto: str | None) -> int:
    return len(texto.splitlines()) if texto else 0


def _funciones(texto: str) -> list[tuple[str, int, int, str]]:
    """(nombre, línea, largo, huella del cuerpo) de cada función de Python. La huella ignora la docstring y el nombre:
    dos funciones con la misma huella hacen lo mismo aunque se llamen distinto."""
    try:
        arbol = ast.parse(texto)
    except (SyntaxError, ValueError):
        return []
    salida = []
    for n in ast.walk(arbol):
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        cuerpo = list(n.body)
        if cuerpo and isinstance(cuerpo[0], ast.Expr) and isinstance(getattr(cuerpo[0], "value", None), ast.Constant) \
                and isinstance(cuerpo[0].value.value, str):
            cuerpo = cuerpo[1:]
        sentencias = sum(1 for c in cuerpo for x in ast.walk(c) if isinstance(x, ast.stmt))
        huella = ast.dump(ast.Module(body=cuerpo, type_ignores=[]), annotate_fields=False) \
            if sentencias >= MIN_DUPLICADO else ""
        salida.append((n.name, n.lineno, (n.end_lineno or n.lineno) - n.lineno + 1, huella))
    return salida


def _adornos(agregadas: dict[str, list[tuple[int, str]]]) -> list[str]:
    sitios = []
    for archivo, lineas in agregadas.items():
        if not archivo.endswith(_CODIGO):
            continue
        for n, linea in lineas:
            m = _COMENTARIO.search(linea)
            if not m or ('"' in linea[:m.start()] or "'" in linea[:m.start()]):  # un # dentro de un texto no es comentario
                continue
            nota = m.group(1).strip()
            motivo = "usa emojis de adorno" if _EMOJI.search(nota) else \
                next((que for patron, que in _ADORNOS if patron.search(nota)), "")
            if motivo:
                sitios.append(f"{archivo}:{n} ({motivo})")
    return sitios


def revisar(repo, base: str) -> dict:
    """Las señales de calidad del cambio de `base` a la copia de trabajo de `repo`.
    {"hallazgos": [{nivel «revisar»|«bien», texto}], "archivos": n}."""
    repo = Path(repo)
    hallazgos = []
    cambios = impacto._cambiados(repo, base)
    tocados = {r for e, r in cambios if e != "D"}
    nuevas_funciones: list[tuple[str, str, int, str]] = []   # (archivo, nombre, línea, huella)
    for estado, ruta in cambios:
        if estado == "D" or not ruta.endswith(_CODIGO) or impacto._es_prueba(ruta):
            continue
        try:
            despues = (repo / ruta).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        antes = impacto._git(repo, "show", f"{base}:{ruta}") if estado != "A" else None
        n_antes, n_despues = _lineas(antes), _lineas(despues)
        if n_despues >= LIMITE_ARCHIVO and (antes is None or n_antes < LIMITE_ARCHIVO):
            como = "nace con" if antes is None else f"pasa de {n_antes} a"
            hallazgos.append({"nivel": "revisar", "texto": f"{ruta} {como} {n_despues} líneas: conviene partirlo en "
                                                           f"archivos más pequeños antes de traerlo."})
        if ruta.endswith(".py"):
            previas = {(f[0], f[3]) for f in _funciones(antes or "")}
            largos_antes = {f[0]: f[2] for f in _funciones(antes or "")}
            for nombre, linea, largo, huella in _funciones(despues):
                if largo >= FUNCION_LARGA and largo > largos_antes.get(nombre, 0):
                    hallazgos.append({"nivel": "bien", "texto": f"«{nombre}» ({ruta}:{linea}) queda con {largo} "
                                                                f"líneas: más fácil de mantener si se parte."})
                if huella and (nombre, huella) not in previas:
                    nuevas_funciones.append((ruta, nombre, linea, huella))
    if nuevas_funciones:
        hallazgos += _duplicados(repo, nuevas_funciones, tocados)
    sitios = _adornos(impacto.lineas_agregadas(repo, base))
    if sitios:
        hallazgos.append({"nivel": "bien", "texto": f"{len(sitios)} comentario(s) con adornos de IA: "
                                                    + "; ".join(sitios[:4]) + (" …" if len(sitios) > 4 else "")})
    return {"hallazgos": hallazgos, "archivos": len(cambios)}


def _duplicados(repo: Path, nuevas: list[tuple[str, str, int, str]], tocados: set[str]) -> list[dict]:
    """Una función nueva (o reescrita) cuyo cuerpo ya existe en otra función del proyecto: lógica copiada en vez de
    reutilizada. Se compara contra los .py versionados y contra las otras funciones nuevas."""
    apariciones: dict[str, list[tuple[str, str, int]]] = {}
    for ruta in sorted(set((impacto._git(repo, "ls-files", "*.py") or "").splitlines()) | tocados):
        if not ruta.endswith(".py") or impacto._es_prueba(ruta):
            continue
        try:
            texto = (repo / ruta).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for nombre, linea, _largo, huella in _funciones(texto):
            if huella:
                apariciones.setdefault(huella, []).append((ruta, nombre, linea))
    salida, pares = [], set()
    for ruta, nombre, linea, huella in nuevas:
        otro = next((o for o in apariciones.get(huella, []) if (o[0], o[1]) != (ruta, nombre)), None)
        par = frozenset({(ruta, nombre), (otro[0], otro[1])}) if otro else None
        if otro and par not in pares:
            pares.add(par)
            salida.append({"nivel": "revisar", "texto": f"«{nombre}» ({ruta}:{linea}) repite el cuerpo de "
                                                        f"«{otro[1]}» ({otro[0]}:{otro[2]}): mejor reutilizar esa."})
    return salida
