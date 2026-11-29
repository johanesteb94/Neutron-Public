"""Poner al día el directorio de un proyecto (`directorio/` con README, áreas y archivos.txt) con un modelo LOCAL.

El directorio explica el *para qué* de cada archivo (la guía de teléfono dice el *dónde*). Lo escribieron IAs de nube
el 2026-11-04; desde entonces llegaron 250 archivos. el dueño (2026-11-23): «esto debe hacértelo una IA local».
- El código pone los HECHOS de cada archivo nuevo: su propósito (docstring o título), qué usa y quién lo usa (AST, de
  grafo.mapa sin Graphify) y sus funciones; el modelo local (bonsai, sin pensar) solo los redacta en una línea.
- El código valida: una línea que nombra un archivo o módulo que no existe se descarta y se usa el propósito.
- Lo que no es código (.md, .csv, .json…) no gasta modelo: su título, o una línea por carpeta de datos.
- Las líneas del modelo llevan [m]; los archivos que ya no existen salen de los documentos; archivos.txt se rehace.
"""

import json
import re
from datetime import date
from pathlib import Path

from . import directorio, grafo, modelos
from .config import CONFIG

CODIGO = {".py", ".ps1", ".bat", ".cmd", ".js", ".mjs", ".html", ".htm", ".sh"}
SIN_DOCUMENTO = {"TABLERO.md", "proyectos.yaml"}    # bóveda: no va a git
# Carpetas de datos: una línea por carpeta, no por archivo.
DATOS = (re.compile(r"^skill/[^/]+/data/"), re.compile(r"^borradores/[^/]+/fuentes/[^/]+/"),
         re.compile(r"^skill/[^/]+/(references|assets|templates)/"))
SISTEMA = ("Eres redactor técnico. Con SOLO los hechos que te dan, escribes UNA línea en español para alguien que "
           "empieza a programar: qué hace el archivo y con qué otras piezas habla. No inventes nombres. Responde JSON.")


def _area(ruta: str) -> str:
    if ruta.startswith("puente/"):
        return "puente.md"
    if ruta.startswith(("scripts/", "tests/")):
        return "scripts-y-pruebas.md"
    return "documentos-y-configuracion.md"


def _cubiertos(carpeta: Path) -> list[str]:
    try:
        lineas = (carpeta / "archivos.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [re.sub(r"^[-* ]*", "", l).strip("`").strip() for l in lineas if l.strip() and not l.startswith("#")]


def pendientes(repo) -> dict:
    """Qué archivos versionados no están en el directorio y cuáles del directorio ya no existen."""
    repo = Path(repo)
    hoy = sorted(r for r in grafo._listar(repo) if (repo / r).is_file() and r.split("/")[-1] not in SIN_DOCUMENTO
                 and not r.startswith(("directorio/", ".neutron/")))
    antes = _cubiertos(repo / "directorio")
    return {"nuevos": [r for r in hoy if r not in set(antes)], "quitados": [r for r in antes if r not in set(hoy)],
            "hoy": hoy}


def _carpeta_de_datos(ruta: str) -> str | None:
    for patron in DATOS:
        m = patron.match(ruta)
        if m:
            return m.group(0)
    return None


def _hechos(repo: Path, ruta: str, m: dict | None) -> dict:
    info = directorio.analizar(repo / ruta) or {}
    hechos = {"archivo": ruta, "proposito": info.get("proposito", ""),
              "funciones": [s.get("nombre", s) if isinstance(s, dict) else str(s) for s in (info.get("simbolos") or [])][:6]}
    if m and ruta in m.get("usa", {}):
        hechos["usa"] = m["usa"][ruta][:6]
        hechos["lo_usan"] = m["usado_por"][ruta][:6]
    return hechos


def _nombres_validos(hoy: list[str]) -> set[str]:
    validos = set()
    for r in hoy:
        nombre = r.rsplit("/", 1)[-1]
        validos |= {r, nombre, nombre.rsplit(".", 1)[0]}
    return validos


def _valida(linea: str, validos: set[str]) -> bool:
    """¿Todo lo que parece un archivo o módulo nombrado existe? (`x.py`, `modulo`, palabras con .py/.md…)"""
    citados = re.findall(r"`([^`]+)`", linea) + re.findall(r"\b[\w./-]+\.(?:py|md|ps1|js|html|yaml|json)\b", linea)
    return all(c.strip() in validos or c.strip().rsplit("/", 1)[-1] in validos for c in citados)


def _modelo() -> str:
    return (CONFIG.get("directorio_doc") or {}).get("modelo") or CONFIG["ollama"].get("modelo_lector", "")


def redactar(hechos: dict, validos: set[str], chat=None) -> tuple[str, bool]:
    """(línea, la escribió el modelo). Si el modelo falla o nombra algo que no existe, el propósito tal cual."""
    respaldo = hechos.get("proposito") or "(sin descripción en el código)"
    chat = chat or (lambda p: modelos.ollama_chat(p, _modelo(), sistema=SISTEMA, formato_json=True,
                                                  tiempo_max=120, pensar=False))
    prompt = ("HECHOS:\n" + json.dumps(hechos, ensure_ascii=False, indent=1) +
              '\n\nEscribe la línea (máximo 30 palabras, sin repetir el nombre del archivo al principio). '
              'Responde solo {"linea": "..."}')
    try:
        dato = json.loads(re.search(r"\{.*\}", chat(prompt) or "", re.S).group(0))
        linea = " ".join(str(dato.get("linea") or "").split()).strip()
    except Exception:  # noqa: BLE001 — sin modelo o sin JSON: el propósito
        return respaldo, False
    linea = re.sub(r"^(este archivo|el archivo|este m[oó]dulo)\s+", "", linea, flags=re.I)
    if not (12 <= len(linea) <= 260) or not _valida(linea, validos):
        return respaldo, False
    return linea[0].upper() + linea[1:], True


def actualizar(repo, chat=None, al_avanzar=None, hoy_fecha: str | None = None) -> dict:
    """Pone al día directorio/: agrega lo nuevo (con el modelo local donde es código), quita lo que ya no existe y
    rehace archivos.txt. Devuelve cuántas líneas escribió el modelo, cuántas no y cuántas quitó."""
    repo = Path(repo)
    carpeta = repo / "directorio"
    if not (carpeta / "README.md").is_file():
        raise ValueError(f"{repo.name} no tiene directorio/README.md: este proyecto no tiene directorio que poner al día.")
    p = pendientes(repo)
    fecha = hoy_fecha or date.today().isoformat()
    try:
        m = grafo.mapa(repo, g={"simbolos": {}, "llamadas": [], "nodos": 0})
    except Exception:  # noqa: BLE001
        m = None
    validos = _nombres_validos(p["hoy"])
    lineas: dict[str, list[str]] = {}
    carpetas_datos: dict[str, int] = {}
    del_modelo = sin_modelo = 0
    for i, ruta in enumerate(p["nuevos"], 1):
        if al_avanzar:
            al_avanzar(i, len(p["nuevos"]), ruta)
        carpeta_datos = _carpeta_de_datos(ruta)
        if carpeta_datos:
            carpetas_datos[carpeta_datos] = carpetas_datos.get(carpeta_datos, 0) + 1
            continue
        if Path(ruta).suffix.lower() in CODIGO:
            texto, fue_modelo = redactar(_hechos(repo, ruta, m), validos, chat)
        else:
            info = directorio.analizar(repo / ruta) or {}
            texto, fue_modelo = (info.get("proposito") or "(documento o dato del proyecto)"), False
        del_modelo += fue_modelo
        sin_modelo += not fue_modelo
        lineas.setdefault(_area(ruta), []).append(f"- `{ruta}` — {texto}" + (" [m]" if fue_modelo else ""))
    for c, n in sorted(carpetas_datos.items()):
        lineas.setdefault(_area(c), []).append(f"- `{c}` — {n} archivos de datos de esta carpeta (tablas, listas o fuentes "
                                               "que lee su skill o su boceto).")
    quitadas = 0
    for doc in ("puente.md", "scripts-y-pruebas.md", "documentos-y-configuracion.md"):
        ruta_doc = carpeta / doc
        if not ruta_doc.is_file():
            continue
        texto = ruta_doc.read_text(encoding="utf-8")
        conservar = []
        for l in texto.splitlines():
            # Solo la línea DE ese archivo (empieza con él): otras lo pueden mencionar (catalogo.py habla de proyectos.yaml).
            if any(l.lstrip().startswith(f"- `{q}`") for q in p["quitados"]):
                quitadas += 1
                continue
            conservar.append(l)
        texto = "\n".join(conservar).rstrip() + "\n"
        if lineas.get(doc):
            texto += (f"\n## Agregado el {fecha}\n\nLo escribió un modelo local con los hechos del código (las líneas con "
                      "[m]; son una pista, confírmalas). Las demás salen del propio archivo.\n\n" + "\n".join(lineas[doc]) + "\n")
        ruta_doc.write_text(texto, encoding="utf-8")
    (carpeta / "archivos.txt").write_text("\n".join(p["hoy"]) + "\n", encoding="utf-8")
    readme = carpeta / "README.md"
    r = readme.read_text(encoding="utf-8")
    r = re.sub(r"La lista de archivos cubiertos está en `archivos.txt` \([^)]*\)",
               f"La lista de archivos cubiertos está en `archivos.txt` ({fecha})", r)
    readme.write_text(r, encoding="utf-8")
    return {"nuevos": len(p["nuevos"]), "del_modelo": del_modelo, "sin_modelo": sin_modelo,
            "carpetas_de_datos": len(carpetas_datos), "quitadas": quitadas, "modelo": _modelo()}
