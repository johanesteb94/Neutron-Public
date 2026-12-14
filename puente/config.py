"""Rutas, llaves y configuración. Todo relativo a la carpeta del orquestador,
para que funcione igual desde D:\\ o desde la USB con otra letra."""

import os
import sys
from pathlib import Path

import truststore
import yaml

# Certificados del almacén de Windows para TODO lo que sale a internet (httpx incluido). Con un
# antivirus que inspecciona TLS (Kaspersky, en el portátil del dueño) el certificado que llega lo
# firma su raíz, que está en Windows y no en certifi: OpenAI fallaba con CERTIFICATE_VERIFY_FAILED
# y DeepSeek a ratos (medido el 2026-10-24). Mismo arreglo en otros proyectos.
truststore.inject_into_ssl()


def raiz(ejecutable: str | os.PathLike | None = None) -> Path:
    """La carpeta de Neutron: la del código o, empaquetada (PyInstaller), la del .exe. Ahí viven
    config, plantillas, datos y .env. Dos formas del .exe:
    - para repartir: dist\\Neutron\\Neutron.exe con config\\ al lado → la carpeta del .exe;
    - para el uso diario del dueño: <su carpeta>\\app\\Neutron.exe → la carpeta de arriba, con sus
      datos, proyectos y memorias (así no hay .venv que se rompa al cambiar de equipo)."""
    if getattr(sys, "frozen", False):
        carpeta = Path(ejecutable or sys.executable).resolve().parent
        if not (carpeta / "config").is_dir() and (carpeta.parent / "config").is_dir():
            return carpeta.parent
        return carpeta
    return Path(__file__).resolve().parent.parent


RAIZ = raiz()
DATOS = RAIZ / "datos"
UV_PROPIO = RAIZ / "herramientas" / "uv"  # uv.exe y uvx.exe que trae el instalador (2026-12-14, #180)


def herramientas_en_path(entorno: dict | None = None) -> list[str]:
    """Pone al frente del PATH el uv que trae Neutron y el de ~/.local/bin (donde lo deja su instalador oficial).
    Así `shutil.which("uv")` y cada comando que llama a «uv» o «uvx» por su nombre lo encuentran también en un
    equipo nuevo, sin setup.ps1 (que no viene en el instalador). Devuelve las carpetas agregadas."""
    entorno = os.environ if entorno is None else entorno
    actuales = [p for p in entorno.get("PATH", "").split(os.pathsep) if p]
    normal = {os.path.normcase(os.path.normpath(p)) for p in actuales}
    nuevas = []
    for carpeta in (UV_PROPIO, Path.home() / ".local" / "bin"):
        if (carpeta / ("uv.exe" if os.name == "nt" else "uv")).is_file() \
                and os.path.normcase(os.path.normpath(str(carpeta))) not in normal:
            nuevas.append(str(carpeta))
    if nuevas:
        entorno["PATH"] = os.pathsep.join(nuevas + actuales)
    return nuevas


herramientas_en_path()


def comando_neutron(pieza: str, *args: str) -> list[str]:
    """Cómo lanzar otra pieza de Neutron como proceso aparte (el broker, el MCP): con el Python del
    .venv desde el código, o con neutron-mcp.exe cuando corre empaquetado (el .exe no es intérprete)."""
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve().parent / "neutron-mcp.exe"), f"--{pieza}", *args]
    return [str(RAIZ / ".venv" / "Scripts" / "python.exe"), "-m", f"puente.{pieza}", *args]


def python_scripts() -> str | None:
    """El Python que corre los scripts del proyecto (instalar_claude, pruebas...). En la
    app empaquetada es el .venv de la carpeta —el .exe no es intérprete—; None si esa
    copia no trae .venv (la app empaquetada sola no puede correrlos)."""
    if not getattr(sys, "frozen", False):
        return sys.executable
    venv = RAIZ / ".venv" / "Scripts" / "python.exe"
    return str(venv) if venv.exists() else None
BANDEJA = RAIZ / "bandeja"
CONTEXTO = RAIZ / "contexto"  # paquetes de contexto subidos, uno por proyecto
WORKTREES = RAIZ / "worktrees"  # una copia aislada por tarea: <proyecto>-<tarea>; y <proyecto>-dev
CACHE_UV = RAIZ / "cache-uv"    # en el mismo disco que los worktrees: uv enlaza en vez de copiar
RELEASES = RAIZ / "releases"    # lo que se migró a productivo, por proyecto y versión


def dentro_de_tarea() -> bool:
    """Este código corre dentro de una tarea (lo lanzó la IA o es la copia de Neutron en un worktree):
    no debe arrancar ni cerrar los servicios reales. El 2026-10-24 una tarea sobre Neutron corrió sus
    tests en su worktree y relanzó el broker desde ahí, sin .env: todas las tareas quedaron sin llaves."""
    return bool(os.environ.get("NEUTRON_EJECUTOR")) or RAIZ.parent.name == "worktrees"


def cargar_env() -> None:
    """Lee .env sin pisar variables que ya vengan del entorno."""
    archivo = RAIZ / ".env"
    if not archivo.exists():
        return
    for linea in archivo.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        os.environ.setdefault(clave.strip(), valor.strip().strip('"'))


def _mezclar(base: dict, encima: dict) -> dict:
    """Pone «encima» sobre «base», sección por sección."""
    for clave, valor in encima.items():
        if isinstance(valor, dict) and isinstance(base.get(clave), dict):
            _mezclar(base[clave], valor)
        else:
            base[clave] = valor
    return base


def cargar_config() -> dict:
    """config/orquestador.yaml, con lo de este equipo encima: equipo.yaml, que no viaja por git y
    no sale en la copia pública (ahí va, por ejemplo, encender el navegador de asesores)."""
    base = yaml.safe_load((RAIZ / "config" / "orquestador.yaml").read_text(encoding="utf-8"))
    equipo = RAIZ / "equipo.yaml"
    if equipo.is_file():
        _mezclar(base, yaml.safe_load(equipo.read_text(encoding="utf-8")) or {})
    return base


cargar_env()
CONFIG = cargar_config()
# El modelo por defecto es el primer escalón de la escalera (config/orquestador.yaml).
if CONFIG["opencode"].get("escalera"):
    CONFIG["opencode"].setdefault("modelo", CONFIG["opencode"]["escalera"][0])
DATOS.mkdir(exist_ok=True)
