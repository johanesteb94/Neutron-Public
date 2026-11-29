"""Explica a una persona que no lee código qué cambió una tarea, para que la apruebe.

Dos partes:
1. Señales comprobadas sin modelo: archivos nuevos o borrados, dependencias nuevas,
   posibles secretos en las líneas que se agregan y el tamaño del cambio.
2. Un resumen en palabras simples que escribe un modelo local (Ollama) a partir del diff.

Todo es local: el diff no sale de la máquina. El resumen del modelo es una pista, no
una decisión: las señales se calculan con regex y son las que hay que revisar de verdad.
"""

import re
from pathlib import Path

from . import auditoria, modelos, procesos, registro

TOPE_RESUMEN = 6000
PROMPT_RESUMEN = (
    "Explica para alguien que no programa, en máximo 150 palabras: qué cambia y para qué; "
    "qué podría salir mal; cómo probarlo. No inventes: si no se ve en el diff, no lo digas."
)


def _diff_del_directorio(directorio: str, base: str) -> str:
    """El diff contra el commit base con el árbol de trabajo, si no quedó guardado en el registro."""
    try:
        r = procesos.correr(["git", "-C", directorio, "diff", base],
                            capture_output=True, encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return r.stdout if r.returncode == 0 and r.stdout else ""


def _dependencia(ruta: str, texto: str) -> str:
    """La línea si agrega una dependencia en requirements*.txt o pyproject.toml; si no, ''."""
    nombre = Path(ruta).name
    linea = texto.strip()
    if not linea or linea.startswith("#"):
        return ""
    if nombre.startswith("requirements") and nombre.endswith(".txt"):
        return linea
    if nombre == "pyproject.toml":
        # Un paquete con restricción de versión; no la línea que abre la lista de dependencias.
        if re.match(r'^["\']?[A-Za-z0-9._-]+["\']?\s*[<>=!~^]', linea) and not linea.endswith(("[", "{")):
            return linea
    return ""


def _analizar(diff: str) -> dict:
    """Recorre el diff y junta las señales comprobables sin modelo."""
    nuevos, borrados, dependencias, secretos = [], [], [], []
    archivos = agregadas = quitadas = 0
    actual = None
    numero = 0
    en_hunk = False

    def cerrar():
        nonlocal actual
        if actual:
            ruta = actual["ruta"]
            if actual["nuevo"] and ruta:
                nuevos.append(ruta)
            if actual["borrado"] and ruta:
                borrados.append(ruta)
        actual = None

    for linea in diff.splitlines():
        if linea.startswith("diff --git "):
            cerrar()
            archivos += 1
            m = re.search(r" b/(.+)$", linea)
            actual = {"ruta": m.group(1) if m else "", "nuevo": False, "borrado": False}
            en_hunk = False
            numero = 0
        elif actual is None:
            continue
        elif linea.startswith("new file mode"):
            actual["nuevo"] = True
        elif linea.startswith("deleted file mode"):
            actual["borrado"] = True
        elif linea.startswith("--- ") and linea[4:].strip() != "/dev/null":
            actual["ruta"] = actual["ruta"] or linea[4:].strip()[2:]
        elif linea.startswith("+++ ") and linea[4:].strip() != "/dev/null":
            actual["ruta"] = linea[4:].strip()[2:]
        elif linea.startswith("@@"):
            en_hunk = True
            m = re.search(r"\+(\d+)", linea)
            numero = int(m.group(1)) if m else 0
        elif en_hunk:
            if linea.startswith("+"):
                agregadas += 1
                texto = linea[1:]
                ruta = actual["ruta"]
                dep = _dependencia(ruta, texto)
                if dep:
                    dependencias.append(dep)
                for h in auditoria.buscar_secretos_en_lineas([(numero, texto)], ruta):
                    secretos.append((h["archivo"], h["linea"], h["tipo"]))
                numero += 1
            elif linea.startswith("-"):
                quitadas += 1
            elif linea.startswith(" ") or not linea.strip():
                numero += 1
    cerrar()
    return {"nuevos": nuevos, "borrados": borrados, "dependencias": dependencias,
            "secretos": secretos, "archivos": archivos,
            "agregadas": agregadas, "quitadas": quitadas}


def _resumen(diff: str) -> str:
    """El resumen del modelo local. Si no hay diff, falla o vuelve vacío, lo dice en vez de inventar."""
    if not diff.strip():
        return "(sin resumen del modelo local: no hay diff)"
    try:
        texto = modelos.ollama_chat(PROMPT_RESUMEN + "\n\n--- diff ---\n" + diff[:TOPE_RESUMEN], pensar=False)
    except Exception as e:
        return f"(sin resumen del modelo local: {type(e).__name__}: {str(e)[:120]})"
    texto = (texto or "").strip()
    return texto or "(sin resumen del modelo local: el modelo devolvió una respuesta vacía)"


def _senales(r: dict) -> list[str]:
    lineas = []
    if r["nuevos"]:
        lineas.append("Archivos nuevos: " + ", ".join(r["nuevos"]))
    if r["borrados"]:
        lineas.append("Archivos borrados: " + ", ".join(r["borrados"]))
    if r["dependencias"]:
        lineas.append("Dependencias nuevas: " + ", ".join(r["dependencias"]))
    if r["secretos"]:
        lineas.append("Posibles secretos en líneas nuevas: " +
                      "; ".join(f"{a}:{n} ({t})" for a, n, t in r["secretos"]))
    lineas.append(f"Tamaño: {r['archivos']} archivo(s), +{r['agregadas']}/−{r['quitadas']} líneas")
    return lineas


def explicar(tid: int) -> str:
    """Lo que el dueño lee antes de aprobar: resumen del modelo local + señales comprobadas."""
    t = registro.tarea(registro.conectar(), tid)
    if not t:
        return f"No existe la tarea {tid}."
    diff = (t.get("diff") or "").strip()
    if not diff and t.get("directorio") and t.get("base"):
        diff = _diff_del_directorio(t["directorio"], t["base"]).strip()
    r = _analizar(diff)
    partes = ["Resumen (modelo local, pista):", _resumen(diff), "", "Señales comprobadas:"]
    partes += ["- " + linea for linea in _senales(r)]
    return "\n".join(partes)
