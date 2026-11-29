"""C5 (DISENO_COLABORATIVO.md, tablero #69): una IA atascada pregunta en vez de adivinar.

El ejecutor escribe `.neutron/pregunta.md` y termina su turno. Al acabar la tarea, Neutron la lee, la
clasifica con el modelo local y la enruta:
- «ubicar» (dónde está algo): la responde la guía de teléfono y la tarea sigue sola (una vez por tarea);
- «decision» (la toma el dueño) y «criterio» (opinión técnica, Claude): la tarea queda en estado
  «pregunta» y aparece en pendientes(); `responder_pregunta` la retoma con la respuesta.

Al modelo local no se le pide un sí o un no (boceto de revisión de páginas del dueño, 2026-11-04): se le
pide el tipo, un resumen y la cita exacta de la pregunta que lo justifica, y la cita se comprueba.
Si el modelo falla o inventa la cita, decide una regla fija por palabras.
"""

import json
import re
import time
from pathlib import Path

from . import modelos
from .config import CONFIG

ARCHIVO = Path(".neutron") / "pregunta.md"
ARCHIVADAS = Path(".neutron") / "preguntas"
TIPOS = ("ubicar", "decision", "criterio")
MARCA_AUTO = "🧭 respuesta automática"

NOTA = ("\n\nSi te falta algo que NO puedes averiguar leyendo el proyecto (una decisión del dueño, un dato que no "
        "está, o dos caminos razonables y no sabes cuál quieren), no adivines: escribe tu pregunta en "
        ".neutron/pregunta.md (qué necesitas saber, por qué, y las opciones que ves), deja lo que ya hiciste y "
        "termina. Neutron te devuelve la respuesta y sigues desde ahí. Para dónde está algo, busca primero con "
        "grep en .neutron/guia/GUIA.md.")

SISTEMA = ("Clasificas preguntas que una IA programadora deja cuando se atasca. Respondes SOLO un objeto JSON, "
           "en español, sin texto fuera del JSON.")

PROMPT = """Pregunta de la IA:
<<<
{pregunta}
>>>

Tipos:
- "ubicar": quiere saber DÓNDE está algo del proyecto (un archivo, una función, una configuración).
- "decision": necesita que el dueño elija o apruebe algo (gustos, prioridades, gastar, publicar, borrar).
- "criterio": pide una opinión técnica sobre cómo hacerlo (diseño, enfoque, si algo es correcto).

Rellena esta plantilla JSON:
{{"tipo": "ubicar|decision|criterio", "resumen": "la pregunta en una frase corta", "cita": "las palabras EXACTAS de la pregunta que te hicieron elegir el tipo"}}"""

_PALABRAS = {
    "ubicar": ("dónde", "donde", "qué archivo", "que archivo", "en qué archivo", "cuál función", "cual funcion",
               "se define", "está definid", "esta definid", "ubicación", "ubicacion", "ruta de"),
    "decision": ("prefieres", "prefiere", "el dueño", "quieres que", "¿apruebas", "aprobar",
                 "decid", "elige", "elegir", "gastar", "publicar", "borrar"),
}


def _normal(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "").lower()).strip()


def por_palabras(pregunta: str) -> str:
    """La regla fija: ubicar o decisión si lo dicen sus palabras; si no, criterio (va a Claude)."""
    t = _normal(pregunta)
    for tipo in ("decision", "ubicar"):
        if any(p in t for p in _PALABRAS[tipo]):
            return tipo
    return "criterio"


def clasificar(pregunta: str, modelo: str = "") -> dict:
    """{"tipo", "resumen", "cita", "fuente"}: fuente «modelo» si el modelo local respondió con una cita que
    está de verdad en la pregunta; «palabras» si se usó la regla fija."""
    respaldo = {"tipo": por_palabras(pregunta), "resumen": pregunta.strip().splitlines()[0][:200] if pregunta.strip() else "",
                "cita": "", "fuente": "palabras"}
    try:
        crudo = modelos.ollama_chat(PROMPT.format(pregunta=pregunta[:3000]), sistema=SISTEMA, formato_json=True,
                                    modelo=modelo or CONFIG["ollama"].get("modelo_lector", ""), pensar=False,
                                    tiempo_max=60)
        datos = json.loads(crudo)
    except Exception:
        return respaldo
    tipo = str(datos.get("tipo", "")).strip().lower().replace("decisión", "decision")
    cita = str(datos.get("cita", "")).strip().strip("«»\"'")
    if tipo not in TIPOS or len(cita) < 4 or _normal(cita) not in _normal(pregunta):
        return respaldo | {"cita_rechazada": cita[:120]}
    resultado = {"tipo": tipo, "resumen": str(datos.get("resumen", "")).strip()[:200] or respaldo["resumen"],
                 "cita": cita[:200], "fuente": "modelo"}
    # Seguridad: si nombra al dueño o pide aprobar, preferir, publicar, gastar o borrar, decide el dueño aunque el
    # modelo diga otra cosa (medido: bonsai mandó «¿cuál prefiere el dueño?» a criterio). Preguntarle de más es
    # barato; que Claude decida por él, no.
    if respaldo["tipo"] == "decision" and tipo != "decision":
        resultado.update(tipo="decision", fuente="palabras", tipo_del_modelo=tipo)
    return resultado


def leer(carpeta) -> str:
    """La pregunta que dejó el ejecutor, o "" si no dejó ninguna. La archiva (en .neutron/preguntas/) para
    que el siguiente intento no la vuelva a encontrar."""
    ruta = Path(carpeta) / ARCHIVO
    if not ruta.is_file():
        return ""
    texto = ruta.read_text(encoding="utf-8", errors="replace").strip()
    destino = Path(carpeta) / ARCHIVADAS / f"{time.strftime('%Y%m%d-%H%M%S')}.md"
    destino.parent.mkdir(parents=True, exist_ok=True)
    ruta.replace(destino)
    return texto


def responder_ubicar(repo, pregunta: str, limite: int = 8) -> str:
    """La respuesta de la guía de teléfono, con archivo:línea; "" si la guía no tiene nada útil."""
    if not repo or not (Path(repo) / ".neutron" / "guia" / "GUIA.md").is_file():
        return ""
    from . import guia
    try:
        texto = guia.buscar(repo, pregunta, limite=limite)
    except Exception:
        return ""
    lineas = [linea for linea in texto.splitlines() if linea.startswith("- ")]
    return "\n".join(lineas)
