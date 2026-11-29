"""contrato.py — ¿el ejecutor cumplió su contrato? (tablero #134, fase «búnker»).

Sin modelo y sin red: solo reglas sobre lo que de verdad quedó en la copia de la tarea. Revisa que el ejecutor
- tocó solo los ARCHIVOS PERMITIDOS de su encargo (si el encargo los declara);
- en una obra, no tocó archivos de otro segmento y dejó su nota para los que siguen;
- no se cortó por presupuesto (lo que deja puede estar a medias);
- entregó algo, y el encargo dice cómo se comprueba.

Habla con los mismos tres niveles del veredicto único (#137): «bien», «revisar» o «rompe», cada hallazgo con su
texto en palabras simples. Se calcula al integrar o cuando se pide: nada de fondo.
"""

from __future__ import annotations

import fnmatch
import re
from pathlib import Path

# Lo que Neutron mismo deja en la copia de la tarea, o basura de herramientas: no es trabajo del ejecutor.
_IGNORAR = (".neutron/*", ".pytest*", "*__pycache__*", "*.pyc", ".ruff_cache/*", ".mypy_cache/*")
_LINEA_PERMITIDOS = re.compile(r"^[\s*_#>-]*ARCHIVOS\s+PERMITIDOS[\s*_]*:\s*(.+)$", re.I | re.M)
_LINEA_VERIFICACION = re.compile(r"^[\s*_#>-]*VERIFICACI[OÓ]N[\s*_]*:", re.I | re.M)
_ORDEN = {"bien": 0, "revisar": 1, "rompe": 2}


def _encargo(especificacion: str) -> str:
    """El encargo original, sin los relevos de intentos anteriores que Neutron agrega al reintentar."""
    return (especificacion or "").split("\n\n## Intento anterior")[0]


def permitidos(especificacion: str) -> list[str] | None:
    """Las rutas (o patrones con *) de las líneas «ARCHIVOS PERMITIDOS:», o None si el encargo no las declara.
    Quita lo que va entre paréntesis («(nuevo)») y acepta «,», «;» y « y » como separadores."""
    rutas: list[str] = []
    hallado = False
    for m in _LINEA_PERMITIDOS.finditer(_encargo(especificacion)):
        hallado = True
        linea = re.sub(r"\([^)]*\)", " ", m.group(1))
        for parte in re.split(r",|;|\s+y\s+", linea):
            ruta = parte.strip(" 	`'\"*").rstrip(".").strip().replace("\\", "/")
            ruta = ruta[2:] if ruta.startswith("./") else ruta
            if ruta and " " not in ruta and ruta not in rutas:
                rutas.append(ruta)
    return rutas if hallado else None


def _ignorado(archivo: str) -> bool:
    return any(fnmatch.fnmatch(archivo, patron) for patron in _IGNORAR)


def _permitido(archivo: str, lista: list[str]) -> bool:
    a = archivo.lower()
    for patron in lista:
        p = patron.lower().rstrip("/")
        if a == p or fnmatch.fnmatch(a, p) or a.startswith(p + "/"):
            return True
    return False


def _cambiados(directorio: str, base: str) -> list[str] | None:
    """Lo que cambió en la copia de la tarea desde su base (seguido y nuevo), o None si no se puede leer."""
    from . import guardian
    try:
        seguidos, nuevos = guardian._estado_git(Path(directorio), base)
    except Exception:  # noqa: BLE001 — sin git o sin carpeta: se dice, no se adivina
        return None
    return [a.replace("\\", "/") for a in dict.fromkeys(seguidos + nuevos) if not _ignorado(a.replace("\\", "/"))]


def revisar(t: dict, eventos: list[dict] | None = None, obra: dict | None = None,
            segmento: str = "", nota: str | None = None) -> dict:
    """El contrato de la tarea `t` (fila del registro: especificacion, directorio, base, estado, modo).
    `eventos`: su bitácora; `obra`/`segmento`/`nota`: si es un segmento de obra. Devuelve
    {"nivel", "hallazgos": [{"nivel", "texto"}], "cambiados", "permitidos"}."""
    especificacion = t.get("especificacion") or ""
    lista = permitidos(especificacion)
    hallazgos: list[dict] = []

    def hallar(nivel: str, texto_h: str):
        hallazgos.append({"nivel": nivel, "texto": texto_h})

    cambiados = None
    if t.get("directorio") and t.get("base") and Path(t["directorio"]).is_dir():
        cambiados = _cambiados(t["directorio"], t["base"])

    if cambiados is None:
        if t.get("modo", "desarrollo") == "desarrollo" and t.get("rama"):
            hallar("revisar", "No pude leer qué cambió en la copia de la tarea: revísalo a mano.")
    else:
        if not cambiados and t.get("modo", "desarrollo") == "desarrollo":
            hallar("revisar", "No entregó cambios: la copia de la tarea quedó igual que al empezar.")
        if lista is not None:
            for archivo in cambiados:
                if _permitido(archivo, lista):
                    continue
                otro = None
                if obra is not None:
                    from . import obra as obra_mod
                    otro = obra_mod.dueno(obra, archivo)
                if otro and otro != segmento:
                    hallar("rompe", f"Tocó {archivo}, que es del segmento «{otro}» de la obra: chocaría al juntarlos.")
                else:
                    hallar("revisar", f"Tocó {archivo}, que no estaba entre sus archivos permitidos.")

    if lista is not None and not _LINEA_VERIFICACION.search(_encargo(especificacion)):
        hallar("revisar", "El encargo no dice cómo se comprueba (falta la línea VERIFICACIÓN): nadie probó lo que hizo.")

    textos = " ".join(e.get("texto", "") for e in (eventos or []))
    if t.get("estado") == "abortada" or "presupuesto agotado" in textos:
        hallar("revisar", "Se cortó por presupuesto (tiempo, turnos o tokens): lo que dejó puede estar a medias.")

    if obra is not None and segmento and not (nota or "").strip():
        hallar("revisar", f"Es el segmento «{segmento}» de una obra y no dejó su nota (.neutron/obra/nota.md): "
                          "los que dependen de él no sabrán qué hizo.")

    nivel = max((h["nivel"] for h in hallazgos), key=_ORDEN.get, default="bien")
    return {"nivel": nivel, "hallazgos": hallazgos, "cambiados": cambiados or [], "permitidos": lista}


def de_tarea(tid: int) -> dict:
    """revisar() con todo lo que hace falta leído del registro, de la obra y de la copia de la tarea."""
    from . import colaboracion, pizarra, registro
    from . import obra as obra_mod
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t:
        raise ValueError(f"No encuentro la tarea {tid}.")
    if not t.get("rama"):
        raise ValueError(f"La tarea {tid} ya no tiene su copia de trabajo (se integró, se descartó o se reintentó): "
                         "el contrato se revisa antes de integrar.")
    obra, segmento, nota = None, "", None
    cual = colaboracion.de_encargo(t.get("especificacion") or "")
    if cual:
        obra = obra_mod.cargar(cual[0])
        segmento = cual[1] if obra is not None else ""
        nota = pizarra.leer_nota(t.get("directorio") or "")
    return revisar(t, registro.eventos(con, tid), obra, segmento, nota)


def texto(r: dict) -> str:
    """En palabras simples: una línea de veredicto y, debajo, cada hallazgo."""
    if r["nivel"] == "bien":
        cabeza = "Cumplió su contrato" + (f": tocó {len(r['cambiados'])} archivo(s), todos permitidos."
                                          if r["permitidos"] is not None else
                                          " (el encargo no declara archivos permitidos: no se revisó el alcance).")
        return cabeza
    peor = next(h for h in r["hallazgos"] if h["nivel"] == r["nivel"])
    cabeza = ("No lo traigas: " if r["nivel"] == "rompe" else "Revisa esto antes: ") + peor["texto"]
    resto = [f"- {h['texto']}" for h in r["hallazgos"] if h is not peor]
    return "\n".join([cabeza] + resto)
