"""El resumen de un proyecto: QUÉ es y QUÉ se quiere lograr, escrito por un modelo LOCAL (el dueño, 2026-11-23).

Sin esto, un ejecutor lee todo el código y aun así no sabe para qué trabaja (el video «¿Quién es Neutron?» salió
genérico: OpenCode leyó el proyecto y no encontró su estilo ni su propósito). Resumen + directorio son la memoria
compartida que toda IA lee antes de trabajar: la versión corta entra en cada encargo del proyecto.

- El código junta los HECHOS: README, CLAUDE.md/AGENTS.md, OBJETIVO, PROGRESO, el mapa (entradas y núcleo, por AST) y
  los últimos commits; el modelo local solo los ordena en secciones fijas. Lo que cite como archivo y no exista se quita.
- Se guarda en `directorio/PROYECTO.md` si el proyecto tiene directorio (va a git y viaja); si no, en
  `.neutron/PROYECTO.md` (git lo ignora: no se escribe en el código del dueño). Al ser local, sirve para solo_local.
"""

import json
import re
from datetime import date
from pathlib import Path

from . import grafo, modelos, procesos
from .config import CONFIG

FUENTES = ("README.md", "README_DEV.md", "README.txt", "OBJETIVO.md", "CLAUDE.md", "AGENTS.md", "PROGRESO.md")
POR_FUENTE = 5000          # caracteres de cada documento (lo de arriba suele ser lo importante)
CORTO_MAX = 900            # lo que entra en cada encargo
SECCIONES = ("objetivo", "para_quien", "que_hace_hoy", "como_esta_armado", "estilo", "estado", "reglas")
TITULOS = {"objetivo": "Qué se quiere lograr", "para_quien": "Para quién", "que_hace_hoy": "Qué hace hoy",
           "como_esta_armado": "Cómo está armado", "estilo": "Estilo e identidad", "estado": "Estado y lo que sigue",
           "reglas": "Reglas que no se rompen"}
SISTEMA = ("Eres un redactor técnico. Con SOLO los hechos que te dan (documentos del proyecto, su mapa y sus commits) "
           "escribes el resumen del proyecto para que otra IA o una persona que llega entienda qué es y qué se quiere "
           "lograr. No inventes nada que no esté en los hechos; si algo no aparece, escribe «no consta». Responde JSON.")


def _modelo() -> str:
    return ((CONFIG.get("resumen_proyecto") or {}).get("modelo") or (CONFIG.get("lecciones") or {}).get("modelo")
            or CONFIG["ollama"].get("modelo_lector", ""))


def destino(repo) -> Path:
    repo = Path(repo)
    return (repo / "directorio" / "PROYECTO.md") if (repo / "directorio" / "README.md").is_file() \
        else (repo / ".neutron" / "PROYECTO.md")


def hechos(repo) -> dict:
    """Lo que el modelo puede usar, recortado: documentos, mapa (sin Graphify) y commits recientes."""
    repo = Path(repo)
    docs = {}
    for nombre in FUENTES:
        p = repo / nombre
        if p.is_file():
            docs[nombre] = p.read_text(encoding="utf-8", errors="replace")[:POR_FUENTE]
    mapa = {}
    try:
        m = grafo.mapa(repo, g={"simbolos": {}, "llamadas": [], "nodos": 0})
        if m:
            mapa = {"archivos_python": len(m["archivos"]), "entradas": m["entradas"][:12],
                    "nucleo": [f"{r} (lo usan {len(m['usado_por'][r])})" for r in m["nucleo"][:12]]}
    except Exception:  # noqa: BLE001 — sin mapa, el resumen sale de los documentos
        pass
    try:
        r = procesos.correr(["git", "log", "-25", "--format=%ad %s", "--date=short"], cwd=str(repo),
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        commits = (r.stdout or "").splitlines()
    except (OSError, ValueError):
        commits = []
    return {"proyecto": repo.name, "documentos": docs, "mapa": mapa, "commits_recientes": commits}


def _existe(repo: Path, texto: str) -> str:
    """Quita de un texto las rutas de archivo citadas que no existen (el modelo pequeño a veces inventa)."""
    def revisar(m):
        ruta = m.group(1)
        return m.group(0) if (repo / ruta).exists() else "«no consta»"
    return re.sub(r"`([\w./ -]+\.(?:py|md|html|js|json|yaml|bat|ps1))`", revisar, texto)


def redactar(repo, chat=None) -> dict:
    """Las secciones del resumen (dict sección → texto) y el resumen corto para los encargos."""
    repo = Path(repo)
    h = hechos(repo)
    chat = chat or (lambda p: modelos.ollama_chat(p, _modelo(), sistema=SISTEMA, formato_json=True,
                                                  tiempo_max=600, pensar=False))
    prompt = ("HECHOS:\n" + json.dumps(h, ensure_ascii=False)[:30000] + "\n\n"
              "Escribe en español sencillo un JSON con estas claves, cada una un párrafo de 2 a 5 frases: "
              + ", ".join(f'"{s}" ({TITULOS[s].lower()})' for s in SECCIONES)
              + ', y "corto": una sola frase de máximo 40 palabras que diga qué es el proyecto y qué se quiere lograr. '
              "Nombra archivos entre comillas invertidas solo si aparecen en los hechos.")
    try:
        dato = json.loads(re.search(r"\{.*\}", chat(prompt) or "", re.S).group(0))
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"el modelo local no devolvió el resumen ({e})") from None
    secciones = {s: _existe(repo, " ".join(str(dato.get(s) or "no consta").split())) for s in SECCIONES}
    corto = _existe(repo, " ".join(str(dato.get("corto") or secciones["objetivo"]).split()))[:400]
    return {"secciones": secciones, "corto": corto, "modelo": _modelo(), "fuentes": list(h["documentos"])}


def escribir(repo, chat=None, hoy: str | None = None, nombre: str = "") -> dict:
    repo = Path(repo)
    r = redactar(repo, chat)
    ruta = destino(repo)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    partes = [f"# {nombre or repo.name}: resumen del proyecto", "",
              f"> {r['corto']}", "",
              f"Lo escribió un modelo local ({r['modelo']}, {hoy or date.today().isoformat()}) con los documentos "
              f"({', '.join(r['fuentes']) or 'ninguno'}), el mapa del código y los últimos commits. Es la memoria "
              "compartida: toda IA lo lee antes de trabajar, junto con el directorio. Si algo está mal, se corrige aquí.", ""]
    for s in SECCIONES:
        partes += [f"## {TITULOS[s]}", "", r["secciones"][s], ""]
    ruta.write_text("\n".join(partes), encoding="utf-8")
    return {**r, "ruta": str(ruta)}


def corto(repo) -> str:
    """La versión que entra en cada encargo: la frase de arriba, el objetivo y el estilo (sin modelo: lee el archivo)."""
    ruta = destino(repo)
    try:
        texto = ruta.read_text(encoding="utf-8")
    except OSError:
        return ""
    frase = re.search(r"^> (.+)$", texto, re.M)
    def seccion(titulo):
        m = re.search(rf"^## {re.escape(titulo)}\n\n(.+?)(?=\n## |\Z)", texto, re.S | re.M)
        return " ".join(m.group(1).split()) if m else ""
    partes = [frase.group(1) if frase else "", "Objetivo: " + seccion(TITULOS["objetivo"]),
              "Estilo: " + seccion(TITULOS["estilo"]), "Reglas: " + seccion(TITULOS["reglas"])]
    texto_corto = " ".join(p for p in partes if p and not p.endswith(": "))
    rel = ruta.relative_to(Path(repo)).as_posix()
    return (texto_corto[:CORTO_MAX] + f" (Completo en {rel}; qué hace cada archivo: directorio/ o .neutron/mapa/.)")
