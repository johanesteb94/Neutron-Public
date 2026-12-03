"""Conecta Neutron con Claude Code y con OpenCode en ESTE equipo:

1. Copia las skills de skill/ (neutron, ias-web) a %USERPROFILE%\\.claude\\skills\\.
2. Registra orq-puente como servidor MCP de usuario en %USERPROFILE%\\.claude.json.
3. Registra Neutron como servidor MCP en la configuración global de OpenCode
   (%USERPROFILE%\\.config\\opencode\\opencode.json), con NEUTRON_CLIENTE=opencode: así el dueño
   trabaja con Neutron desde la app de OpenCode cuando Claude no está (y no ve nada solo_local).
   Las tareas de Neutron no lo usan: opencode/opencode.json lo apaga para su `opencode serve`.
4. Si Codex está instalado (%USERPROFILE%\\.codex), registra Neutron en su config.toml con NEUTRON_CLIENTE=codex
   (2026-12-01): quien prefiera Codex a Claude también lo usa, y tampoco ve nada solo_local.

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
import shutil
import sys
import time
from pathlib import Path

from . import escritura_segura
from .config import RAIZ

CLAUDE = Path.home() / ".claude"
CONFIG_CLAUDE = Path.home() / ".claude.json"
CONFIG_OPENCODE = Path.home() / ".config" / "opencode" / "opencode.json"
CONFIG_CODEX = Path.home() / ".codex" / "config.toml"
CABECERA_CODEX = "[mcp_servers.neutron]"
# Las skills que también reciben las OTRAS IAs que usan Neutron por MCP (2026-12-03, #161: la app de ChatGPT delegó
# sin saber cómo y lo que hizo no quedó visible). Van a la carpeta de skills de cada una, si está instalada. En Claude
# usar-neutron va apagada (disable-model-invocation: ya tiene la skill neutron); a las otras se les copia sin ese campo.
SKILLS_OTRAS_IAS = ("usar-neutron", "preparar-encargo", "desarrollo-seguro")
CARPETAS_OTRAS_IAS = (Path.home() / ".codex" / "skills", Path.home() / ".gemini" / "skills",
                      Path.home() / ".agents" / "skills")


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
    hechas = [instalar_skill(d.name) for d in sorted((RAIZ / "skill").iterdir()) if (d / "SKILL.md").is_file()]
    return hechas + instalar_skills_otras_ias()


def instalar_skills_otras_ias(carpetas=None) -> list[str]:
    """Copia SKILLS_OTRAS_IAS a la carpeta de skills de cada IA instalada (la de arriba de 'skills' existe)."""
    salida = []
    for carpeta in (CARPETAS_OTRAS_IAS if carpetas is None else carpetas):
        if not carpeta.parent.is_dir():
            continue
        for nombre in SKILLS_OTRAS_IAS:
            origen = RAIZ / "skill" / nombre
            if not (origen / "SKILL.md").is_file():
                continue
            destino = carpeta / nombre
            try:
                cambio = False
                for f in origen.rglob("*"):
                    if not f.is_file() or "__pycache__" in f.parts:
                        continue
                    datos = f.read_bytes()
                    if f.name == "SKILL.md":   # sin el campo de Claude: en las otras IAs debe poder cargarse sola
                        datos = b"".join(l for l in datos.splitlines(keepends=True)
                                         if not l.startswith(b"disable-model-invocation:"))
                    final = destino / f.relative_to(origen)
                    if final.is_file() and final.read_bytes() == datos:
                        continue
                    final.parent.mkdir(parents=True, exist_ok=True)
                    final.write_bytes(datos)
                    cambio = True
                if cambio:
                    salida.append(f"skill {nombre} en {carpeta.parent.name}: al día")
            except OSError as e:
                salida.append(f"skill {nombre} en {carpeta.parent.name}: no se pudo ({e})")
    return salida


def _escribir_json(ruta: Path, datos: dict, respaldo: Path) -> None:
    """Con escritura_segura: valida, respaldo vivo, fsync y reemplazo atómico; un archivo dañado no se toca."""
    escritura_segura.escribir(ruta, json.dumps(datos, indent=2, ensure_ascii=False), validar=json.loads,
                              respaldo=respaldo)


def _leer_sano(ruta: Path, validar, respaldo: Path) -> str:
    """El texto de una configuración ajena, o ArchivoDanado si está dañada (ceros, no UTF-8, no parsea)."""
    if not ruta.exists():
        return ""
    crudo = ruta.read_bytes()
    motivo = escritura_segura.danado(crudo, validar)
    if motivo:
        donde = f" El último bueno está en {respaldo}." if respaldo.is_file() else ""
        raise escritura_segura.ArchivoDanado(f"{ruta} {motivo}; no lo toqué.{donde}")
    return crudo.decode("utf-8-sig").replace("\r\n", "\n")  # como read_text: el bloque se compara sin \r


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
    respaldo = CONFIG_CLAUDE.with_name(".claude.json.orq-respaldo")
    for _ in range(3):
        try:
            datos = json.loads(_leer_sano(CONFIG_CLAUDE, json.loads, respaldo) or "{}")
        except escritura_segura.ArchivoDanado as e:
            return f"MCP orq-puente: {e}"
        servidores = datos.setdefault("mcpServers", {})
        if servidores.get("orq-puente") == deseado:
            return "MCP orq-puente: al día"
        if _dev_respeta((servidores.get("orq-puente") or {}).get("command"), forzar_dev):
            return (f"MCP orq-puente: lo atiende la app instalada ({servidores['orq-puente']['command']}); "
                    "Dev no lo cambia (scripts\\instalar_claude.py --dev para usar el de Dev)")
        servidores["orq-puente"] = deseado
        _escribir_json(CONFIG_CLAUDE, datos, respaldo)
        time.sleep(1.5)
        if json.loads(CONFIG_CLAUDE.read_text(encoding="utf-8")).get("mcpServers", {}).get("orq-puente") == deseado:
            return "MCP orq-puente: registrado (se activa en las sesiones nuevas de Claude Code)"
    return "MCP orq-puente: NO quedó registrado (Claude Code reescribió el archivo). Cierra la app y repite."


def registrar_en_opencode(forzar_dev: bool = False) -> str:
    deseado = {"type": "local", "enabled": True, "timeout": 30000, "command": comando_mcp(),
               "environment": {"NEUTRON_CLIENTE": "opencode", "NEUTRON_PERFIL": "corto"}}
    respaldo = CONFIG_OPENCODE.with_name("opencode.json.neutron-respaldo")
    if CONFIG_OPENCODE.exists():
        crudo = CONFIG_OPENCODE.read_bytes()
        motivo = escritura_segura.danado(crudo)  # ceros o no UTF-8: dañado, no «con comentarios»
        if motivo:
            donde = f" El último bueno está en {respaldo}." if respaldo.is_file() else ""
            return f"OpenCode: {CONFIG_OPENCODE} {motivo}; no lo toqué.{donde}"
        try:
            datos = json.loads(crudo.decode("utf-8-sig"))
        except ValueError:  # JSONC con comentarios: no tocar lo que el dueño escribió a mano
            return f"OpenCode: {CONFIG_OPENCODE} tiene comentarios; agrega a mano el MCP 'neutron' (ver skill neutron)"
    else:
        datos = {"$schema": "https://opencode.ai/config.json"}
    servidores = datos.setdefault("mcp", {})
    if servidores.get("neutron") == deseado:
        return "OpenCode: Neutron al día"
    if _dev_respeta((servidores.get("neutron") or {}).get("command"), forzar_dev):
        return "OpenCode: lo atiende la app instalada; Dev no lo cambia"
    servidores["neutron"] = deseado
    _escribir_json(CONFIG_OPENCODE, datos, respaldo)
    return "OpenCode: Neutron registrado (ábrelo de nuevo para que lo tome)"


def _toml_literal(texto: str) -> str:
    """Una cadena TOML: literal ('...') si se puede (las rutas de Windows llevan barras invertidas)."""
    return f"'{texto}'" if "'" not in texto and "\n" not in texto else json.dumps(texto)


def _bloque_codex() -> str:
    comando, *args = comando_mcp()
    return (f"{CABECERA_CODEX}\n"
            f"command = {_toml_literal(comando)}\n"
            f"args = [{', '.join(_toml_literal(a) for a in args)}]\n"
            "startup_timeout_sec = 30\n\n"
            "[mcp_servers.neutron.env]\n"
            'NEUTRON_CLIENTE = "codex"\n'
            'NEUTRON_PERFIL = "corto"\n')


def _partir_codex(texto: str) -> tuple[str, str, str]:
    """(antes, bloque de Neutron, después): el bloque va de su cabecera hasta la siguiente tabla ajena."""
    lineas = texto.splitlines(keepends=True)
    ini = next((i for i, l in enumerate(lineas) if l.strip() == CABECERA_CODEX), None)
    if ini is None:
        return texto, "", ""
    fin = ini + 1
    while fin < len(lineas):
        l = lineas[fin].strip()
        if l.startswith("[") and not l.startswith("[mcp_servers.neutron.") and l != CABECERA_CODEX:
            break
        fin += 1
    return "".join(lineas[:ini]), "".join(lineas[ini:fin]), "".join(lineas[fin:])


def registrar_en_codex(forzar_dev: bool = False) -> str:
    """Neutron en Codex (CLI y app), solo si Codex está instalado. Toca únicamente su bloque [mcp_servers.neutron]."""
    if not CONFIG_CODEX.parent.is_dir():
        return "Codex: no está instalado (si lo instalas, abre Neutron de nuevo y se conecta solo)"
    import tomllib
    respaldo = CONFIG_CODEX.with_name("config.toml.neutron-respaldo")
    try:
        texto = _leer_sano(CONFIG_CODEX, tomllib.loads, respaldo)
    except escritura_segura.ArchivoDanado as e:
        return f"Codex: {e}"
    antes, actual, despues = _partir_codex(texto)
    deseado = _bloque_codex()
    if actual.strip() == deseado.strip():
        return "Codex: Neutron al día"
    if actual:
        try:
            previo = tomllib.loads(actual).get("mcp_servers", {}).get("neutron", {}).get("command")
        except ValueError:
            previo = None
        if _dev_respeta(previo, forzar_dev):
            return "Codex: lo atiende la app instalada; Dev no lo cambia"
    if antes and not antes.endswith("\n\n"):
        antes = antes.rstrip("\n") + "\n\n"
    nuevo = antes + deseado + ("\n" + despues.lstrip("\n") if despues.strip() else "")
    escritura_segura.escribir(CONFIG_CODEX, nuevo, validar=tomllib.loads, respaldo=respaldo)
    return "Codex: Neutron registrado (ábrelo de nuevo para que lo tome)"


def conexiones() -> dict:
    """Para «Primeros pasos»: qué IA está instalada y cuál ya ve a Neutron, y cómo conectar otra a mano.
    Solo lee; no muestra nada de las configuraciones salvo si Neutron está en ellas."""
    def _json(ruta: Path) -> dict:
        try:
            return json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    claude = _json(CONFIG_CLAUDE) if CONFIG_CLAUDE.exists() else {}
    opencode = _json(CONFIG_OPENCODE) if CONFIG_OPENCODE.exists() else {}
    try:
        codex = CONFIG_CODEX.read_text(encoding="utf-8") if CONFIG_CODEX.exists() else ""
    except OSError:
        codex = ""
    comando, *args = comando_mcp()
    return {
        "claude": {"instalada": CONFIG_CLAUDE.exists() or CLAUDE.is_dir(),
                   "conectada": "orq-puente" in claude.get("mcpServers", {})},
        "opencode": {"instalada": CONFIG_OPENCODE.parent.is_dir(), "conectada": "neutron" in opencode.get("mcp", {})},
        "codex": {"instalada": CONFIG_CODEX.parent.is_dir(), "conectada": CABECERA_CODEX in codex},
        "comando": comando, "args": args,
    }


def todo(forzar_dev: bool = False) -> list[str]:
    """Las cuatro cosas; lo que falle se dice y el arranque sigue."""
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
    try:
        lineas.append(registrar_en_codex(forzar_dev))
    except Exception as e:
        lineas.append(f"No se pudo conectar con Codex: {e}")
    return lineas
