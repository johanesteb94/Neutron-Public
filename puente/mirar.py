"""Mirar cómo investiga la IA local (tablero #148, 2026-11-26).

investigar.py deja aquí cada paso mientras ocurre: qué buscó, qué páginas encontró, cuál abrió (con una captura de
cómo se veía), el texto EXACTO que le pasó al modelo local, cada cita que el modelo dio y si el código la encontró en
la página (comprobada) o no (inventada: se descarta). La página /mirar del panel lo va mostrando en vivo.

Es la verdad de lo que hace la IA local: el modelo no navega ni ve la página; ve el texto que el código le pasa y
contesta con citas. Lo que se muestra es eso, no una animación.

Cada sesión es un archivo `datos/mirar/<id>.jsonl` (un evento por línea): lo escribe el proceso que investiga (el MCP
o el panel) y lo lee el panel, que puede ser otro proceso. Se guardan las últimas 30 sesiones.
"""

import json
import re
import threading
import time
from datetime import datetime
from pathlib import Path

from .config import DATOS

CARPETA = DATOS / "mirar"
GUARDAR = 30
_ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[a-z0-9-]{1,40}$")
TEXTO_MAX = 12000


class Sesion:
    """El observador que investigar.py llama con cada evento (un dict con "tipo")."""

    def __init__(self, pregunta: str, carpeta: Path | None = None):
        self.carpeta = Path(carpeta or CARPETA)
        self.carpeta.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", (pregunta or "").lower())[:40].strip("-") or "investigacion"
        self.id = f"{datetime.now():%Y%m%d-%H%M%S}-{slug}"
        self.archivo = self.carpeta / f"{self.id}.jsonl"
        self._inicio = time.monotonic()
        self._candado = threading.Lock()
        self._capturas = 0
        self({"tipo": "inicio", "pregunta": pregunta})
        _podar(self.carpeta)

    def __call__(self, evento: dict) -> None:
        evento = dict(evento)
        if isinstance(evento.get("texto"), str):
            evento["texto"] = evento["texto"][:TEXTO_MAX]
        evento["t"] = round(time.monotonic() - self._inicio, 1)
        with self._candado, open(self.archivo, "a", encoding="utf-8") as f:
            f.write(json.dumps(evento, ensure_ascii=False) + "\n")

    def ruta_captura(self) -> Path:
        """Dónde guardar la captura de la próxima página abierta."""
        self._capturas += 1
        return self.carpeta / f"{self.id}-{self._capturas}.jpg"


def _podar(carpeta: Path) -> None:
    sesiones = sorted(carpeta.glob("*.jsonl"))
    for viejo in sesiones[:-GUARDAR]:
        for archivo in carpeta.glob(viejo.stem + "*"):
            archivo.unlink(missing_ok=True)


def valido(ident: str) -> bool:
    return bool(_ID.match(str(ident or "")))


def leer(ident: str, desde: int = 0, carpeta: Path | None = None) -> dict:
    """Los eventos de una sesión desde el número `desde`. {"eventos", "siguiente", "terminado"}."""
    if not valido(ident):
        raise ValueError("sesión inválida")
    archivo = Path(carpeta or CARPETA) / f"{ident}.jsonl"
    if not archivo.is_file():
        raise FileNotFoundError("no encuentro esa sesión")
    lineas = archivo.read_text(encoding="utf-8").splitlines()
    eventos = []
    for linea in lineas[max(0, int(desde)):]:
        try:
            eventos.append(json.loads(linea))
        except ValueError:  # una línea a medio escribir: llega en la próxima consulta
            break
    siguiente = max(0, int(desde)) + len(eventos)
    terminado = any(e.get("tipo") == "fin" for e in eventos) or (
        siguiente > 0 and lineas and '"tipo": "fin"' in lineas[-1])
    return {"eventos": eventos, "siguiente": siguiente, "terminado": terminado}


def captura(ident: str, n: int, carpeta: Path | None = None) -> Path:
    if not valido(ident) or not isinstance(n, int) or not 1 <= n <= 50:
        raise ValueError("captura inválida")
    ruta = Path(carpeta or CARPETA) / f"{ident}-{n}.jpg"
    if not ruta.is_file():
        raise FileNotFoundError("no hay esa captura")
    return ruta


def recientes(n: int = 10, carpeta: Path | None = None) -> list[dict]:
    """Las últimas sesiones: id, pregunta y si terminó."""
    salida = []
    for archivo in sorted(Path(carpeta or CARPETA).glob("*.jsonl"), reverse=True)[:n]:
        try:
            primera = json.loads(archivo.read_text(encoding="utf-8").splitlines()[0])
        except (OSError, ValueError, IndexError):
            continue
        salida.append({"id": archivo.stem, "pregunta": primera.get("pregunta", ""),
                       "terminado": '"tipo": "fin"' in archivo.read_text(encoding="utf-8")})
    return salida
