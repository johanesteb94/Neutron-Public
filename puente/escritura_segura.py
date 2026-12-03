"""Escribir un archivo de configuración sin poder dejarlo dañado (2026-12-03).

Lo que pasó: el config.toml de Codex amaneció con su tamaño de siempre y TODOS los bytes en cero, y Codex no abría.
Es la huella de un apagado o cuelgue justo después de escribir: en NTFS el cambio de nombre (os.replace) puede llegar
al disco antes que los datos del temporal si nadie los forzó con fsync. Además el respaldo se tomaba solo la primera
vez, así que al restaurarlo se perdían los cambios de después.

Reglas de `escribir`:
1. El contenido nuevo se valida ANTES de escribir (si no parsea, no se toca nada).
2. Si el archivo actual está dañado (ceros, no es UTF-8 o no parsea), NO se toca: se avisa y se dice dónde está el
   respaldo. Arreglarlo es de la persona; Neutron no adivina.
3. Respaldo vivo: antes de cambiar un archivo sano, su versión actual pasa al respaldo (también de forma segura). Un
   archivo dañado nunca pisa al respaldo bueno.
4. Temporal en la misma carpeta, flush + fsync, se relee y se compara byte a byte, y solo entonces os.replace.
"""

import os
import tempfile
from pathlib import Path
from typing import Callable


class ArchivoDanado(RuntimeError):
    """El archivo que se iba a cambiar ya está dañado: no se tocó."""


def danado(crudo: bytes, validar: Callable[[str], object] | None = None) -> str:
    """'' si el contenido está sano; si no, en palabras qué tiene. Un archivo vacío cuenta como sano."""
    if not crudo:
        return ""
    if b"\x00" in crudo:
        return "tiene ceros en vez de texto (suele pasar si el equipo se apagó mientras se guardaba)"
    try:
        texto = crudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return "no es texto UTF-8"
    if validar is not None:
        try:
            validar(texto)
        except Exception as e:  # noqa: BLE001 — cualquier error del parser es «no parsea»
            return f"no se puede leer ({type(e).__name__})"
    return ""


def _escribir_bytes(ruta: Path, datos: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=ruta.name + ".", suffix=".neutron-tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(datos)
            f.flush()
            os.fsync(f.fileno())
        if Path(tmp).read_bytes() != datos:
            raise OSError(f"{ruta.name}: lo escrito no coincide al releerlo; no se cambió nada.")
        os.replace(tmp, ruta)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def escribir(ruta: Path, texto: str, *, validar: Callable[[str], object] | None = None,
             respaldo: Path | None = None, fin_de_linea: str | None = None) -> None:
    """Escribe `texto` en `ruta` sin poder dejarla dañada (ver el docstring del módulo).
    fin_de_linea: None conserva el del archivo actual ("\\r\\n" si ya lo tenía); si no existe, "\\n"."""
    ruta = Path(ruta)
    if validar is not None:
        validar(texto)
    actual = ruta.read_bytes() if ruta.is_file() else None
    if actual is not None:
        motivo = danado(actual, validar)
        if motivo:
            donde = f" El último bueno está en {respaldo}." if respaldo is not None and respaldo.is_file() else ""
            raise ArchivoDanado(f"{ruta} {motivo}; no lo toqué.{donde}")
    if fin_de_linea is None:
        fin_de_linea = "\r\n" if actual and b"\r\n" in actual else "\n"
    datos = texto.replace("\r\n", "\n").replace("\n", fin_de_linea).encode("utf-8")
    if actual == datos:
        return
    ruta.parent.mkdir(parents=True, exist_ok=True)
    if respaldo is not None and actual:
        _escribir_bytes(Path(respaldo), actual)
    _escribir_bytes(ruta, datos)
