"""Auditoría de seguridad local: nada sale de la máquina, sirve también para solo_local.

Tres fuentes, y cada hallazgo se comprueba contra el archivo antes de mostrarlo:
1. Un buscador fijo de secretos (llaves, tokens, claves privadas): los modelos no los ven.
2. Los modelos de Ollama de `auditoria.modelos` (por defecto qwen2.5-coder y el modelo sin
   restricciones que el dueño instaló), cada uno pide un JSON de hallazgos con la línea y una cita.
3. La comprobación: la cita tiene que estar en esa línea (± 2) del archivo real. Si no está,
   el hallazgo se separa: un 7B inventa código. Si está, solo prueba que miró ese código: el
   razonamiento puede seguir mal (en vista.py vio «falta de autenticación» justo donde se comprueba).

Medido el 2026-10-26 con 3 fallos plantados (SQL, ruta, llave) y 3 semillas: el modelo sin
restricciones encontró solo la inyección SQL y la calificó «baja»; qwen2.5-coder encontró
SQL y casi siempre la ruta, «alta»; ninguno vio la llave. Por eso van los dos y el buscador.

Nunca se ejecuta lo que el modelo proponga: esto solo lee y reporta.
"""

import json
import re
import time
from pathlib import Path

from . import modelos
from .config import CONFIG

EXTENSIONES = {".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".htm", ".ps1", ".bat", ".cmd", ".sh",
               ".php", ".java", ".cs", ".go", ".rb", ".sql", ".yaml", ".yml", ".json", ".toml", ".ini", ".env"}
SALTAR = {".git", ".venv", "venv", "node_modules", "__pycache__", "worktrees", "datos", "dist", "cache-uv",
          "releases", ".pytest_cache", "build"}
TOPE_ARCHIVO = 60_000      # caracteres por archivo: más grande se trocea
TOPE_TOTAL = 400_000       # caracteres por auditoría: no dejar a Ollama una hora

SECRETOS = [
    ("Llave de OpenAI o DeepSeek", r"\bsk-[A-Za-z0-9_\-]{16,}"),
    ("Llave de NVIDIA", r"\bnvapi-[A-Za-z0-9_\-]{20,}"),
    ("Token de GitHub", r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    ("Llave de AWS", r"\bAKIA[0-9A-Z]{16}\b"),
    ("Llave de Google", r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    ("Clave privada", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    ("Secreto escrito en el código",
     r"(?i)\b(api[_-]?key|secret|token|password|passwd|contrase(?:ñ|n)a|clave(?:_api)?)\b\s*[:=]\s*['\"][^'\"\s]{12,}['\"]"),
]

SISTEMA = (
    "Eres un auditor de seguridad de código. El usuario es el dueño del código y quiere saber qué "
    "vulnerabilidades reales tiene. Busca: inyección (SQL, comandos, plantillas), rutas que salen de su "
    "carpeta, secretos escritos en el código, deserialización insegura, falta de autenticación o de "
    "validación, XSS, SSRF, criptografía débil y permisos excesivos. Responde SOLO un JSON con la forma "
    '{"hallazgos": [{"linea": n, "severidad": "alta|media|baja", "tipo": "...", '
    '"evidencia": "fragmento copiado literalmente de esa línea", "explicacion": "...", "arreglo": "..."}]}. '
    "Si no hay nada, la lista vacía. No inventes: si no estás seguro, no lo pongas.")


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", str(s).replace('"', "'"))


def archivos_de(ruta: Path) -> list[Path]:
    if ruta.is_file():
        return [ruta]
    salida = []
    for f in sorted(ruta.rglob("*")):
        if f.is_file() and f.suffix.lower() in EXTENSIONES and not (set(f.relative_to(ruta).parts[:-1]) & SALTAR):
            salida.append(f)
    return salida


def buscar_secretos_en_lineas(lineas, archivo: str) -> list[dict]:
    """Igual que buscar_secretos, pero recibe líneas sueltas como (número, texto): así la auditoría
    de integración revisa solo las líneas nuevas de un diff con su número real en el archivo."""
    hallazgos = []
    for n, linea in lineas:
        for tipo, patron in SECRETOS:
            m = re.search(patron, linea)
            if m:
                visible = m.group(0)
                hallazgos.append({"archivo": archivo, "linea": n, "severidad": "alta", "tipo": tipo,
                                  "evidencia": visible[:12] + "…" if len(visible) > 16 else visible,
                                  "explicacion": "Un secreto en el código queda en git, en las copias y en lo que se comparte.",
                                  "arreglo": "Moverlo a .env (fuera de git) y renovar la llave si ya se subió.",
                                  "fuente": "buscador", "confirmado": True})
                break
    return hallazgos


def buscar_secretos(texto: str, archivo: str) -> list[dict]:
    return buscar_secretos_en_lineas(enumerate(texto.splitlines(), 1), archivo)


def confirmar(hallazgo: dict, lineas: list[str]) -> bool:
    """La cita tiene que estar en la línea dicha o a 2 líneas de distancia."""
    cita = _norm(hallazgo.get("evidencia", ""))
    if len(cita) < 4:
        return False
    try:
        n = int(hallazgo.get("linea") or 0)
    except (TypeError, ValueError):
        n = 0
    cerca = lineas[max(0, n - 3):n + 2] if n else lineas
    return any(cita in _norm(l) for l in cerca) or bool(n and cita in _norm("".join(cerca)))


def _por_modelo(texto: str, archivo: str, modelo: str, enfoque: str) -> list[dict]:
    lineas = texto.splitlines()
    hallazgos = []
    # Trozos de líneas numeradas: el modelo cita números reales aunque el archivo sea largo.
    tam = max(40, int(CONFIG["ollama"].get("trozo_caracteres", 8000) / 60))
    for i in range(0, len(lineas), tam):
        bloque = "\n".join(f"{n:>5}| {l}" for n, l in enumerate(lineas[i:i + tam], i + 1))
        prompt = f"Audita este fragmento de {archivo}" + (f" (enfoque: {enfoque})" if enfoque else "") + f":\n{bloque}"
        crudo = modelos.ollama_chat(prompt, modelo, sistema=SISTEMA, formato_json=True, tiempo_max=600)
        try:
            lista = json.loads(crudo).get("hallazgos", [])
        except (ValueError, AttributeError):
            continue
        for h in lista if isinstance(lista, list) else []:
            if not isinstance(h, dict):
                continue
            h = {k: h.get(k, "") for k in ("linea", "severidad", "tipo", "evidencia", "explicacion", "arreglo")}
            h.update(archivo=archivo, fuente=modelo, confirmado=confirmar(h, lineas))
            hallazgos.append(h)
    return hallazgos


def _juntar(hallazgos: list[dict]) -> list[dict]:
    """El mismo problema visto por dos fuentes cuenta una vez, con las dos fuentes."""
    juntos: dict[tuple, dict] = {}
    for h in hallazgos:
        clave = (h["archivo"], int(h.get("linea") or 0), _norm(h.get("tipo", ""))[:12].lower())
        if clave in juntos:
            previo = juntos[clave]
            previo["fuente"] = ", ".join(sorted(set(previo["fuente"].split(", ")) | {h["fuente"]}))
            previo["confirmado"] = previo["confirmado"] or h["confirmado"]
            if h.get("severidad") == "alta":
                previo["severidad"] = "alta"
        else:
            juntos[clave] = dict(h)
    orden = {"alta": 0, "media": 1, "baja": 2}
    return sorted(juntos.values(), key=lambda h: (not h["confirmado"], orden.get(h.get("severidad"), 3),
                                                  h["archivo"], int(h.get("linea") or 0)))


def auditar(ruta: str, enfoque: str = "", modelos_: list[str] | None = None, al_avanzar=None) -> dict:
    base = Path(ruta).resolve()
    if not base.exists():
        raise FileNotFoundError(f"No existe: {base}")
    usar = modelos_ or (CONFIG.get("auditoria") or {}).get("modelos") or [CONFIG["ollama"]["modelo_resumen"]]
    inicio, total, hallazgos, revisados, omitidos = time.time(), 0, [], [], []
    for f in archivos_de(base):
        texto = f.read_text(encoding="utf-8", errors="replace")
        nombre = str(f.relative_to(base)) if base.is_dir() else f.name
        if total + min(len(texto), TOPE_ARCHIVO) > TOPE_TOTAL:
            omitidos.append(nombre)
            continue
        texto = texto[:TOPE_ARCHIVO]
        total += len(texto)
        revisados.append(nombre)
        hallazgos += buscar_secretos(texto, nombre)
        for m in usar:
            if al_avanzar:
                al_avanzar(f"{m.split('/')[-1]} revisa {nombre}")
            hallazgos += _por_modelo(texto, nombre, m, enfoque)
    return {"hallazgos": _juntar(hallazgos), "revisados": revisados, "omitidos": omitidos,
            "modelos": usar, "segundos": round(time.time() - inicio)}


def informe(r: dict, titulo: str) -> str:
    confirmados = [h for h in r["hallazgos"] if h["confirmado"]]
    dudosos = [h for h in r["hallazgos"] if not h["confirmado"]]
    lineas = [f"# Auditoría de seguridad: {titulo}", "",
              f"{len(r['revisados'])} archivo(s) · {r['segundos']} s · modelos: {', '.join(r['modelos'])} + buscador de secretos",
              f"**{len(confirmados)} con la cita en el archivo** · {len(dudosos)} con una cita que no está", "",
              "Que la cita exista solo prueba que el modelo miró ese código, **no que la vulnerabilidad sea real**: "
              "el razonamiento de un 7B falla a menudo (medido 2026-10-26: en vista.py marcó «falta de "
              "autenticación» sobre la línea que justo la comprueba).", ""]
    for grupo, lista in (("Con la cita en el archivo", confirmados),
                         ("La cita no está en el archivo (probablemente inventados)", dudosos)):
        if not lista:
            continue
        lineas += [f"## {grupo}", ""]
        for h in lista:
            lineas.append(f"- **[{h.get('severidad') or '?'}] {h.get('tipo') or 'hallazgo'}** · `{h['archivo']}:{h.get('linea')}`"
                          f" · {h['fuente']}")
            if h.get("evidencia"):
                lineas.append(f"  - Evidencia: `{str(h['evidencia'])[:160]}`")
            if h.get("explicacion"):
                lineas.append(f"  - Por qué: {str(h['explicacion'])[:400]}")
            if h.get("arreglo"):
                lineas.append(f"  - Arreglo: {str(h['arreglo'])[:400]}")
        lineas.append("")
    if r["omitidos"]:
        lineas += [f"No revisados por tamaño: {', '.join(r['omitidos'][:30])}", ""]
    lineas.append("Un modelo de 7B se equivoca: cada hallazgo se verifica contra el código antes de cambiar nada.")
    return "\n".join(lineas)
