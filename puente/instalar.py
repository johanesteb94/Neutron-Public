"""Conecta Neutron con Claude Code y con OpenCode en ESTE equipo:

1. Copia las skills de skill/ (neutron, ias-web) a %USERPROFILE%\\.claude\\skills\\.
2. Registra orq-puente como servidor MCP de usuario en %USERPROFILE%\\.claude.json.
3. Registra Neutron como servidor MCP en la configuración global de OpenCode
   (%USERPROFILE%\\.config\\opencode\\opencode.json), con NEUTRON_CLIENTE=opencode: así el dueño
   trabaja con Neutron desde la app de OpenCode cuando Claude no está (y no ve nada solo_local).
   Las tareas de Neutron no lo usan: opencode/opencode.json lo apaga para su `opencode serve`.

Lo corre cada arranque, dentro del mismo proceso (también en el .exe, que no trae intérprete): si la
USB cambia de letra, las rutas se corrigen solas. Si nada cambió, no escribe nada. El MCP queda con
lo que arrancó: el .exe registra app\\neutron-mcp.exe (sin .venv que se rompa al cambiar de equipo);
Neutron.bat, el Python del .venv con servidor_mcp.py (para desarrollar Neutron).

Candado (2026-11-25): el código de Dev NO pisa un registro que apunta a una app instalada que existe
(neutron-mcp.exe). Si lo pisaba, todas las conversaciones de Claude Code y OpenCode quedaban con la bóveda
de Dev (otro tablero, otras notas y decisiones) en vez de la del uso diario. Para usar el MCP de Dev a
propósito: scripts\\instalar_claude.py --dev (la app instalada lo recupera al arrancar).
"""

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

from .config import RAIZ

CLAUDE = Path.home() / ".claude"
CONFIG_CLAUDE = Path.home() / ".claude.json"
CONFIG_OPENCODE = Path.home() / ".config" / "opencode" / "opencode.json"


def comando_mcp() -> list[str]:
    """Cómo arranca el servidor MCP de Neutron: el .exe de consola junto al de la app, o el código."""
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).resolve().parent / "neutron-mcp.exe")]
    return [str(RAIZ / ".venv" / "Scripts" / "python.exe"), str(RAIZ / "servidor_mcp.py")]


def instalar_skill(nombre: str) -> str:
    """Copia skill/<nombre> encima de la instalada. No borra archivos que solo estén
    en la instalada (p. ej. mis-plataformas.md de ias-web, que es personal)."""
    origen, destino = RAIZ / "skill" / nombre, CLAUDE / "skills" / nombre
    iguales = destino.is_dir() and all(
        (destino / f.relative_to(origen)).is_file()
        and (destino / f.relative_to(origen)).read_bytes() == f.read_bytes()
        for f in origen.rglob("*") if f.is_file())
    if iguales:
        return f"skill {nombre}: al día"
    nueva = not destino.exists()
    shutil.copytree(origen, destino, dirs_exist_ok=True)
    return f"skill {nombre}: " + ("instalada" if nueva else "actualizada")


def instalar_skills() -> list[str]:
    if not (RAIZ / "skill").is_dir():
        return ["skills: esta copia no trae la carpeta skill\\"]
    # Antes se llamaba 'orquestador': quitar esa copia para que no haya dos skills iguales.
    vieja = CLAUDE / "skills" / "orquestador" / "SKILL.md"
    if vieja.exists() and "name: orquestador" in vieja.read_text(encoding="utf-8"):
        shutil.rmtree(vieja.parent)
    return [instalar_skill(d.name) for d in sorted((RAIZ / "skill").iterdir()) if (d / "SKILL.md").is_file()]


def _escribir_json(ruta: Path, datos: dict, prefijo: str) -> None:
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=prefijo)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(datos, f, indent=2, ensure_ascii=False)
    os.replace(tmp, ruta)


def _es_instalada(comando) -> bool:
    """¿El registro actual es el .exe de una app instalada que sigue en su sitio?"""
    if isinstance(comando, list):
        comando = comando[0] if comando else ""
    return bool(comando) and Path(comando).name.lower() == "neutron-mcp.exe" and Path(comando).is_file()


def _dev_respeta(actual, forzar_dev: bool) -> bool:
    """Dev (sin congelar) deja quieto el registro de la app instalada, salvo que se pida a propósito."""
    return not getattr(sys, "frozen", False) and not forzar_dev and _es_instalada(actual)


def registrar_mcp(forzar_dev: bool = False) -> str:
    comando, *args = comando_mcp()
    deseado = {"type": "stdio", "command": comando, "args": args, "env": {}}
    # Claude Code reescribe este archivo a menudo: leer, cambiar solo nuestra clave
    # y escribir de golpe; luego comprobar que el cambio sigue ahí.
    for _ in range(3):
        datos = json.loads(CONFIG_CLAUDE.read_text(encoding="utf-8")) if CONFIG_CLAUDE.exists() else {}
        servidores = datos.setdefault("mcpServers", {})
        if servidores.get("orq-puente") == deseado:
            return "MCP orq-puente: al día"
        if _dev_respeta((servidores.get("orq-puente") or {}).get("command"), forzar_dev):
            return (f"MCP orq-puente: lo atiende la app instalada ({servidores['orq-puente']['command']}); "
                    "Dev no lo cambia (scripts\\instalar_claude.py --dev para usar el de Dev)")
        respaldo = CONFIG_CLAUDE.with_name(".claude.json.orq-respaldo")
        if CONFIG_CLAUDE.exists() and not respaldo.exists():
            shutil.copy2(CONFIG_CLAUDE, respaldo)
        servidores["orq-puente"] = deseado
        _escribir_json(CONFIG_CLAUDE, datos, ".claude.json.")
        time.sleep(1.5)
        if json.loads(CONFIG_CLAUDE.read_text(encoding="utf-8")).get("mcpServers", {}).get("orq-puente") == deseado:
            return "MCP orq-puente: registrado (se activa en las sesiones nuevas de Claude Code)"
    return "MCP orq-puente: NO quedó registrado (Claude Code reescribió el archivo). Cierra la app y repite."


def registrar_en_opencode(forzar_dev: bool = False) -> str:
    deseado = {"type": "local", "enabled": True, "timeout": 30000, "command": comando_mcp(),
               "environment": {"NEUTRON_CLIENTE": "opencode"}}
    if CONFIG_OPENCODE.exists():
        try:
            datos = json.loads(CONFIG_OPENCODE.read_text(encoding="utf-8"))
        except ValueError:  # JSONC con comentarios: no tocar lo que el dueño escribió a mano
            return f"OpenCode: {CONFIG_OPENCODE} tiene comentarios; agrega a mano el MCP 'neutron' (ver skill neutron)"
    else:
        datos = {"$schema": "https://opencode.ai/config.json"}
    servidores = datos.setdefault("mcp", {})
    if servidores.get("neutron") == deseado:
        return "OpenCode: Neutron al día"
    if _dev_respeta((servidores.get("neutron") or {}).get("command"), forzar_dev):
        return "OpenCode: lo atiende la app instalada; Dev no lo cambia"
    respaldo = CONFIG_OPENCODE.with_name("opencode.json.neutron-respaldo")
    if CONFIG_OPENCODE.exists() and not respaldo.exists():
        shutil.copy2(CONFIG_OPENCODE, respaldo)
    servidores["neutron"] = deseado
    CONFIG_OPENCODE.parent.mkdir(parents=True, exist_ok=True)
    _escribir_json(CONFIG_OPENCODE, datos, "opencode.json.")
    return "OpenCode: Neutron registrado (ábrelo de nuevo para que lo tome)"


def todo(forzar_dev: bool = False) -> list[str]:
    """Las tres cosas; lo que falle se dice y el arranque sigue."""
    lineas = []
    try:
        lineas += instalar_skills()
        lineas.append(registrar_mcp(forzar_dev))
    except Exception as e:
        lineas.append(f"No se pudo conectar con Claude Code: {e}")
    try:
        lineas.append(registrar_en_opencode(forzar_dev))
    except Exception as e:
        lineas.append(f"No se pudo conectar con OpenCode: {e}")
    return lineas
