"""Quién usa Neutron por MCP (2026-12-03, tablero #161).

El dueño conectó la app de ChatGPT (Codex y su agente de trabajo) y delegó tareas: funcionó, pero todo quedaba como
pedido por Claude. Ahora cada llamado dice su cliente, sacado de dos fuentes:
- NEUTRON_CLIENTE, que instalar.py pone al registrar el MCP (claude, opencode, codex);
- el nombre que el propio cliente manda en el saludo del protocolo MCP (`clientInfo.name`): distingue la app de
  ChatGPT de Codex CLI aunque compartan ~/.codex/config.toml, y reconoce a quien se conecte sin que Neutron lo haya
  registrado (Gemini CLI, Cursor, otro harness).
Gana el nombre del saludo si se reconoce; si no, NEUTRON_CLIENTE; si no hay ninguno, claude (el MCP de siempre).
El nombre crudo se guarda igual (usos_mcp.cliente) para aprender los que todavía no se reconocen.
"""

import re

# slug → (cómo se dice en pantalla, emoji). El panel y la oficina usan esto.
CONOCIDOS = {
    "claude": ("Claude", "🟠"),
    "opencode": ("OpenCode", "🟢"),
    "codex": ("Codex", "⚫"),
    "chatgpt": ("ChatGPT", "🟩"),
    "gemini": ("Gemini", "🔷"),
    "deepseek": ("DeepSeek", "🐋"),
    "cursor": ("Cursor", "🔳"),
    "terminal": ("Terminal", "⌨️"),   # la CLI (puente/cli.py) sin --como
    "otro": ("Otra IA", "🔌"),
    "panel": ("Tú", "🙂"),
    "neutron": ("Neutron", "⚛️"),
}
# Pistas en el nombre del saludo, en orden: «chatgpt» antes que «codex» (la app de ChatGPT trae Codex adentro).
_PISTAS = (("chatgpt", "chatgpt"), ("openai", "chatgpt"), ("codex", "codex"), ("claude", "claude"),
           ("opencode", "opencode"), ("gemini", "gemini"), ("deepseek", "deepseek"), ("cursor", "cursor"))


def slug(texto: str) -> str:
    """Un nombre corto y seguro para guardar y mostrar ('' si no queda nada)."""
    return re.sub(r"[^a-z0-9-]+", "-", (texto or "").lower()).strip("-")[:24]


def reconocer(nombre_saludo: str = "", variable: str = "") -> str:
    """El cliente: por el nombre del saludo MCP, si no por NEUTRON_CLIENTE, si no «claude»."""
    bajo = (nombre_saludo or "").lower()
    for pista, cliente in _PISTAS:
        if pista in bajo:
            return cliente
    variable = slug(variable)
    if variable:
        return variable if variable in CONOCIDOS else "otro"
    return "otro" if bajo.strip() else "claude"


def etiqueta(cliente: str) -> str:
    """«🟩 ChatGPT» para un conocido; el propio nombre para otro."""
    nombre, emoji = CONOCIDOS.get(cliente, (cliente or "Neutron", "🔌"))
    return f"{emoji} {nombre}"
