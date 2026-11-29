"""Las llaves de las APIs: verlas (sin mostrarlas) y guardarlas en .env desde el panel.

Todas son opcionales: sin ninguna, Neutron trabaja con lo gratuito. Nunca se
devuelve una llave completa: solo si está y sus últimos 4 caracteres, para
reconocerla. El .env se reescribe entero por un temporal, conservando sus
comentarios y las demás líneas.
"""

import os
import re

from .config import CONFIG, RAIZ

ENV = RAIZ / ".env"
# (variable, proveedor, para qué, dónde conseguirla, url para probarla, ¿obligatoria?)
LLAVES = [
    ("DEEPSEEK_API_KEY", "DeepSeek", "respaldo de pago del código (si el gratis falla), barato",
     "https://platform.deepseek.com/api_keys", "https://api.deepseek.com/models", False),
    ("OPENAI_API_KEY", "OpenAI", "escalar el código a GPT Codex (de pago; fija un límite de gasto)",
     "https://platform.openai.com/api-keys", "https://api.openai.com/v1/models", False),
    ("NVIDIA_API_KEY", "NVIDIA", "resúmenes y consultas gratis",
     "https://build.nvidia.com", f"{CONFIG['nvidia']['url']}/models", False),
    ("GEMINI_API_KEY", "Gemini", "código y asesor gratis, de una cuenta SIN facturación (no puede cobrar) · ⚠ puede usar tus datos para mejorar sus productos",
     "https://aistudio.google.com/apikey",
     "https://generativelanguage.googleapis.com/v1beta/openai/models", False),
    ("MISTRAL_API_KEY", "Mistral", "asesor del Consejo, modo gratis · ⚠ puede usar tus datos si no lo desactivas en su panel",
     "https://console.mistral.ai/api-keys", "https://api.mistral.ai/v1/models", False),
    ("OPENCODE_GO_API_KEY", "OpenCode Go", "tu plan de OpenCode Go (10 USD al mes): DeepSeek V4 Pro, GLM, Kimi, Qwen… sin pagar por uso. Deja apagado «Extra Usage» en su consola",
     "https://opencode.ai/go", "https://opencode.ai/inference/go/v1/models", False),
    ("OPENCODE_SERVER_PASSWORD", "OpenCode", "proteger el servidor local de OpenCode (la crea Neutron)",
     "", None, True),
]
EDITABLES = {v for v, *_ in LLAVES if v != "OPENCODE_SERVER_PASSWORD"}  # esa la maneja Neutron


def _agregadas() -> list[tuple]:
    """Las llaves de las APIs que la persona agregó en el panel (puente/apis_extra.py), con la forma de LLAVES."""
    from . import apis_extra
    return [(a["variable"], a["nombre"], ("gratis" if a.get("gratis") else "de pago") + " · la agregaste tú"
             + (f" · límite: {a['limite']}" if a.get("limite") else ""), a.get("conseguir") or "",
             None, False) for a in apis_extra.listar()]


def editables() -> set[str]:
    return EDITABLES | {v for v, *_ in _agregadas()}


def estado() -> list[dict]:
    editables_ = editables()
    return [{"variable": v, "proveedor": p, "para": para, "conseguir": url, "obligatoria": oblig,
             "editable": v in editables_, "configurada": bool(os.environ.get(v, "").strip()),
             "final": os.environ.get(v, "").strip()[-4:] if len(os.environ.get(v, "").strip()) > 12 else ""}
            for v, p, para, url, _, oblig in LLAVES + _agregadas()]


def guardar(valores: dict[str, str], quitar: list[str] = ()) -> list[str]:
    """Pone o quita llaves en .env y en este proceso. Devuelve las variables que cambiaron."""
    cambios = {}
    editables_ = editables()
    for var, valor in valores.items():
        valor = (valor or "").strip()
        if not valor:
            continue
        if var not in editables_:
            raise ValueError(f"{var} no se puede editar desde el panel.")
        if not re.fullmatch(r"[\x21-\x7e]{8,300}", valor) or valor[0] in "\"'":
            raise ValueError(f"La llave de {var} no parece válida: sin espacios ni comillas, al menos 8 caracteres.")
        cambios[var] = valor
    for var in quitar:
        if var not in editables_:
            raise ValueError(f"{var} no se puede quitar desde el panel.")
        cambios[var] = ""
    if not cambios:
        return []
    lineas = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    puestas = set()
    for i, linea in enumerate(lineas):
        clave = linea.split("=", 1)[0].strip()
        if clave in cambios and not linea.lstrip().startswith("#"):
            lineas[i] = f"{clave}={cambios[clave]}"
            puestas.add(clave)
    lineas += [f"{v}={valor}" for v, valor in cambios.items() if v not in puestas]
    tmp = ENV.with_name(".env.tmp")
    tmp.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    os.replace(tmp, ENV)
    for var, valor in cambios.items():
        if valor:
            os.environ[var] = valor
        else:
            os.environ.pop(var, None)
    return sorted(cambios)
