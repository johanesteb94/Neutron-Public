"""El peldaño `agy/<modelo>`: Antigravity CLI de Google como ejecutor de código (2026-12-05).

Medido el 2026-12-05 (carpeta aislada, boceto animado de Neutron): `agy -p ... --output-format json` desde un proceso
sin terminal en Windows devolvió un JSON limpio (no la salida vacía que reportaba la comunidad), en 132 s, creó solo
el archivo pedido y gastó el 18 % del cupo SEMANAL de la cuenta del dueño. Por eso:
- Es un AGENTE (lee, edita), no un modelo suelto: trabaja en la copia de trabajo de la tarea y Neutron verifica
  después, como con OpenCode. Va en `--mode accept-edits`: edita archivos, NO corre comandos (las pruebas las corre
  Neutron en la jaula).
- Conserva la sesión de Google del dueño (vive en su perfil): no usa la casa falsa de la jaula, pero el entorno va
  sin llaves ni secretos.
- El encargo va en un archivo (`.neutron/encargo-agy.md`, que git ignora en cada copia): la línea de comandos de
  Windows se corta en ~32 mil caracteres.
- El cupo manda: `agy usage` dice cuánto queda de la semana; con menos de `agy.reserva_pct` (15 %) la escalera lo
  salta. Si la respuesta dice que se acabó, el error lleva «weekly»/«usage limit» y `cupos` lo pausa solo.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import time
from pathlib import Path

from . import opencode
from .config import CONFIG
from .jaula import SECRETOS

PREFIJO = "agy/"
ENCARGO = Path(".neutron") / "encargo-agy.md"
USO_CACHE_S = 600
_uso: dict = {"hora": 0.0, "restante": None}

INSTRUCCIONES = """Eres el programador de este encargo, dentro de una copia de trabajo aislada (git) de un proyecto.
- Trabaja solo dentro de esta carpeta. Escribe primero los archivos y luego ajusta: no explores de más.
- No corras comandos de terminal ni instales nada: Neutron corre las pruebas después, con tu resultado.
- Respeta los ARCHIVOS PERMITIDOS del encargo si los nombra; no toques nada más.
- Al terminar, responde en español, en 5 líneas o menos, qué hiciste y qué decidiste.

"""


def _conf() -> dict:
    return CONFIG.get("agy") or {}


def ruta() -> Path:
    """El agy.exe: el de la config o donde lo deja su instalador (%LOCALAPPDATA%\\agy\\bin)."""
    propia = _conf().get("ruta")
    if propia:
        return Path(os.path.expandvars(str(propia)))
    return Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe"


def modelo_de(modelo: str) -> str:
    """«gemini-4-hydrogen-high» de «agy/gemini-4-hydrogen-high»; «auto» o vacío: el que elija agy."""
    m = modelo[len(PREFIJO):] if modelo.startswith(PREFIJO) else modelo
    return "" if m in ("", "auto") else m


def _entorno() -> dict:
    """El de este proceso sin llaves ni secretos; la sesión de agy (perfil del dueño) se queda."""
    env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in SECRETOS)}
    env["PYTHONIOENCODING"] = "utf-8"
    env["NEUTRON_EJECUTOR"] = "1"
    return env


def leer_uso(texto: str) -> int | None:
    """El % que queda de la semana en la salida de `agy usage` («Gemini Models  Weekly Limit Remaining  82%  …»)."""
    m = re.search(r"Remaining\s+(\d{1,3})\s*%", texto or "", re.I)
    return int(m.group(1)) if m else None


def cupo_restante(forzar: bool = False) -> int | None:
    """Cuánto queda del cupo semanal (0-100), con caché de 10 min. None si no se pudo saber (sin sesión, sin agy)."""
    if not forzar and time.time() - _uso["hora"] < USO_CACHE_S:
        return _uso["restante"]
    restante = None
    exe = ruta()
    if exe.is_file():
        try:
            r = subprocess.run([str(exe), "usage"], capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=30, env=_entorno(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            restante = leer_uso(r.stdout + r.stderr)
        except (OSError, subprocess.SubprocessError):
            restante = None
    _uso.update(hora=time.time(), restante=restante)
    return restante


def disponible() -> bool:
    """¿Se puede usar ahora? Que esté instalado, que esté encendido y que quede cupo por encima de la reserva."""
    if _conf().get("activo") is False or not ruta().is_file():
        return False
    restante = cupo_restante()
    return restante is not None and restante > int(_conf().get("reserva_pct", 15))


def argv(modelo: str, tiempo_s: int) -> list[str]:
    """La línea de agy: argv fijo, sin shell; el encargo va en un archivo que se nombra en el prompt."""
    linea = [str(ruta()), "-p", f"Lee el archivo {ENCARGO.as_posix()} de esta carpeta y cumple ese encargo.",
             "--mode", "accept-edits", "--output-format", "json", "--print-timeout", f"{int(tiempo_s)}s"]
    m = modelo_de(modelo)
    return linea + (["--model", m] if m else [])


def leer_salida(stdout: str) -> dict:
    """El JSON de agy: {status, response, usage}. Lo que no es JSON se devuelve como respuesta cruda."""
    texto = (stdout or "").strip()
    if not texto:
        return {}
    inicio = texto.find("{")
    try:
        return json.loads(texto[inicio:]) if inicio >= 0 else {"status": "", "response": texto}
    except ValueError:
        return {"status": "", "response": texto}


def ejecutar(directorio: str, especificacion: str, modelo: str, tiempo_max_s: int = 900,
             al_evento=lambda texto: None, solo_responder: bool = False) -> dict:
    """Mismo resultado que opencode.ejecutar, para que el Laboratorio lo trate igual."""
    inicio = time.time()
    exe = ruta()
    if not exe.is_file():
        raise RuntimeError(f"Antigravity CLI no está instalado en este equipo ({exe})")
    archivo = Path(directorio) / ENCARGO
    archivo.parent.mkdir(parents=True, exist_ok=True)
    nota = ("Es un pedido de INFORMACIÓN: lee y responde; no cambies ningún archivo.\n\n" if solo_responder
            else INSTRUCCIONES)
    archivo.write_text(nota + especificacion, encoding="utf-8")
    al_evento(f"pedido a Antigravity ({modelo_de(modelo) or 'su modelo'}): {len(especificacion):,} caracteres"
              .replace(",", "."))
    error = None
    try:
        r = subprocess.run(argv(modelo, tiempo_max_s), cwd=directorio, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=tiempo_max_s + 60, env=_entorno(),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        salida, stderr = leer_salida(r.stdout), (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        salida, stderr = {}, ""
        error = f"Antigravity no terminó en {tiempo_max_s} s (tiempo máximo)"
    finally:
        _uso["hora"] = 0.0  # el cupo cambió: la próxima consulta lo vuelve a leer
    respuesta = str(salida.get("response") or "").strip()
    if not error:
        if not salida:
            error = "Antigravity no devolvió nada (salida vacía)" + (f": {stderr[:300]}" if stderr else "")
        elif str(salida.get("status") or "").upper() not in ("SUCCESS", ""):
            error = f"Antigravity terminó con estado {salida.get('status')}: {respuesta[:300] or stderr[:300]}"
    uso = salida.get("usage") or {}
    cambios = opencode.cambios(directorio) if not solo_responder else {"archivos": [], "stat": "", "diff": ""}
    segundos = round(time.time() - inicio)
    al_evento(f"terminó en {segundos} s · {len(cambios['archivos'])} archivo(s) cambiado(s)")
    if not error and not solo_responder and not cambios["archivos"]:
        error = "Antigravity no cambió ningún archivo"
    return {"sesion": salida.get("conversation_id"), "abortada": False, "motivo_aborto": "", "error": error,
            "presupuesto_agotado": False, "contadores": {}, "segundos": segundos,
            "resumen_ejecutor": respuesta[:1500] or (error or ""),
            "tokens_entrada": int(uso.get("input_tokens") or 0), "tokens_salida": int(uso.get("output_tokens") or 0),
            "costo_usd": 0.0, **cambios}
