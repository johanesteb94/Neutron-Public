"""Lo que llaman el MCP (`probar_flujo`) y el panel: elige qué revisar y deja el informe.

- un archivo .html → boceto (escritorio y celular; con objetivo o pasos, además se recorre)
- un archivo de video → reproducción y cuadros
- sin archivo → la app de la tarea o del proyecto, encendida sobre una copia, recorrida paso a paso
- nivel=2 → lo mismo con las manos de escritorio (pantalla virtual aparte), solo si se preparó
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import carpeta_de, informe, recorrer
from . import web


def destino(tarea: int = 0, proyecto: str = "") -> tuple[Path, dict, str, str]:
    """(carpeta, perfil, nombre del proyecto, clave del informe) de una tarea o un proyecto registrado."""
    from .. import laboratorio, registro
    from ..privacidad import proyectos
    if tarea:
        t = registro.tarea(registro.conectar(), tarea)
        if not t:
            raise ValueError(f"No encuentro la tarea {tarea}.")
        carpeta = Path(t.get("directorio") or "")
        if not carpeta.is_dir():
            raise ValueError(f"La tarea {tarea} ya no tiene su carpeta (se integró o se descartó).")
        return carpeta, laboratorio.perfil(t.get("proyecto") or ""), t.get("proyecto") or "", f"tarea-{tarea}"
    conf = proyectos().get(proyecto)
    if not conf:
        raise ValueError(f"No conozco el proyecto «{proyecto}». Dame una tarea o un proyecto registrado.")
    if not Path(conf["ruta_abs"]).is_dir():
        raise ValueError(f"El proyecto «{proyecto}» no tiene su carpeta en este equipo: no hay qué probar.")
    return Path(conf["ruta_abs"]), conf, proyecto, "proyecto-" + re.sub(r"[^\w\-]", "_", proyecto)


def _archivo(carpeta: Path, archivo: str) -> Path:
    """El archivo pedido, SOLO si está dentro de la carpeta de la tarea o del proyecto."""
    ruta = Path(archivo)
    ruta = (ruta if ruta.is_absolute() else carpeta / ruta).resolve()
    if not ruta.is_relative_to(carpeta.resolve()):
        raise ValueError("El archivo debe estar dentro de la carpeta de la tarea o del proyecto.")
    if not ruta.is_file():
        raise ValueError(f"No existe: {archivo}")
    return ruta


def probar(tarea: int = 0, proyecto: str = "", archivo: str = "", objetivo: str = "", criterios: str = "",
           pasos: str = "", movil: bool = False, animada: bool = False, nivel: int = 1, max_pasos: int = 12,
           avisar=None, detener=None, proponer=None) -> dict:
    """Corre la prueba y devuelve {"resultado", "texto", "carpeta"}. No decide nada que no se pueda comprobar."""
    carpeta, perfil, nombre, clave = destino(tarea, proyecto)
    salida = carpeta_de(clave)
    salida.mkdir(parents=True, exist_ok=True)
    for viejo in salida.glob("*.png"):  # las capturas de la prueba anterior no se mezclan con las nuevas
        viejo.unlink()
    if nivel == 2:
        from . import escritorio
        r = escritorio.probar(carpeta, perfil, objetivo=objetivo, criterios=criterios, pasos=pasos,
                              max_pasos=max_pasos, carpeta_informe=salida, avisar=avisar, detener=detener,
                              proponer=proponer)
        texto = informe(r, f"{nombre} (nivel 2, pantalla virtual)", objetivo)
    elif archivo:
        ruta = _archivo(carpeta, archivo)
        if ruta.suffix.lower() in web.VIDEOS:
            r = web.revisar_video(ruta, salida)
            texto = web.informe_revision(r, ruta.name)
        elif ruta.suffix.lower() in web.HTMLS:
            r = web.revisar_html(ruta, salida, animada=animada)
            texto = web.informe_revision(r, ruta.name)
            if objetivo.strip() or pasos.strip():
                with web.servir(ruta.parent) as base, \
                        web.ManosWeb(f"{base}/{ruta.name}", *(web.CELULAR if movil else web.ESCRITORIO),
                                     movil=movil) as manos:
                    flujo = recorrer(manos, objetivo, criterios, pasos, max_pasos, proponer=proponer,
                                     carpeta=salida, avisar=avisar, detener=detener)
                r["flujo"] = flujo.dict()
                texto += "\n\n" + informe(flujo, ruta.name, objetivo)
                if flujo.veredicto == "falló":
                    r["veredicto"] = "falló"
        else:
            raise ValueError("Sé revisar páginas HTML y videos (mp4, webm, mov). Para una app, no des archivo.")
    else:
        with web.app_en_copia(carpeta, perfil) as s, \
                web.ManosWeb(s["url"], *(web.CELULAR if movil else web.ESCRITORIO), movil=movil) as manos:
            r = recorrer(manos, objetivo, criterios, pasos, max_pasos, proponer=proponer, carpeta=salida,
                         avisar=avisar, detener=detener)
        texto = informe(r, nombre, objetivo)
    resultado = r if isinstance(r, dict) else r.dict()
    resultado.setdefault("tipo", "flujo")
    (salida / "resultado.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")
    (salida / "informe.md").write_text(texto, encoding="utf-8")
    return {"resultado": resultado, "texto": texto, "carpeta": str(salida), "clave": clave}
