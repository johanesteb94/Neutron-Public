"""Quién puede mandar qué a la nube. El puente lo hace cumplir, no Claude."""

import os
import re
from pathlib import Path

import yaml

from .config import CONFIG, CONTEXTO, RAIZ, WORKTREES


ARCHIVO = RAIZ / "proyectos.yaml"
EQUIPO_YAML = RAIZ / "equipo.yaml"  # lo de este equipo: no viaja por git


class ErrorPrivacidad(Exception):
    pass


def equipo() -> str:
    """El nombre de este equipo (COMPUTERNAME): la clave de sus rutas en equipo.yaml. Si un proceso arranca con un
    entorno mínimo (el cliente MCP de Python solo pasa unas pocas variables, sin COMPUTERNAME), se pregunta a Windows:
    sin esto, los proyectos caían a la ruta de proyectos.yaml, que es la de otro equipo (E:\\proyecto en vez de D:\\proyecto,
    2026-11-25)."""
    nombre = os.environ.get("COMPUTERNAME", "")
    if not nombre:
        import platform
        nombre = platform.node().split(".")[0].upper()
    return nombre


def rutas_de_este_equipo() -> dict:
    """La carpeta de cada proyecto en este equipo: `rutas_proyectos.<COMPUTERNAME>` de equipo.yaml.
    Va ahí y no en proyectos.yaml porque cada equipo tiene la suya: en un archivo que viaja por git
    dejaba a proyectos.yaml distinto y sin commit en cada equipo, y eso frena el encuentro
    (2026-11-05). Va por nombre de equipo por si la carpeta se copia a otro."""
    try:
        datos = yaml.safe_load(EQUIPO_YAML.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    todas = datos.get("rutas_proyectos") if isinstance(datos, dict) else None
    propias = todas.get(equipo()) if isinstance(todas, dict) else None
    return propias if isinstance(propias, dict) else {}


def ruta_propia(nombre: str, conf: dict, propias: dict | None = None) -> str | None:
    """La carpeta anotada para este equipo: la de equipo.yaml o, si no, la de `rutas` en
    proyectos.yaml (donde se guardaba antes)."""
    propias = rutas_de_este_equipo() if propias is None else propias
    viejas = conf.get("rutas") if isinstance(conf.get("rutas"), dict) else {}
    propia = propias.get(nombre) or viejas.get(equipo())
    return str(propia) if propia else None


def proyectos() -> dict:
    """proyectos.yaml con `ruta_abs`: la carpeta en ESTE equipo. Un proyecto puede vivir en otra
    carpeta en cada equipo (D:\\proyecto aquí, E:\\proyecto en el portátil): la de este equipo va en
    equipo.yaml (`rutas_de_este_equipo`) y, si no hay, vale `ruta`."""
    if not ARCHIVO.is_file() and ARCHIVO.with_name("proyectos.ejemplo.yaml").is_file():
        # Una copia recién clonada de GitHub no trae proyectos.yaml (es del dueño, no va a git): parte del ejemplo.
        ARCHIVO.write_text(ARCHIVO.with_name("proyectos.ejemplo.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    datos = yaml.safe_load(ARCHIVO.read_text(encoding="utf-8")) or {}
    propias = rutas_de_este_equipo()
    for nombre, conf in datos.items():
        texto = str(ruta_propia(nombre, conf, propias) or conf.get("ruta") or "").strip()
        if not texto:
            # Sin carpeta en este equipo. Antes, Path("") junto a RAIZ daba LA CARPETA DE NEUTRON (2026-12-23: tres proyectos
            # del dueño sin ruta en este equipo apuntaban a Neutron, y una tarea o una prueba sobre ellos caía en su
            # código). Ahora apunta a una carpeta que no existe y que no es de Neutron: todo lo ve como «no está».
            conf["ruta_abs"] = str(RAIZ / "datos" / "proyectos-sin-carpeta" / nombre)
            conf["sin_carpeta"] = True
            continue
        ruta = Path(texto)
        conf["ruta_abs"] = _absoluta(ruta if ruta.is_absolute() else RAIZ / ruta)
    return datos


def _absoluta(ruta: Path) -> str:
    """resolve() pregunta al disco: con la unidad desconectada (WinError 433) o sin permiso (WinError 5) se cae.
    Sin el disco basta la ruta absoluta escrita: el proyecto sale como «no existe» y nada más se cae."""
    try:
        return str(ruta.resolve())
    except OSError:
        return os.path.abspath(ruta)


def carpeta_existe(ruta) -> bool:
    """¿Hay una carpeta ahí? Nunca se cae: una unidad desconectada o sin permiso cuenta como que no está
    (Path.is_dir solo se traga algunos errores de Windows; el 433 y el 5 tumbaban el panel)."""
    try:
        return Path(ruta).is_dir()
    except OSError:
        return False


def proyecto_de_ruta(ruta: str) -> tuple[str | None, dict]:
    """El proyecto cuya carpeta contiene la ruta. Gana la más específica:
    el sandbox está dentro del orquestador y debe resolverse como sandbox."""
    todos = proyectos()
    camino = Path(ruta).resolve()
    # Lo subido a contexto\<proyecto>\ es de ese proyecto aunque viva dentro del orquestador.
    if camino.is_relative_to(CONTEXTO) and camino != CONTEXTO:
        dueno = camino.relative_to(CONTEXTO).parts[0]
        return dueno, todos.get(dueno, {"privacidad": "solo_local"})  # sin registro: lo más estricto
    # Igual con los worktrees: <proyecto>-<tarea>, <proyecto>-dev y <proyecto>-release-<versión>.
    if camino.is_relative_to(WORKTREES) and camino != WORKTREES:
        dueno = re.sub(r"-(\d+|dev|release-.+)$", "", camino.relative_to(WORKTREES).parts[0])
        return dueno, todos.get(dueno, {"privacidad": "solo_local"})
    objetivo = str(camino).lower()
    mejor, mejor_conf, largo = None, {}, -1
    for nombre, conf in todos.items():
        base = conf["ruta_abs"].lower()
        if (objetivo == base or objetivo.startswith(base.rstrip("\\/") + "\\")) and len(base) > largo:
            mejor, mejor_conf, largo = nombre, conf, len(base)
    return mejor, mejor_conf


def privacidad(proyecto: str = "", ruta: str = "") -> tuple[str, str]:
    """(nombre del proyecto, privacidad). Por nombre si se da; si no, por ruta."""
    if proyecto:
        conf = proyectos().get(proyecto)
        if conf is None:
            return proyecto, CONFIG["privacidad_por_defecto"]
        return proyecto, conf.get("privacidad", CONFIG["privacidad_por_defecto"])
    if ruta:
        nombre, conf = proyecto_de_ruta(ruta)
        if nombre:
            return nombre, conf.get("privacidad", CONFIG["privacidad_por_defecto"])
    return proyecto or "sin_registrar", CONFIG["privacidad_por_defecto"]


def cliente_nube() -> bool:
    """¿Quién usa Neutron por MCP es un agente cuyo modelo puede estar en la nube y no es Claude?
    OpenCode (la app del dueño) registra a Neutron con NEUTRON_CLIENTE=opencode: lo que una
    herramienta le devuelva llega a su modelo (los gratis usan los datos). Claude es el
    orquestador de confianza; OpenCode no ve nada de un proyecto solo_local."""
    return os.environ.get("NEUTRON_CLIENTE", "").lower() not in ("", "claude")


def exigir_para_cliente(proyecto: str = "", ruta: str = "") -> str:
    """Para herramientas locales cuya respuesta lleva contenido del proyecto (resúmenes, auditorías,
    memorias): con Claude, cualquier privacidad; con un cliente de nube, como exigir_nube."""
    return exigir_nube(proyecto, ruta) if cliente_nube() else privacidad(proyecto, ruta)[0]


def exigir_nube(proyecto: str = "", ruta: str = "") -> str:
    """Lanza ErrorPrivacidad si el contenido no puede salir de la máquina."""
    nombre, priv = privacidad(proyecto, ruta)
    if priv == "solo_local":
        raise ErrorPrivacidad(
            f"El proyecto '{nombre}' es solo_local: su contenido no puede ir a la nube. "
            "Usa la variante con Ollama o hazlo directamente.")
    return nombre
