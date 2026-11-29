"""El plan de Neutron v2: esquema JSON, lectura del texto del modelo y verificación
determinista sin modelos (DISENO_NEUTRON_V2.md, sección 5.2).

Un plan es un dict con «objetivo» y «pasos». Cada paso lleva su número, qué hace,
los archivos que puede tocar, sus criterios y cómo se comprueba. Para un cambio
pequeño sobre un archivo que ya existe, el paso puede llevar el texto exacto a
buscar y su reemplazo, en vez de dejar que el modelo adivine dónde va.
"""

import json
import re
from pathlib import Path

MAX_PASOS = 8
MAX_ARCHIVOS = 5

# Frases que delatan un paso que junta varias tareas (regla 3). La «y» va al
# principio de palabra para no confundirla con «hoy», «muy», «soy»…
_COMPUESTO = re.compile(r"(?<!\S)y\s+(?:luego|despu[eé]s|tambi[eé]n)|;\s*luego", re.IGNORECASE)

# Marcadores de decisiones sin tomar. Los acrónimos van en mayúsculas; las frases,
# sin importar mayúsculas.
_PENDIENTES = (("TBD", False), ("TODO", False), ("por definir", True), ("pendiente de decidir", True))


def _normalizar(texto: str) -> str:
    """Minúsculas y espacios de más juntados: para comparar criterios sin que un
    salto de línea o unas mayúsculas los hagan parecer distintos."""
    return " ".join(str(texto).lower().split())


def _textos(valor) -> list[str]:
    """Todas las cadenas que hay dentro del plan, a cualquier nivel."""
    if isinstance(valor, str):
        return [valor]
    if isinstance(valor, dict):
        return [t for v in valor.values() for t in _textos(v)]
    if isinstance(valor, (list, tuple)):
        return [t for v in valor for t in _textos(v)]
    return []


def _ruta_valida(ruta, carpeta: Path) -> str | None:
    """None si la ruta es relativa y queda dentro de la carpeta; si no, el motivo."""
    if not isinstance(ruta, str) or not ruta.strip():
        return "hay un archivo sin nombre."
    if re.match(r"^[a-zA-Z]:", ruta) or Path(ruta).is_absolute():
        return f"«{ruta}» no es una ruta relativa: sin rutas absolutas ni letras de unidad."
    partes = [p for p in re.split(r"[\\/]+", ruta) if p]
    if ".." in partes:
        return f"«{ruta}» se sale de la carpeta: no se admite «..»."
    if ".git" in partes or ".venv" in partes:
        return f"«{ruta}» está dentro de una carpeta interna (.git o .venv)."
    if partes and partes[-1].startswith(".env"):
        return f"«{ruta}» es un archivo de entorno (.env): no se toca."
    try:
        resuelto = (carpeta / ruta).resolve()
    except (OSError, ValueError):
        return f"«{ruta}» no es una ruta válida."
    if not resuelto.is_relative_to(carpeta):
        return f"«{ruta}» queda fuera de la carpeta del proyecto."
    return None


def _revisar_paso(errores: list[str], paso: dict, n: int, carpeta: Path, max_archivos: int) -> None:
    """Reglas de un solo paso: número, objetivo, archivos, criterios y comprobación."""
    pid = paso.get("id")
    if not isinstance(pid, int) or isinstance(pid, bool):
        errores.append(f"al paso {n} le falta su número (id).")

    objetivo = paso.get("objetivo")
    if not isinstance(objetivo, str) or not objetivo.strip():
        errores.append(f"al paso {n} le falta su objetivo.")
    elif _COMPUESTO.search(objetivo):
        errores.append(f"el paso {n} es compuesto: junta varias tareas (lleva «y luego», «y después»…); divídelo.")

    archivos = paso.get("archivos")
    if not isinstance(archivos, list):
        errores.append(f"los archivos del paso {n} deben ser una lista.")
    else:
        if len(archivos) > max_archivos:
            errores.append(f"el paso {n} toca demasiados archivos (máximo {max_archivos}).")
        for ruta in archivos:
            motivo = _ruta_valida(ruta, carpeta)
            if motivo:
                errores.append(f"paso {n}: {motivo}")

    criterios = paso.get("criterios")
    if not isinstance(criterios, list):
        errores.append(f"los criterios del paso {n} deben ser una lista.")
    elif not criterios:
        errores.append(f"el paso {n} necesita al menos un criterio.")

    if not isinstance(paso.get("comprobacion"), str) or not paso["comprobacion"].strip():
        errores.append(f"al paso {n} le falta la comprobación (cómo se verifica).")

    if "buscar" in paso and not isinstance(paso.get("buscar"), str):
        errores.append(f"el texto a buscar del paso {n} debe ser texto.")
    if "reemplazar" in paso and not isinstance(paso.get("reemplazar"), str):
        errores.append(f"el reemplazo del paso {n} debe ser texto.")
    _buscar(errores, paso, n, carpeta)


def _buscar(errores: list[str], paso: dict, n: int, carpeta: Path) -> None:
    """La regla del texto a buscar: reemplazo, un único archivo que exista y que
    el texto aparezca exactamente una vez."""
    if "buscar" not in paso:
        return
    if "reemplazar" not in paso:
        errores.append(f"el paso {n} dice qué buscar pero no qué poner en su lugar (reemplazar).")
    archivos = paso.get("archivos")
    if not isinstance(archivos, list) or len(archivos) != 1:
        errores.append(f"el paso {n} busca texto, así que debe tocar un único archivo.")
        return
    ruta = archivos[0]
    if not isinstance(paso.get("buscar"), str) or _ruta_valida(ruta, carpeta) is not None:
        return  # el problema ya quedó apuntado arriba
    destino = (carpeta / ruta).resolve()
    if not destino.is_file():
        errores.append(f"el paso {n} quiere cambiar «{ruta}», pero ese archivo no existe.")
        return
    veces = destino.read_text(encoding="utf-8", errors="replace").count(paso["buscar"])
    if veces != 1:
        errores.append(f"el paso {n} busca un texto que aparece {veces} veces en «{ruta}»; "
                       f"debe aparecer exactamente una.")


def _obligatorios(errores: list[str], pasos: list, obligatorios) -> None:
    """Cada criterio obligatorio tiene que estar en los criterios de algún paso."""
    presentes = [_normalizar(c) for p in pasos if isinstance(p, dict)
                 for c in (p.get("criterios") or []) if isinstance(c, str)]
    for oblig in obligatorios:
        esperado = _normalizar(oblig)
        if not any(esperado in c for c in presentes):
            errores.append(f"falta el criterio obligatorio: {oblig}")


def _pendientes(errores: list[str], plan: dict) -> None:
    """Ningún texto del plan puede dejar una decisión sin tomar (TBD, por definir…)."""
    vistos = set()
    for texto in _textos(plan):
        for marcador, sin_mayus in _PENDIENTES:
            t = texto.lower() if sin_mayus else texto
            if marcador in t and marcador not in vistos:
                vistos.add(marcador)
                errores.append(f"hay una decisión pendiente: «{marcador}».")


def validar(plan, carpeta: str, obligatorios=(), max_pasos: int = MAX_PASOS,
            max_archivos: int = MAX_ARCHIVOS) -> list[str]:
    """Revisa el plan sin ningún modelo y devuelve los errores en español, uno por
    línea para una persona no técnica. Lista vacía = plan válido."""
    errores: list[str] = []
    if not isinstance(plan, dict):
        return ["el plan debe ser un objeto con «objetivo» y «pasos»."]
    carpeta = Path(carpeta).resolve()

    objetivo = plan.get("objetivo")
    if not isinstance(objetivo, str) or not objetivo.strip():
        errores.append("falta el objetivo del plan (qué se va a hacer).")

    pasos = plan.get("pasos")
    if not isinstance(pasos, list):
        errores.append("faltan los pasos: una lista de pasos ordenados.")
        _pendientes(errores, plan)
        return errores

    if not 1 <= len(pasos) <= max_pasos:
        errores.append(f"el plan debe tener entre 1 y {max_pasos} pasos, y tiene {len(pasos)}.")

    ids = []
    for i, paso in enumerate(pasos, 1):
        if not isinstance(paso, dict):
            errores.append(f"el paso {i} no es un objeto con su número (id).")
            continue
        _revisar_paso(errores, paso, i, carpeta, max_archivos)
        pid = paso.get("id")
        if isinstance(pid, int) and not isinstance(pid, bool):
            ids.append(pid)

    if ids != list(range(1, len(pasos) + 1)):
        errores.append("los pasos van numerados del 1 en adelante, seguidos y en orden.")

    _obligatorios(errores, pasos, obligatorios)
    _pendientes(errores, plan)
    return errores


def _cierre(texto: str, inicio: int) -> int | None:
    """La posición de la llave que cierra el objeto abierto en inicio, sin contar
    las llaves que van dentro de cadenas; None si no cierra."""
    profundidad = 0
    en_texto = False
    escapar = False
    for i in range(inicio, len(texto)):
        c = texto[i]
        if en_texto:
            if escapar:
                escapar = False
            elif c == "\\":
                escapar = True
            elif c == '"':
                en_texto = False
            continue
        if c == '"':
            en_texto = True
        elif c == "{":
            profundidad += 1
        elif c == "}":
            profundidad -= 1
            if profundidad == 0:
                return i
    return None


def _primer_objeto(texto: str):
    """El primer {...} balanceado que además se pueda leer como JSON."""
    inicio = texto.find("{")
    while inicio != -1:
        fin = _cierre(texto, inicio)
        if fin is not None:
            try:
                valor = json.loads(texto[inicio:fin + 1])
            except ValueError:
                valor = None
            if isinstance(valor, dict):
                return valor
        inicio = texto.find("{", inicio + 1)
    return None


def cargar(texto: str) -> dict:
    """Saca el plan del texto que devolvió el modelo: el primer objeto JSON
    balanceado que se pueda leer, venga en un bloque ```json o con texto alrededor."""
    if not isinstance(texto, str):
        raise ValueError("No se encontró un plan: lo que llegó no es texto.")
    valor = _primer_objeto(texto)
    if not isinstance(valor, dict):
        raise ValueError("No se encontró un plan (objeto JSON) en el texto.")
    return valor


def esquema() -> dict:
    """El JSON Schema (draft 2020-12) del plan, para dárselo al modelo que planifica."""
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Plan de Neutron",
        "description": "Un plan con su objetivo y los pasos, uno a uno.",
        "type": "object",
        "required": ["objetivo", "pasos"],
        "additionalProperties": False,
        "properties": {
            "objetivo": {"type": "string", "minLength": 1},
            "pasos": {
                "type": "array",
                "minItems": 1,
                "maxItems": MAX_PASOS,
                "items": {"$ref": "#/$defs/paso"},
            },
        },
        "$defs": {
            "paso": {
                "type": "object",
                "required": ["id", "objetivo", "archivos", "criterios", "comprobacion"],
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "integer", "minimum": 1},
                    "objetivo": {
                        "type": "string",
                        "minLength": 1,
                        "description": "Una sola tarea: sin «y luego», «y después» ni «y también».",
                    },
                    "archivos": {
                        "type": "array",
                        "maxItems": MAX_ARCHIVOS,
                        "items": {"type": "string"},
                        "description": "Rutas relativas dentro de la carpeta; no .git/, .venv/ ni .env.",
                    },
                    "criterios": {"type": "array", "minItems": 1, "items": {"type": "string"}},
                    "comprobacion": {"type": "string", "minLength": 1},
                    "buscar": {"type": "string", "description": "Texto exacto a cambiar (junto a reemplazar y un único archivo)."},
                    "reemplazar": {"type": "string", "description": "Texto que sustituye al buscado."},
                },
            },
        },
    }
