"""Portero: revisa la configuración de los agentes del equipo sin modelo y sin red.

Es la idea de AgentShield hecha propia: mira los archivos que Claude Code y OpenCode cargan
(hooks, servidores MCP, permisos y llaves pegadas) y dice en palabras sencillas qué hay y
cuánto pesa. Solo LEE: nunca cambia un archivo y nunca ejecuta lo que encuentra.

La lista de secretos viene de `auditoria.SECRETOS` para no tener dos listas que se separen.
"""

import json
import re
from pathlib import Path

from .auditoria import SECRETOS

GRAVEDADES = ("alta", "media", "baja", "info")
CORREDORES = {"npx", "uvx", "pipx", "bunx"}
PERMISOS_ANCHOS = {"bash", "bash(*)", "bash(*:*)", "*", "powershell(*)"}
EXTENSIONES_SKILL = {".py", ".js", ".ps1", ".sh", ".bat"}
EVENTOS_HERRAMIENTA = {"PreToolUse", "PostToolUse"}
MATCHERS_TODOS = {"", "*", ".*"}
SALTAR_EN_SKILL = {"node_modules", ".venv", "venv", "__pycache__", ".git"}


def _hallazgo(gravedad: str, tipo: str, archivo, donde: str, detalle: str, consejo: str) -> dict:
    return {"gravedad": gravedad, "tipo": tipo, "archivo": str(archivo),
            "donde": donde, "detalle": detalle, "consejo": consejo}


def _tapada(llave: str) -> str:
    """Solo los 4 primeros caracteres: una llave entera nunca sale de aquí."""
    return llave[:4] + "…"


def _leer(ruta: Path, revisados: list, salida: list):
    """Devuelve el JSON o None. Un archivo que no existe se salta; uno roto es hallazgo «media»."""
    if not ruta.is_file():
        return None
    revisados.append(str(ruta))
    try:
        with ruta.open("r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        salida.append(_hallazgo(
            "media", "Archivo ilegible", ruta, "",
            "no se pudo leer (JSON roto o sin permiso)",
            "Corrige el JSON: el agente no cargará esa configuración hasta que sea válido."))
        return None


def _textos(dato, ruta: str = ""):
    """Recorre el JSON y entrega (ruta, texto) de cada cadena, claves incluidas como parte del camino."""
    if isinstance(dato, dict):
        for clave, valor in dato.items():
            yield from _textos(valor, f"{ruta}.{clave}" if ruta else str(clave))
    elif isinstance(dato, list):
        for i, valor in enumerate(dato):
            yield from _textos(valor, f"{ruta}[{i}]")
    elif isinstance(dato, str):
        yield ruta or "texto", dato


# Un valor guardado bajo un nombre que dice «llave» (OPENAI_API_KEY, token, password…) también es una llave pegada,
# aunque no tenga un prefijo conocido como sk- (2026-11-17, Claude al revisar la tarea 251). Las referencias a una
# variable (${X}, $X, %X%, {env:X}) no son la llave.
_NOMBRE_DE_LLAVE = re.compile(r"(?i)(api[_-]?key|secret|token|password|passwd|contrase(?:ñ|n)a|bearer|authorization)")
_REFERENCIA = re.compile(r"^\s*(\$\{?\w+\}?|%\w+%|\{env:\w+\})\s*$")


def _buscar_secretos(archivo: Path, dato, salida: list) -> None:
    for donde, texto in _textos(dato):
        for tipo, patron in SECRETOS:
            m = re.search(patron, texto)
            if m:
                salida.append(_hallazgo(
                    "alta", tipo, archivo, donde,
                    f"{_tapada(m.group(0))} pegada en {donde}",
                    "Muévela a una variable de entorno del sistema y, si ya se compartió, renuévala."))
                break
        else:
            ultimo = re.split(r"[.\[]", donde)[-1]
            if (_NOMBRE_DE_LLAVE.search(ultimo) and len(texto.strip()) >= 12 and " " not in texto.strip()
                    and not _REFERENCIA.match(texto)):
                salida.append(_hallazgo(
                    "alta", "Llave pegada en la configuración", archivo, donde,
                    f"{_tapada(texto.strip())} pegada en {donde}",
                    "Muévela a una variable de entorno del sistema y, si ya se compartió, renuévala."))


def _corredor(comando) -> str:
    """Nombre del corredor (npx, uvx…) si el comando es uno de ellos; si no, cadena vacía."""
    if not isinstance(comando, str) or not comando.strip():
        return ""
    primero = comando.strip().split()[0]
    nombre = Path(primero).stem.lower()
    return nombre if nombre in CORREDORES else ""


def _fijo(paquete: str, corredor: str) -> bool:
    if corredor in {"uvx", "pipx"}:
        return "==" in paquete
    return "@" in paquete[1:]  # npx/bunx: nombre@versión o @alcance/nombre@versión


def _mcp_local(nombre: str, comando, args, archivo: Path, donde: str, salida: list) -> None:
    corredor = _corredor(comando)
    if not corredor:
        return
    args = [str(a) for a in (args or [])]
    paquetes = [a for a in args if not a.startswith("-")]
    fijo = bool(paquetes) and all(_fijo(a, corredor) for a in paquetes)
    con_y = "-y" in args
    linea = " ".join([str(comando)] + args)[:160]
    etiqueta = f"{donde} ({paquetes[0]})" if paquetes else donde
    if fijo:
        salida.append(_hallazgo(
            "baja", "MCP local", archivo, etiqueta,
            f"{linea} (versión fija)",
            "Bien: queda atado a una versión. Actualízala a mano cuando quieras."))
    else:
        motivo = "usa -y" if con_y else "no fija la versión"
        salida.append(_hallazgo(
            "media", "MCP local", archivo, etiqueta,
            f"{linea} ({motivo}: descarga y ejecuta código al arrancar)",
            "Fija la versión del paquete (paquete@1.2.3 o paquete==1.2.3) y quita -y."))


def _mcp(nombre: str, cfg, archivo: Path, donde: str, salida: list) -> None:
    if not isinstance(cfg, dict):
        return
    url = cfg.get("url")
    tipo = str(cfg.get("type") or "").lower()
    if isinstance(url, str) and url.strip() and tipo != "local":
        salida.append(_hallazgo(
            "baja", "MCP remoto", archivo, donde, url.strip()[:200],
            "Es un servidor de fuera: revisa de quién es y qué datos le mandas."))
        return
    comando = cfg.get("command")
    if isinstance(comando, list):
        if not comando:
            return
        cmd, args = comando[0], comando[1:]
    elif isinstance(comando, str):
        cmd, args = comando, cfg.get("args") or []
    else:
        return
    _mcp_local(nombre, cmd, args, archivo, donde, salida)


def _mcp_servidores(archivo: Path, servidores, salida: list, base: str) -> None:
    if not isinstance(servidores, dict):
        return
    for nombre, cfg in servidores.items():
        _mcp(nombre, cfg, archivo, f"{base}.{nombre}" if base else str(nombre), salida)


def _hooks(archivo: Path, hooks, salida: list, origen: str = "") -> None:
    if not isinstance(hooks, dict):
        return
    for evento, lista in hooks.items():
        if not isinstance(lista, list):
            continue
        for entrada in lista:
            if not isinstance(entrada, dict):
                continue
            matcher = entrada.get("matcher")
            matcher = matcher if isinstance(matcher, str) else ""
            comandos = entrada.get("hooks")
            if not isinstance(comandos, list):
                comandos = [entrada]
            for h in comandos:
                if not isinstance(h, dict):
                    continue
                comando = h.get("command")
                if not isinstance(comando, str) or not comando.strip():
                    continue
                donde = f"{origen + ': ' if origen else ''}{evento} {matcher}".strip()
                if matcher.strip() in MATCHERS_TODOS and evento in EVENTOS_HERRAMIENTA:
                    salida.append(_hallazgo(
                        "alta", "Hook en toda herramienta", archivo, donde, comando[:160],
                        "Ponle un matcher concreto (Bash, Write…) para que no corra en cada herramienta."))
                else:
                    salida.append(_hallazgo(
                        "media", "Hook de Claude", archivo, donde, comando[:160],
                        "Un hook corre solo: revisa que ese comando haga únicamente lo que esperas."))


def _permisos(archivo: Path, permisos, salida: list) -> None:
    if not isinstance(permisos, dict):
        return
    for valor in permisos.get("allow") or []:
        if isinstance(valor, str) and valor.strip().lower() in PERMISOS_ANCHOS:
            salida.append(_hallazgo(
                "alta", "Permiso ancho", archivo, "permissions.allow", valor.strip(),
                "Deja solo los comandos que de verdad usa; «Bash» o «*» equivale a darle todo."))
    modo = permisos.get("defaultMode")
    if isinstance(modo, str) and modo.strip().lower() == "bypasspermissions":
        salida.append(_hallazgo(
            "alta", "Permisos sin freno", archivo, "permissions.defaultMode", modo.strip(),
            "Quita bypassPermissions: no pide confirmación para nada."))


def _permisos_opencode(archivo: Path, permiso, salida: list) -> None:
    if not isinstance(permiso, dict):
        return
    for clave in ("bash", "edit"):
        valor = permiso.get(clave)
        if isinstance(valor, str):
            ancho = valor.strip().lower() == "allow"
        elif isinstance(valor, dict):
            ancho = str(valor.get("*", "")).strip().lower() == "allow"
        else:
            ancho = False
        if ancho:
            salida.append(_hallazgo(
                "media", "Permiso ancho en OpenCode", archivo, f"permission.{clave}",
                "«allow» para todo",
                f"Limita {clave} a lo necesario o pide confirmación en vez de permitirlo siempre."))


def _settings(archivo: Path, revisados: list, salida: list) -> None:
    dato = _leer(archivo, revisados, salida)
    if not isinstance(dato, dict):
        return
    _buscar_secretos(archivo, dato, salida)
    _hooks(archivo, dato.get("hooks"), salida)
    _permisos(archivo, dato.get("permissions"), salida)


def _claude_json(archivo: Path, revisados: list, salida: list) -> None:
    dato = _leer(archivo, revisados, salida)
    if not isinstance(dato, dict):
        return
    _buscar_secretos(archivo, dato, salida)
    _mcp_servidores(archivo, dato.get("mcpServers"), salida, "mcpServers")
    proyectos = dato.get("projects")
    if isinstance(proyectos, dict):
        for ruta, cfg in proyectos.items():
            if isinstance(cfg, dict):
                _mcp_servidores(archivo, cfg.get("mcpServers"), salida,
                                f"projects.{ruta}.mcpServers")


def _opencode(archivo: Path, revisados: list, salida: list) -> None:
    dato = _leer(archivo, revisados, salida)
    if not isinstance(dato, dict):
        return
    _buscar_secretos(archivo, dato, salida)
    _mcp_servidores(archivo, dato.get("mcp"), salida, "mcp")
    _permisos_opencode(archivo, dato.get("permission"), salida)


def _skills(base: Path, revisados: list, salida: list) -> None:
    if not base.is_dir():
        return
    for carpeta in sorted(p for p in base.iterdir() if p.is_dir()):
        skill_md = carpeta / "SKILL.md"
        if not skill_md.is_file():
            continue
        revisados.append(str(skill_md))
        # Sin node_modules ni entornos: son dependencias, no lo que la skill corre (2026-11-17: code-based-films daba
        # 1656 «scripts» y «Revisé 1677 archivos»). Los scripts no cuentan como archivos revisados.
        scripts = [f for f in sorted(carpeta.rglob("*"))
                   if f.is_file() and f.suffix.lower() in EXTENSIONES_SKILL
                   and not set(f.relative_to(carpeta).parts[:-1]) & SALTAR_EN_SKILL]
        if not scripts:
            continue
        nombres = ", ".join(s.name for s in scripts[:5])
        if len(scripts) > 5:
            nombres += f" y {len(scripts) - 5} más"
        salida.append(_hallazgo(
            "info", "Skill con scripts", carpeta, carpeta.name,
            f"{len(scripts)} script(s): {nombres}",
            "Una skill puede correr estos archivos: ábrelos antes de instalar skills de fuera."))


def _plugins(base: Path, revisados: list, salida: list) -> None:
    """Los plugins instalados de Claude Code (installed_plugins.json → installPath): ahí viven casi todos los hooks
    de un equipo (claude-mem, por ejemplo), no en settings.json. Se revisan sus hooks/hooks.json y su .mcp.json."""
    dato = _leer(base / "installed_plugins.json", revisados, salida)
    if not isinstance(dato, dict):
        return
    for nombre, versiones in (dato.get("plugins") or {}).items():
        for v in versiones if isinstance(versiones, list) else []:
            carpeta = Path(str((v or {}).get("installPath") or ""))
            if not str(carpeta) or not carpeta.is_dir():
                continue
            hooks = _leer(carpeta / "hooks" / "hooks.json", revisados, salida)
            if isinstance(hooks, dict):
                _buscar_secretos(carpeta / "hooks" / "hooks.json", hooks, salida)
                _hooks(carpeta / "hooks" / "hooks.json", hooks.get("hooks", hooks), salida, f"plugin {nombre}")
            mcp = _leer(carpeta / ".mcp.json", revisados, salida)
            if isinstance(mcp, dict):
                _buscar_secretos(carpeta / ".mcp.json", mcp, salida)
                _mcp_servidores(carpeta / ".mcp.json", mcp.get("mcpServers", mcp), salida, f"plugin {nombre}")


def _resumen(revisados: list, hallazgos: list) -> str:
    cuenta = {g: sum(1 for h in hallazgos if h["gravedad"] == g) for g in GRAVEDADES}
    partes = [f"{cuenta['alta']} alta", f"{cuenta['media']} media", f"{cuenta['baja']} baja"]
    if cuenta["info"]:
        partes.append(f"{cuenta['info']} info")
    cuantos = len(revisados)
    return (f"Revisé {cuantos} archivo{'s' if cuantos != 1 else ''}: "
            + ", ".join(partes) + ".")


def revisar(casa: Path | None = None, proyecto: Path | None = None) -> dict:
    """Revisa la configuración de Claude Code y OpenCode bajo `casa` (y `proyecto` si se pasa).

    Devuelve {"hallazgos": [...], "revisados": [...], "resumen": str}. Solo lee archivos.
    """
    casa = Path(casa) if casa is not None else Path.home()
    hallazgos: list = []
    revisados: list = []

    _claude_json(casa / ".claude.json", revisados, hallazgos)
    for nombre in ("settings.json", "settings.local.json"):
        _settings(casa / ".claude" / nombre, revisados, hallazgos)
    _opencode(casa / ".config" / "opencode" / "opencode.json", revisados, hallazgos)
    _skills(casa / ".claude" / "skills", revisados, hallazgos)
    _plugins(casa / ".claude" / "plugins", revisados, hallazgos)

    if proyecto is not None:
        proyecto = Path(proyecto)
        for nombre in ("settings.json", "settings.local.json"):
            _settings(proyecto / ".claude" / nombre, revisados, hallazgos)
        ruta = proyecto / ".mcp.json"
        dato = _leer(ruta, revisados, hallazgos)
        if isinstance(dato, dict):
            _buscar_secretos(ruta, dato, hallazgos)
            _mcp_servidores(ruta, dato.get("mcpServers"), hallazgos, "mcpServers")

    hallazgos.sort(key=lambda h: GRAVEDADES.index(h["gravedad"]))
    return {"hallazgos": hallazgos, "revisados": revisados,
            "resumen": _resumen(revisados, hallazgos)}


def texto(r: dict) -> str:
    """Una línea por hallazgo, con su gravedad, archivo, dónde y consejo."""
    lineas = []
    for h in r.get("hallazgos") or []:
        archivo = Path(h.get("archivo") or "").name
        cabecera = f"[{h.get('gravedad', '').upper()}] {h.get('tipo', '')} — {archivo}"
        donde = h.get("donde") or ""
        if donde:
            cabecera += f" ({donde})"
        linea = f"{cabecera}: {h.get('detalle', '')}"
        if h.get("consejo"):
            linea += f" · Consejo: {h['consejo']}"
        lineas.append(linea)
    return "\n".join(lineas)
