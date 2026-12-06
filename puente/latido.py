"""Control de tiempo límite, silencio y señales de vida durante esperas a una IA.

Provee la clase ``Latido`` y el gestor de contexto ``vigilar`` para monitorear
llamados prolongados (web, Ollama, NVIDIA, OpenCode), distinguir entre exceso de
duración total y falta de actividad reciente, y exponer el estado en curso al
panel sin bloquear ni acoplar la lógica de transporte.
"""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

_log = logging.getLogger(__name__)

MOTIVO_TIEMPO = "se pasó del tiempo"
MOTIVO_SILENCIO = "la IA no respondió"


@dataclass
class Latido:
    """Representa el seguimiento vivo de una espera a una IA."""

    para: str
    limite_s: float
    silencio_s: float
    inicio: float = field(default_factory=time.monotonic)
    ultimo: float = field(default=0.0)
    ultimo_texto: str = ""
    motivo: str = ""
    cortado: threading.Event = field(default_factory=threading.Event)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        if self.limite_s <= 0:
            raise ValueError("limite_s debe ser mayor que 0")
        if self.silencio_s <= 0:
            raise ValueError("silencio_s debe ser mayor que 0")
        if self.ultimo == 0.0:
            self.ultimo = self.inicio

    def pulso(self, texto: str = "") -> None:
        """Registra actividad reciente para reiniciar el contador de silencio."""
        ahora = time.monotonic()
        with self._lock:
            self.ultimo = ahora
            if texto:
                self.ultimo_texto = texto[:120]

    def revisar(self, ahora: float | None = None) -> str:
        """Evalúa si la espera sigue viva o debe cortarse por tiempo o silencio."""
        instante = time.monotonic() if ahora is None else ahora
        with self._lock:
            if self.motivo:
                return self.motivo
            if (instante - self.inicio) >= self.limite_s:
                self.motivo = MOTIVO_TIEMPO
                self.cortado.set()
            elif (instante - self.ultimo) >= self.silencio_s:
                self.motivo = MOTIVO_SILENCIO
                self.cortado.set()
            return self.motivo

    def estado(self, ahora: float | None = None) -> dict[str, object]:
        """Devuelve un diccionario serializable con las métricas actuales."""
        instante = time.monotonic() if ahora is None else ahora
        with self._lock:
            segundos = round(max(0.0, instante - self.inicio), 1)
            desde_ultimo = round(max(0.0, instante - self.ultimo), 1)
            motivo = self.motivo
            ultimo_texto = self.ultimo_texto
        return {
            "para": self.para,
            "segundos": segundos,
            "desde_ultimo": desde_ultimo,
            "ultimo_texto": ultimo_texto,
            "motivo": motivo,
            "vivo": motivo == "",
        }

    def texto(self, ahora: float | None = None) -> str:
        """Formatea el estado en una línea legible para mostrar en el panel."""
        info = self.estado(ahora=ahora)
        segundos = float(info["segundos"])
        desde_ultimo = float(info["desde_ultimo"])
        motivo = str(info["motivo"])
        if motivo:
            return f"{self.para}: {motivo} ({segundos:.0f} s)"
        return (
            f"esperando a {self.para} · {segundos:.0f} s · "
            f"último cambio hace {desde_ultimo:.0f} s"
        )


_activos: dict[int, Latido] = {}
_activos_lock = threading.Lock()


def activos() -> list[dict[str, object]]:
    """Devuelve el estado actual de todos los latidos vigilados en este momento."""
    with _activos_lock:
        copia = list(_activos.values())
    ahora = time.monotonic()
    return [latido.estado(ahora=ahora) for latido in copia]


@contextlib.contextmanager
def vigilar(
    para: str,
    limite_s: float,
    silencio_s: float,
    al_cortar: Callable[[Latido], None] | None = None,
    cada_s: float = 1.0,
) -> Iterator[Latido]:
    """Vigila un ``Latido`` en segundo plano mientras dura el bloque ``with``."""
    latido = Latido(para=para, limite_s=limite_s, silencio_s=silencio_s)
    clave = id(latido)
    detener = threading.Event()
    notificado = False

    with _activos_lock:
        _activos[clave] = latido

    def _bucle_vigilancia() -> None:
        nonlocal notificado
        intervalo = max(0.005, cada_s)
        while not detener.wait(intervalo):
            motivo = latido.revisar()
            if motivo and not notificado:
                notificado = True
                if al_cortar is not None:
                    try:
                        al_cortar(latido)
                    except Exception:
                        _log.exception(
                            "Error en callback al_cortar para %s", latido.para
                        )

    hilo = threading.Thread(
        target=_bucle_vigilancia,
        name=f"latido-{para}",
        daemon=True,
    )
    hilo.start()
    try:
        yield latido
    finally:
        detener.set()
        hilo.join(timeout=1.0)
        with _activos_lock:
            _activos.pop(clave, None)


def texto_activos(lista: list[dict] | None = None) -> str:
    """Formatea en una línea por IA el estado de los latidos activos o dados."""
    datos = activos() if lista is None else lista
    if not datos:
        return "Nadie esperando a una IA ahora."
    lineas: list[str] = []
    for item in datos:
        para = item["para"]
        segundos = float(item["segundos"])
        if item.get("vivo"):
            desde_ultimo = float(item["desde_ultimo"])
            linea = (
                f"⏳ {para} · {segundos:.0f} s · "
                f"último cambio hace {desde_ultimo:.0f} s"
            )
            ultimo_texto = item.get("ultimo_texto") or ""
            if ultimo_texto:
                linea += f" ({ultimo_texto})"
        else:
            motivo = item.get("motivo") or ""
            linea = f"✗ {para}: {motivo} ({segundos:.0f} s)"
        lineas.append(linea)
    return "\n".join(lineas)

