"""Contador por sesión del rumbo de una IA conectada a Neutron.

Detecta cuando una IA conectada (Codex, ChatGPT, OpenCode…) llama herramientas
de búsqueda muchas veces seguidas sin pasar a una acción (armar o lanzar un
encargo) y devuelve un aviso corto para agregar a la respuesta de la
herramienta. Es un empujón, nunca un bloqueo.
"""

import threading

# Herramientas que cuentan como búsqueda.
BUSQUEDAS = frozenset({
    "directorio_buscar",
    "guia_buscar",
    "buscar_codigo",
    "repo_buscar",
    "repo_leer",
    "repo_estructura",
    "skill_leer",
    "proyecto_mapa",
    "impacto",
    "decisiones_buscar",
    "tablero_buscar",
    "leer_web",
    "investigar_web",
})

# Herramientas que reinician la cuenta a cero.
ACCIONES = frozenset({
    "armar_encargos",
    "lanzar_encargos",
    "encolar_tarea",
    "opencode_ejecutar",
    "proponer_varias",
    "entregar_a_claude",
    "registrar_tarea",
    "obra",
})

UMBRAL = 4
REPETIR_CADA = 3
MAX_SESIONES = 200


class Rumbo:
    """Cuenta las búsquedas seguidas de una sesión y avisa cuando toca."""

    def __init__(self) -> None:
        self.seguidas = 0

    def anotar(self, herramienta: str) -> str | None:
        """Registra una herramienta y devuelve el aviso si corresponde."""
        if herramienta in ACCIONES:
            self.seguidas = 0
            return None
        if herramienta not in BUSQUEDAS:
            # Neutra: ni suma ni reinicia.
            return None
        self.seguidas += 1
        if self.seguidas == UMBRAL:
            return self._aviso(self.seguidas)
        if self.seguidas > UMBRAL and (self.seguidas - UMBRAL) % REPETIR_CADA == 0:
            return self._aviso(self.seguidas)
        return None

    @staticmethod
    def _aviso(n: int) -> str:
        return (
            f"⚠ Rumbo: llevas {n} búsquedas seguidas sin encargo. Con lo que ya "
            "tienes, arma el encargo (armar_encargos) o encólalo (encolar_tarea); "
            "si te falta un dato concreto, dilo en vez de seguir buscando."
        )


_sesiones: dict[str, Rumbo] = {}
_candado = threading.Lock()


def aviso(sesion: str, herramienta: str) -> str | None:
    """Devuelve el aviso de rumbo para una sesión, si corresponde.

    Sesión vacía o ``None`` → usa la clave ``"?"``.
    """
    clave = sesion or "?"
    with _candado:
        rumbo = _sesiones.get(clave)
        if rumbo is None:
            if len(_sesiones) >= MAX_SESIONES:
                # Dict mantiene orden de inserción: la más vieja va primero.
                _sesiones.pop(next(iter(_sesiones)))
            rumbo = Rumbo()
            _sesiones[clave] = rumbo
        return rumbo.anotar(herramienta)


def reiniciar() -> None:
    """Vacía las sesiones guardadas (para las pruebas)."""
    with _candado:
        _sesiones.clear()


def de_secuencia(herramientas: list[str]) -> str | None:
    """El aviso que tocaría tras esta secuencia (de la más vieja a la más nueva). Para la CLI (2026-12-04): Codex
    usa Neutron por `neutron-mcp.exe <herramienta>` y cada llamada es un proceso nuevo, así que la cuenta en memoria
    nunca pasaría de 1; la secuencia sale de usos_mcp, que sí queda en disco."""
    r, salida = Rumbo(), None
    for h in herramientas:
        salida = r.anotar(h)
    return salida
