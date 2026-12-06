"""Tope de gasto de las APIs de pago (DeepSeek, OpenAI…).

Antes de lanzar un modelo de pago se suma lo que costaron las tareas de hoy y del
mes (costo_usd, que OpenCode informa por tarea) y, si se llegó al tope, no se
lanza. Lo gratis (modelos «-free» de OpenCode, NVIDIA, Gemini, Mistral, Ollama) nunca se frena.
Un tope en 0 significa «nada de pago». Los topes por defecto vienen de
config\\orquestador.yaml (gasto:) y se cambian desde el panel (datos\\topes.json,
de cada equipo).
"""

import json
from datetime import date

from . import registro
from .config import CONFIG, DATOS

TOPES = DATOS / "topes.json"
# gemini: con una llave de una cuenta SIN facturación (no puede cobrar). colibri: local.
GRATIS = ("ollama", "nvidia", "gemini", "mistral", "go", "colibri", "web", "agy")  # web: la IA web con la sesión del dueño; agy: Antigravity con su cuenta (cupo semanal, sin cobro por uso)


class TopeDeGasto(RuntimeError):
    pass


def es_pago(modelo: str) -> bool:
    from . import apis_extra
    return not (modelo.endswith("-free") or modelo.split("/")[0] in GRATIS
                or modelo.split("/")[0] in apis_extra.gratis()
                or modelo in (CONFIG["opencode"].get("gratis") or []))


def topes() -> dict:
    base = {"diario_usd": 1.0, "mensual_usd": 10.0} | (CONFIG.get("gasto") or {})
    try:
        base |= json.loads(TOPES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    return {k: float(base[k]) for k in ("diario_usd", "mensual_usd")}


def guardar_topes(diario_usd: float, mensual_usd: float) -> dict:
    valores = {"diario_usd": float(diario_usd), "mensual_usd": float(mensual_usd)}
    if any(not 0 <= v <= 1000 for v in valores.values()):
        raise ValueError("Los topes van de 0 (nada de pago) a 1000 USD.")
    TOPES.write_text(json.dumps(valores), encoding="utf-8")
    return valores


def gastado(con=None) -> dict:
    con = con or registro.conectar()
    hoy = date.today().isoformat()
    suma = lambda desde: round(con.execute("SELECT COALESCE(SUM(costo_usd), 0) FROM tareas WHERE creada >= ?",
                                           (desde,)).fetchone()[0], 4)
    return {"hoy": suma(hoy), "mes": suma(hoy[:7] + "-01")}


def resumen() -> dict:
    return {"gastado": gastado(), "topes": topes()}


def exigir(modelo: str) -> None:
    """Lanza TopeDeGasto si el modelo es de pago y ya se llegó al tope del día o del mes."""
    if not es_pago(modelo):
        return
    g, t = gastado(), topes()
    for periodo, clave, nombre in (("hoy", "diario_usd", "de hoy"), ("mes", "mensual_usd", "del mes")):
        if g[periodo] >= t[clave]:
            raise TopeDeGasto(
                f"Tope de gasto {nombre} alcanzado: llevas {g[periodo]:.2f} USD de {t[clave]:.2f}. "
                f"{modelo} es de pago y no se lanzó. Sube el tope en el panel (Agentes → Tope de gasto) "
                "o usa el modelo gratis.")
