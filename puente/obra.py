"""Esquema de una obra de Neutron: un trabajo grande partido en segmentos.

Cada segmento tiene un dueño distinto de los archivos, unos criterios y unas
dependencias entre segmentos (un DAG). Aquí solo hay lógica pura y un JSON:
no se llama a ningún modelo ni se lanza ninguna tarea.
"""

import copy
import json
import re
from pathlib import Path

from .config import DATOS

TIPOS = ("contrato", "diseno", "contenido", "codigo")
ESTADOS = ("pendiente", "en_curso", "hecho", "fallido")
ARCHIVO = DATOS / "obras.json"

# Nombre de obra o id de segmento: minúsculas, números y guiones.
_PATRON = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def _normal(ruta) -> str:
    """Normaliza una ruta para comparar: barras / y minúsculas."""
    return str(ruta).replace("\\", "/").strip().lower()


def _ruta_relativa(ruta) -> bool:
    """True si es una ruta relativa y no intenta salir de la carpeta."""
    if not isinstance(ruta, str) or not ruta.strip():
        return False
    texto = ruta.strip()
    if texto.startswith(("/", "\\")):
        return False
    if re.match(r"^[a-zA-Z]:", texto):
        return False
    if "\x00" in texto:
        return False
    return ".." not in _normal(texto).split("/")


def _segmentos(obra: dict) -> list[dict]:
    """Los segmentos de la obra que sean objetos con id."""
    segmentos = obra.get("segmentos") if isinstance(obra, dict) else None
    if not isinstance(segmentos, list):
        return []
    return [s for s in segmentos if isinstance(s, dict) and isinstance(s.get("id"), str)]


def _ciclo(ids: list[str], deps: dict[str, list[str]]) -> list[str] | None:
    """Devuelve el camino de un ciclo (a → b → a) o None si no hay."""
    color: dict[str, int] = {}
    camino: list[str] = []
    posicion: dict[str, int] = {}

    def visitar(nodo: str) -> list[str] | None:
        color[nodo] = 1
        posicion[nodo] = len(camino)
        camino.append(nodo)
        for dep in deps.get(nodo, []):
            if dep not in color:
                encontrado = visitar(dep)
                if encontrado:
                    return encontrado
            elif color[dep] == 1:
                return camino[posicion[dep]:] + [dep]
        color[nodo] = 2
        camino.pop()
        posicion.pop(nodo, None)
        return None

    for nodo in ids:
        if nodo not in color:
            encontrado = visitar(nodo)
            if encontrado:
                return encontrado
    return None


def validar(obra: dict) -> list[str]:
    """Revisa una obra sin ningún modelo y devuelve los errores en español.

    Lista vacía = obra válida.
    """
    if not isinstance(obra, dict):
        return ["la obra debe ser un objeto con «nombre» y «segmentos»."]

    errores: list[str] = []

    nombre = obra.get("nombre")
    if not isinstance(nombre, str) or not nombre.strip():
        errores.append("falta el nombre de la obra.")
    elif not _PATRON.match(nombre):
        errores.append(
            f"el nombre «{nombre}» no sirve: usa minúsculas, números y guiones, "
            "empezando por letra o número (máximo 41)."
        )

    segmentos = obra.get("segmentos")
    if not isinstance(segmentos, list) or not segmentos:
        errores.append("la obra necesita al menos un segmento.")
        return errores

    ids: list[str] = []
    vistos: set[str] = set()
    for i, seg in enumerate(segmentos, 1):
        if not isinstance(seg, dict):
            errores.append(f"el segmento {i} no es un objeto con «id» y «tipo».")
            continue
        sid = seg.get("id")
        if not isinstance(sid, str) or not _PATRON.match(sid):
            errores.append(
                f"el id del segmento {i} («{sid}») no sirve: usa minúsculas, "
                "números y guiones."
            )
            continue
        if sid in vistos:
            errores.append(f"el id «{sid}» está repetido.")
            continue
        vistos.add(sid)
        ids.append(sid)
        if seg.get("tipo") not in TIPOS:
            errores.append(
                f"el segmento «{sid}» tiene un tipo desconocido; usa "
                f"{', '.join(TIPOS)}."
            )
        criterios = seg.get("criterios")
        if not isinstance(criterios, list) or not any(
            isinstance(c, str) and c.strip() for c in criterios
        ):
            errores.append(
                f"el segmento «{sid}» necesita criterios: cómo se sabe que está bien."
            )

    # Cada archivo tiene un solo dueño.
    duenos: dict[str, tuple[str, str]] = {}
    for seg in segmentos:
        if not isinstance(seg, dict) or seg.get("id") not in vistos:
            continue
        sid = seg["id"]
        archivos = seg.get("archivos", [])
        if not isinstance(archivos, list):
            errores.append(f"«{sid}»: los archivos van en una lista.")
            continue
        for archivo in archivos:
            if not _ruta_relativa(archivo):
                errores.append(f"«{archivo}» no es una ruta relativa válida.")
                continue
            clave = _normal(archivo)
            if clave in duenos:
                otro, original = duenos[clave]
                if otro != sid:
                    errores.append(
                        f"«{original}» es de «{otro}» y de «{sid}»: "
                        "cada archivo tiene un solo dueño."
                    )
                continue
            duenos[clave] = (sid, archivo.strip())

    # Dependencias a segmentos que existen.
    deps: dict[str, list[str]] = {}
    for seg in segmentos:
        if not isinstance(seg, dict) or seg.get("id") not in vistos:
            continue
        sid = seg["id"]
        declaradas = seg.get("depende_de", [])
        if declaradas is None:
            declaradas = []
        if not isinstance(declaradas, list):
            errores.append(f"«{sid}»: «depende_de» va en una lista.")
            continue
        deps[sid] = [d for d in declaradas if isinstance(d, str)]
        for dep in declaradas:
            if dep not in vistos:
                errores.append(f"«{sid}» depende de «{dep}», que no existe.")

    camino = _ciclo(ids, deps)
    if camino:
        errores.append("hay un ciclo: " + " → ".join(camino))

    return errores


def capas(obra: dict) -> list[list[str]]:
    """Ordena los segmentos por capas: cada capa se puede hacer en paralelo."""
    segmentos = _segmentos(obra)
    ids = [s["id"] for s in segmentos]
    restantes: dict[str, list[str]] = {}
    for seg in segmentos:
        declaradas = seg.get("depende_de") or []
        if not isinstance(declaradas, list):
            declaradas = []
        restantes[seg["id"]] = [
            d for d in dict.fromkeys(declaradas) if isinstance(d, str) and d in ids
        ]

    hechos: set[str] = set()
    resultado: list[list[str]] = []
    while restantes:
        capa = [
            sid
            for sid in ids
            if sid in restantes and all(d in hechos for d in restantes[sid])
        ]
        if not capa:
            faltan = sorted(
                {d for deps in restantes.values() for d in deps if d not in ids}
            )
            if faltan:
                raise ValueError(
                    "hay dependencias a segmentos que no existen: "
                    + ", ".join(faltan)
                    + "."
                )
            raise ValueError("hay un ciclo entre los segmentos: no se pueden ordenar.")
        resultado.append(capa)
        for sid in capa:
            hechos.add(sid)
            del restantes[sid]
    return resultado


def listos(
    obra: dict, hechos: set[str], en_curso: set[str] = frozenset()
) -> list[str]:
    """Ids que ya se pueden empezar: sus dependencias están hechas."""
    hechos = set(hechos)
    en_curso = set(en_curso)
    salida: list[str] = []
    for seg in _segmentos(obra):
        sid = seg["id"]
        if sid in hechos or sid in en_curso:
            continue
        deps = seg.get("depende_de") or []
        if not isinstance(deps, list):
            continue
        if all(d in hechos for d in deps):
            salida.append(sid)
    return salida


def dueno(obra: dict, archivo: str) -> str | None:
    """El id del segmento dueño de ese archivo, o None si no es de nadie."""
    clave = _normal(archivo)
    for seg in _segmentos(obra):
        archivos = seg.get("archivos") or []
        if not isinstance(archivos, list):
            continue
        for suyo in archivos:
            if _normal(suyo) == clave:
                return seg["id"]
    return None


def _leer() -> dict:
    """Lee todas las obras guardadas; un archivo roto cuenta como vacío."""
    if not Path(ARCHIVO).exists():
        return {}
    try:
        todas = json.loads(Path(ARCHIVO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return todas if isinstance(todas, dict) else {}


def guardar(obra: dict) -> None:
    """Valida y guarda la obra junto a las demás, con estado «pendiente»."""
    errores = validar(obra)
    if errores:
        raise ValueError("; ".join(errores))

    limpia = copy.deepcopy(obra)
    estado = limpia.get("estado")
    if not isinstance(estado, dict):
        estado = {}
        limpia["estado"] = estado
    for seg in limpia["segmentos"]:
        estado.setdefault(seg["id"], "pendiente")

    todas = _leer()
    todas[limpia["nombre"]] = limpia

    archivo = Path(ARCHIVO)
    archivo.parent.mkdir(parents=True, exist_ok=True)
    archivo.write_text(
        json.dumps(todas, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def cargar(nombre: str) -> dict | None:
    """Devuelve la obra guardada con ese nombre, o None si no existe."""
    todas = _leer()
    obra = todas.get(nombre)
    return obra if isinstance(obra, dict) else None


def listar() -> list[str]:
    """Los nombres de las obras guardadas, en orden alfabético."""
    return sorted(_leer())


def marcar(nombre: str, segmento: str, estado: str) -> dict:
    """Cambia el estado de un segmento y devuelve la obra ya guardada."""
    if estado not in ESTADOS:
        raise ValueError(
            f"estado desconocido: «{estado}»; usa {', '.join(ESTADOS)}."
        )
    obra = cargar(nombre)
    if obra is None:
        raise ValueError(f"no existe la obra «{nombre}».")
    ids = [seg.get("id") for seg in _segmentos(obra)]
    if segmento not in ids:
        raise ValueError(f"«{nombre}» no tiene el segmento «{segmento}».")
    actual = obra.get("estado")
    if not isinstance(actual, dict):
        actual = {}
        obra["estado"] = actual
    actual[segmento] = estado
    guardar(obra)
    return obra
