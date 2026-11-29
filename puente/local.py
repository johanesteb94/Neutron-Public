"""Preguntar a los servicios de este mismo equipo (Ollama, Colibri, el broker) sin gastar de más.

Medido el 2026-11-18 en la tarjeta «Tu equipo» (8,8 s cada 30 s):
- en Windows, conectarse a un puerto CERRADO de 127.0.0.1 no falla al instante: el sistema reintenta y tarda ~2 s.
  Con Ollama apagado eso eran 4 s por medición. Se toca antes el puerto con un socket de espera corta: si está
  cerrado, la respuesta es «no» en milisegundos y no se arma ninguna petición;
- cada ``httpx.get`` suelto crea un cliente nuevo y carga los certificados SSL (0,75 s), aunque la dirección sea
  http. Aquí hay UN cliente para todo lo local, sin SSL ni proxies del sistema.
"""

import socket
from urllib.parse import urlsplit

import httpx

ESPERA_PUERTO_S = 0.25   # localhost contesta en microsegundos: si no aceptó en 250 ms, no está

_cliente: httpx.Client | None = None


def cliente() -> httpx.Client:
    """El cliente compartido (se crea la primera vez; httpx.Client se puede usar desde varios hilos)."""
    global _cliente
    if _cliente is None:
        _cliente = httpx.Client(trust_env=False, verify=False, timeout=5)
    return _cliente


def puerto_abierto(host: str, puerto: int, espera_s: float = ESPERA_PUERTO_S) -> bool:
    try:
        with socket.create_connection((host, puerto), timeout=espera_s):
            return True
    except OSError:
        return False


def get(url: str, timeout: float = 3, **kw) -> httpx.Response:
    """GET a un servicio local. Si el puerto está cerrado, lanza httpx.ConnectError sin esperar los ~2 s de Windows.
    Quien llama ya maneja httpx.HTTPError como «no responde»: el comportamiento no cambia, solo el tiempo."""
    partes = urlsplit(url)
    puerto = partes.port or (443 if partes.scheme == "https" else 80)
    if not puerto_abierto(partes.hostname or "127.0.0.1", puerto):
        raise httpx.ConnectError(f"{partes.hostname}:{puerto} cerrado")
    return cliente().get(url, timeout=timeout, **kw)
