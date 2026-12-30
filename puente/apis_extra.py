"""Otras APIs: cualquier proveedor compatible con OpenAI que la persona agregue desde el panel (2026-11-24, el dueño:
«un apartado para poder poner otras API como GLM Z code»).

Cada API agregada queda en datos/apis.json (no va a git) con su dirección, sus modelos y, si se sabe, su límite. Se
engancha en lo que ya existe, sin atajos:
- broker.py la atiende como a los proveedores de siempre (/<id>/v1/...), con la llave en .env (API_<ID>_KEY): OpenCode
  nunca ve la llave;
- llaves.py la muestra en «Tus llaves» para pegar la llave;
- opencode.py arranca OpenCode con una copia de opencode/opencode.json que además trae estos proveedores
  (datos/opencode.json);
- si es gratis y la persona lo pide, entra en la escalera justo después del primer escalón; su límite diario de tokens
  es una ración de cupos.py, y el 429 del proveedor la pausa como a las demás.
Los proveedores de siempre (deepseek, go, gemini…) no se pueden pisar.
"""

import json
import re
from pathlib import Path

from .config import DATOS, RAIZ
from . import escritura_segura

ARCHIVO = DATOS / "apis.json"
CONFIG_OPENCODE = DATOS / "opencode.json"
# Nombres que ya usa Neutron (broker, escalera, IAs web, locales): una API agregada no puede llamarse así.
RESERVADOS = {"deepseek", "openai", "nvidia", "gemini", "mistral", "go", "colibri", "ollama", "opencode", "web",
              "anthropic", "claude"}

# Las que se conocen, para agregarlas con un clic. Los límites salen de la página del proveedor (fecha al lado).
CONOCIDAS = {
    "aihubmix": {
        "nombre": "AIHubMix · modelos gratis",
        "base": "https://aihubmix.com/v1",
        # Medidos el 2026-11-24 (función con 5 casos, ejecutada): glm-5.4 5,9 s 5/5; kimi-k3 7,7 s 5/5; k2.6-code 6,7 s
        # 5/5; nemotron-ultra 29 s 5/5; mimo-v2.6-pro 81 s 5/5. glm-5.3 y minimax-m3 piensan de más (se cortaron a
        # 4000 tokens). El primero es el de la escalera.
        "modelos": ["coding-glm-5.4-free", "coding-kimi-k3-free", "k2.6-code-preview-free",
                    "nemotron-3-ultra-550b-a55b-free", "xiaomi-mimo-v2.6-pro-free", "coding-glm-5.3-free"],
        "gratis": True,
        "conseguir": "https://aihubmix.com/models",
        # 2026-12-29, aihubmix.com/models/free y su FAQ: sin recarga, 10 llamadas de prueba EN TOTAL; con una recarga
        # única desde 1 USD la cuenta pasa para siempre a cuota diaria: 100 peticiones, 10 por minuto y 1 M de tokens
        # al día COMPARTIDOS entre todos sus modelos gratis (los GLM: 50 al día y 5 por minuto).
        "limite": "100 peticiones al día compartidas entre sus modelos gratis (los GLM, 50) y 1 millón de tokens",
        "mejora": "Sin recarga solo da 10 llamadas de prueba en total. Una recarga única desde 1 USD la deja "
                  "para siempre en 100 peticiones al día. No es mensual.",
        "diario_tokens": 1_000_000,
        "rpm": 5,
        "escalera": True,
    },
    "openrouter": {
        "nombre": "OpenRouter · modelos gratis",
        "base": "https://openrouter.ai/api/v1",
        # 2026-12-29, /api/v1/models: 14 gratis («:free»), todos con herramientas. GLM 5.3 primero (la familia que
        # mejor acertó en AIHubMix); se cambia a mano. Los «~» son alias que mueven de modelo: fuera.
        "modelos": ["z-ai/glm-5.3:free", "nvidia/nemotron-3-ultra-550b-a55b:free", "google/gemma-4-31b-it:free",
                    "prime-intellect/intellect-4:free"],
        "gratis": True,
        "conseguir": "https://openrouter.ai/settings/keys",
        # 2026-12-29, openrouter.ai/docs/api-reference/limits: 20 por minuto; 50 al día con menos de 10 créditos
        # comprados EN TOTAL y 1000 al día desde 10. Saldo negativo: también bloquea los gratis (402).
        "limite": "20 peticiones por minuto y 50 al día (1000 al día si alguna vez compraste 10 USD de créditos)",
        "mejora": "Comprar 10 USD de créditos una sola vez (unos 10,80 con la comisión) sube los modelos gratis de "
                  "50 a 1000 peticiones al día para siempre. En tu cuenta, Privacidad: deja apagado el entrenamiento "
                  "con tus datos.",
        "diario_tokens": 0,
        "rpm": 20,
        "escalera": True,
    },
}

_ID = re.compile(r"[a-z][a-z0-9-]{1,29}")
_MODELO = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@-]{0,99}")


def _leer(archivo: Path | None = None) -> list[dict]:
    try:
        datos = json.loads((archivo or ARCHIVO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(datos, list):
        return []
    # Una conocida toma siempre sus datos al día del código (límites, ritmo, dirección): si el proveedor cambió sus
    # reglas, basta con actualizar Neutron. Los modelos y si va en la escalera siguen siendo los que eligió la persona.
    al_dia = ("base", "limite", "rpm", "diario_tokens", "conseguir", "nombre")
    return [a | {k: CONOCIDAS[a["id"]][k] for k in al_dia if k in CONOCIDAS[a["id"]]} if a["id"] in CONOCIDAS else a
            for a in datos if isinstance(a, dict) and _ID.fullmatch(str(a.get("id", "")))]


def _escribir(apis: list[dict], archivo: Path | None = None) -> None:
    archivo = archivo or ARCHIVO
    archivo.parent.mkdir(parents=True, exist_ok=True)
    escritura_segura.escribir(archivo, json.dumps(apis, ensure_ascii=False, indent=1), validar=json.loads)


def variable(id_: str) -> str:
    """La variable del .env con su llave. Lleva API_KEY: así OpenCode nunca la hereda (opencode._lanzar las quita)."""
    return f"API_{id_.upper().replace('-', '_')}_KEY"


def _base_y_quitar(base: str) -> tuple[str, str]:
    """OpenCode pide /<id>/v1/chat/completions. Si la dirección termina en /v1 se le quita (el v1 lo pone OpenCode);
    si no (p. ej. .../v1beta/openai), el broker quita el v1/ del camino, como con Gemini."""
    base = base.strip().rstrip("/")
    base = re.sub(r"/chat/completions$", "", base)
    if base.endswith("/v1"):
        return base[:-3], ""
    return base, "v1/"


def validar_base(base: str) -> str:
    base = (base or "").strip().rstrip("/")
    if re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?", base):
        return base
    if re.fullmatch(r"http://(127\.0\.0\.1|localhost)(:\d+)?(/[A-Za-z0-9._~/-]*)?", base):
        return base  # un servidor de esta máquina (LM Studio, vLLM…)
    raise ValueError("La dirección tiene que empezar por https:// (o ser de esta máquina: http://127.0.0.1:...), "
                     "por ejemplo https://aihubmix.com/v1")


def listar(archivo: Path | None = None) -> list[dict]:
    """Las agregadas, con su variable, si ya tiene llave (nunca la llave) y la mejora opcional de las conocidas."""
    import os
    return [a | {"variable": variable(a["id"]), "configurada": bool(os.environ.get(variable(a["id"]), "").strip()),
                 "mejora": CONOCIDAS.get(a["id"], {}).get("mejora", "")} for a in _leer(archivo)]


def agregar(id_: str, nombre: str, base: str, modelos, gratis: bool = False, conseguir: str = "",
            limite: str = "", diario_tokens: int = 0, escalera: bool = False, rpm: int = 0,
            archivo: Path | None = None) -> dict:
    """Agrega o reemplaza una API. Lanza ValueError con un mensaje para la persona si algo no sirve."""
    id_ = (id_ or "").strip().lower()
    if not _ID.fullmatch(id_):
        raise ValueError("El nombre corto va en minúsculas, sin espacios (letras, números y guiones), p. ej. «aihubmix».")
    if id_ in RESERVADOS:
        raise ValueError(f"«{id_}» ya lo usa Neutron: elige otro nombre corto.")
    if isinstance(modelos, str):
        modelos = re.split(r"[,\s]+", modelos)
    modelos = [m.strip() for m in modelos if m and m.strip()]
    if not modelos or not all(_MODELO.fullmatch(m) for m in modelos):
        raise ValueError("Escribe al menos un modelo, tal como lo nombra el proveedor (p. ej. coding-glm-5.3-free).")
    conseguir = (conseguir or "").strip()
    if conseguir and not conseguir.startswith("https://"):
        raise ValueError("El enlace para conseguir la llave tiene que empezar por https://")
    api = {"id": id_, "nombre": (nombre or id_).strip()[:60], "base": validar_base(base), "modelos": modelos[:20],
           "gratis": bool(gratis), "conseguir": conseguir, "limite": (limite or "").strip()[:200],
           "diario_tokens": max(0, int(diario_tokens or 0)), "rpm": max(0, min(600, int(rpm or 0))),
           "escalera": bool(escalera) and bool(gratis)}
    apis = [a for a in _leer(archivo) if a["id"] != id_] + [api]
    _escribir(apis, archivo)
    return api | {"variable": variable(id_)}


def agregar_conocida(clave: str, archivo: Path | None = None) -> dict:
    if clave not in CONOCIDAS:
        raise ValueError(f"No conozco «{clave}».")
    datos = {k: v for k, v in CONOCIDAS[clave].items() if k != "mejora"}  # la mejora es solo para mostrar
    return agregar(clave, archivo=archivo, **datos)


def id_desde_nombre(nombre: str) -> str:
    """El nombre corto a partir del que escribió la persona («Mi IA Gratis» → «mi-ia-gratis»), para que el formulario
    no lo pida aparte."""
    import unicodedata
    base = unicodedata.normalize("NFKD", nombre or "").encode("ascii", "ignore").decode().lower()
    base = re.sub(r"[^a-z0-9]+", "-", base).strip("-")[:30].strip("-")
    if base and not base[0].isalpha():
        base = "api-" + base
    return base[:30].strip("-")


def quitar(id_: str, archivo: Path | None = None) -> bool:
    apis = _leer(archivo)
    quedan = [a for a in apis if a["id"] != id_]
    if len(quedan) == len(apis):
        return False
    _escribir(quedan, archivo)
    return True


def proveedores(archivo: Path | None = None) -> dict:
    """Para el broker: {id: (dirección real, variable del .env, prefijo del camino que se quita)}."""
    salida = {}
    for a in _leer(archivo):
        real, quitar_ = _base_y_quitar(a["base"])
        salida[a["id"]] = (real, variable(a["id"]), quitar_)
    return salida


def gratis(archivo: Path | None = None) -> set[str]:
    return {a["id"] for a in _leer(archivo) if a.get("gratis")}


def raciones(archivo: Path | None = None) -> dict:
    """Para cupos.py: el límite diario de tokens de cada API que lo tenga."""
    return {a["id"]: {"diario_tokens": int(a["diario_tokens"])} for a in _leer(archivo) if a.get("diario_tokens")}


def ritmos(archivo: Path | None = None) -> dict:
    """Para el broker: {id: peticiones por minuto} de las que tienen ese límite. El broker espacia las peticiones a
    cada modelo para no recibir el 429 (una tarea de OpenCode hace una petición por turno)."""
    return {a["id"]: int(a["rpm"]) for a in _leer(archivo) if int(a.get("rpm") or 0) > 0}


def escalones(archivo: Path | None = None) -> list[str]:
    """Las gratis que la persona quiso en la escalera: «id/modelo» (el primer modelo de cada una)."""
    return [f"{a['id']}/{a['modelos'][0]}" for a in _leer(archivo) if a.get("escalera") and a.get("gratis")]


def config_opencode(puerto: int, base: Path | None = None, destino: Path | None = None,
                    archivo: Path | None = None) -> Path:
    """La config con la que arranca OpenCode: opencode/opencode.json más un proveedor por API agregada, todos por el
    broker (sin llaves). Sin APIs agregadas, la de siempre."""
    base = base or RAIZ / "opencode" / "opencode.json"
    apis = _leer(archivo)
    if not apis:
        return base
    datos = json.loads(base.read_text(encoding="utf-8"))
    provs = datos.setdefault("provider", {})
    for a in apis:
        provs[a["id"]] = {"npm": "@ai-sdk/openai-compatible", "name": a["nombre"],
                          "options": {"baseURL": f"http://127.0.0.1:{puerto}/{a['id']}/v1", "apiKey": "neutron-broker"},
                          "models": {m: {"name": m} for m in a["modelos"]}}
    destino = destino or CONFIG_OPENCODE
    destino.parent.mkdir(parents=True, exist_ok=True)
    texto = json.dumps(datos, ensure_ascii=False, indent=2)
    if not destino.exists() or destino.read_text(encoding="utf-8") != texto:
        destino.write_text(texto, encoding="utf-8")
    return destino
