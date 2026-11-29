"""Cliente de `opencode serve` (escrito contra puente/OPENCODE_API.md) y su supervisor.

El supervisor lo arranca si no responde, cierra uno colgado (solo si es OpenCode
y lleva rato sin responder), busca otro puerto si el suyo lo ocupa otro
programa, evita arranques duplicados entre procesos de Neutron y deja el
motivo de cada fallo en datos/opencode.estado.json para el panel.
"""

import json
import os
import shutil
import subprocess
import time
from pathlib import Path

import httpx
import psutil

from .config import CONFIG, DATOS, RAIZ, dentro_de_tarea
from . import procesos

DIFF_MAX = 20000
LOG = DATOS / "opencode.log"
ESTADO = DATOS / "opencode.estado.json"
PUERTO = DATOS / "opencode.puerto"     # el puerto en uso, si no es el de la configuración
CANDADO = DATOS / "opencode.arrancando"
LOG_PROPIO = Path.home() / ".local" / "share" / "opencode" / "log"


def puerto_base() -> int:
    return int(CONFIG["opencode"]["url"].rsplit(":", 1)[-1])


def puerto() -> int:
    try:
        return int(PUERTO.read_text())
    except (OSError, ValueError):
        return puerto_base()


def url() -> str:
    return f"http://127.0.0.1:{puerto()}"


def _cliente(base: str = "") -> httpx.Client:
    return httpx.Client(base_url=base or url(), timeout=60,
                        auth=(CONFIG["opencode"]["usuario"], os.environ.get("OPENCODE_SERVER_PASSWORD", "")))


def _sondear(p: int | None = None) -> str:
    """'ok', 'otra_clave' (responde, pero es un OpenCode ajeno o sin nuestra contraseña) o 'no'."""
    try:
        with _cliente(f"http://127.0.0.1:{p}" if p else "") as c:
            codigo = c.get("/doc", timeout=3).status_code
    except httpx.HTTPError:
        return "no"
    return "ok" if codigo == 200 else "otra_clave" if codigo == 401 else "no"


def disponible() -> bool:
    return _sondear() == "ok"


def separar_modelo(modelo: str) -> dict:
    """'nvidia/z-ai/glm-5.3' -> proveedor 'nvidia', modelo 'z-ai/glm-5.3'."""
    proveedor, _, nombre = modelo.partition("/")
    return {"providerID": proveedor, "modelID": nombre}


def comando_corriendo(partes) -> bool:
    """¿Hay una herramienta en marcha? Un comando largo (la suite de pruebas tarda 5 min) no es silencio del
    modelo: la tarea 145 terminó bien y se cortó con «no dio ninguna señal» justo al acabar sus pruebas.
    Un comando colgado lo sigue parando el tiempo máximo de la tarea."""
    return any((p.get("state") or {}).get("status") == "running" for p in partes)


def _paso_abierto(mensajes) -> dict | None:
    return next((m for m in reversed(mensajes)
                 if m.get("type") == "assistant" and m.get("time") and not m["time"].get("completed")
                 and m.get("content")), None)


def _motivo_silencio(mensajes, sin_avance_s: int, paso_max_s: int,
                     ultimo_avance: float, ahora: float) -> str | None:
    """Un paso abierto es vida: las tareas 185/186 pensaron 62/305 s y fueron cortadas como mudas."""
    abierto = _paso_abierto(mensajes)
    if abierto is not None:
        creado = abierto["time"].get("created")
        if paso_max_s and creado is not None:
            edad = ahora - creado / 1000
            if edad > paso_max_s:
                return f"un solo paso lleva {int(edad)} s abierto"
        return None
    if sin_avance_s and ahora - ultimo_avance > sin_avance_s:
        return f"el modelo no dio ninguna señal en {sin_avance_s} s"
    return None


def describir_parte(p: dict) -> str | None:
    """Una línea legible para la bitácora a partir de una parte 'tool' (v1: tool/filePath;
    v2: name/path, y la consola se llama 'shell')."""
    if p.get("type") != "tool":
        return None
    estado = p.get("state") or {}
    st, herramienta = estado.get("status"), p.get("tool") or p.get("name")
    entrada = estado.get("input") or {}
    archivo = os.path.basename(str(entrada.get("filePath") or entrada.get("path") or "")) or estado.get("title") or ""
    if herramienta in ("bash", "shell"):
        cmd = str(entrada.get("command", ""))[:90]
        return {"running": f"corriendo: {cmd}", "completed": f"terminó: {cmd}",
                "error": f"falló: {cmd}"}.get(st)
    if st == "error":
        return f"error en {herramienta} {archivo}".strip()
    if st != "completed":
        return None
    verbos = {"read": "leyó", "edit": "editó", "write": "escribió", "glob": "buscó archivos",
              "grep": "buscó texto", "list": "listó", "todowrite": "actualizó su lista"}
    return f"{verbos.get(herramienta, herramienta)} {archivo}".strip()


def _ruta_de_parte(p: dict) -> str:
    """La ruta que toca una parte 'tool' (v1: filePath; v2: path), o '' si no toca ninguna."""
    entrada = ((p.get("state") or {}).get("input")) or {}
    return str(entrada.get("filePath") or entrada.get("path") or "")


# Herramientas que cambian archivos: solo estas gastan el tope de archivos (#45).
# Leer no gasta tope: las lecturas ya las paga el presupuesto de tokens.
HERRAMIENTAS_QUE_EDITAN = {"edit", "write", "patch", "multiedit", "apply_patch"}


def _nombre_herramienta(p: dict) -> str:
    return str(p.get("tool") or p.get("name") or "").lower()


def contar(mensajes, v2: bool) -> dict:
    """Contadores de una lista de mensajes para el presupuesto de la tarea.
    tokens_entrada suma input y cache leída (tokens_cache, la parte de caché); turnos
    cuenta los mensajes del asistente y turnos_sin_editar los que no cambiaron nada;
    archivos son las rutas distintas que tocaron las herramientas; editados, solo las
    que cambió (las que cuentan contra max_archivos)."""
    entrada = salida = cache = 0
    turnos = sin_editar = racha = 0
    archivos = set()
    editados = set()
    for m in mensajes:
        if v2:
            if m.get("type") != "assistant":
                continue
            tokens = m.get("tokens") or {}
            leido_cache = (tokens.get("cache") or {}).get("read", 0)
            entrada += tokens.get("input", 0) + leido_cache
            cache += leido_cache
            salida += tokens.get("output", 0)
            turnos += 1
            edito = False
            for p in m.get("content") or []:
                if p.get("type") == "tool":
                    archivos.add(_ruta_de_parte(p))
                    if _nombre_herramienta(p) in HERRAMIENTAS_QUE_EDITAN:
                        editados.add(_ruta_de_parte(p))
                        edito = True
            sin_editar += not edito
            racha = 0 if edito else racha + 1
        else:
            info = m.get("info") or {}
            if info.get("role") != "assistant":
                continue
            tokens = info.get("tokens") or {}
            leido_cache = (tokens.get("cache") or {}).get("read", 0)
            entrada += tokens.get("input", 0) + leido_cache
            cache += leido_cache
            salida += tokens.get("output", 0)
            turnos += 1
            edito = False
            for p in m.get("parts") or []:
                if p.get("type") == "tool":
                    archivos.add(_ruta_de_parte(p))
                    if _nombre_herramienta(p) in HERRAMIENTAS_QUE_EDITAN:
                        editados.add(_ruta_de_parte(p))
                        edito = True
            sin_editar += not edito
            racha = 0 if edito else racha + 1
    archivos.discard("")
    editados.discard("")
    # Abrir el mapa es lo que se quiere que haga: no le gasta el tope de archivos.
    archivos = {a for a in archivos if ".neutron/" not in a.replace(chr(92), "/")}
    return {"tokens_entrada": entrada, "tokens_cache": cache, "tokens_salida": salida,
            "turnos": turnos, "turnos_sin_editar": sin_editar, "racha_sin_editar": racha,
            "archivos": sorted(archivos), "editados": sorted(editados)}


def tokens_que_cuentan(c: dict) -> int:
    """Lectura a demanda (2026-11-04): lo que ya está en caché se reenvía en cada turno, pero cuesta
    una fracción (opencode.peso_cache, 0,1 por defecto). Así leer un archivo grande una vez y seguir
    trabajando no agota el presupuesto (la tarea 214 se cortó con el trabajo hecho por 500 k «leídos»)."""
    peso = CONFIG.get("opencode", {}).get("peso_cache", 0.1)
    cache = c.get("tokens_cache", 0)
    return round(c["tokens_entrada"] - cache + cache * peso)


def _motivo_exceso(c: dict, presupuesto_tokens: int, max_turnos: int, max_archivos: int) -> str | None:
    """El motivo en español si un contador se pasó de su límite; None si todos están en regla
    (o si el límite es 0, que equivale a sin límite)."""
    if presupuesto_tokens and tokens_que_cuentan(c) > presupuesto_tokens:
        return (f"se pasó del presupuesto de {presupuesto_tokens:,} tokens "
                f"({tokens_que_cuentan(c):,} contando la caché a su precio; {c['tokens_entrada']:,} leídos)")
    # Turnos: solo cuentan los SEGUIDOS sin cambiar nada (dar vueltas sin avanzar). Editar no se castiga
    # (213 se cortó a los 15 turnos haciendo ediciones pequeñas) y leer entre ediciones tampoco: un
    # directorio lee mucho y escribe por partes (221 y 223 se cortaron por contar el total, 2026-11-04).
    turnos = c.get("racha_sin_editar", c.get("turnos_sin_editar", c["turnos"]))
    if max_turnos and turnos > max_turnos:
        return f"se pasó del máximo de {max_turnos} turnos seguidos sin cambiar nada (lleva {turnos})"
    editados = c.get("editados", c["archivos"])
    if max_archivos and len(editados) > max_archivos:
        return f"se pasó del máximo de {max_archivos} archivos editados (cambió {len(editados)})"
    return None


def git(directorio: str, *args: str) -> str:
    r = procesos.correr(["git", "-C", directorio, *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return r.stdout


def cambios(directorio: str) -> dict:
    lineas = [l for l in git(directorio, "status", "--porcelain", "--untracked-files=all").splitlines() if l]
    archivos = [l[3:] for l in lineas]
    diff = git(directorio, "diff")
    for a in (l[3:] for l in lineas if l.startswith("??")):  # los archivos nuevos no salen en git diff
        diff += git(directorio, "diff", "--no-index", "--", os.devnull, a)
    return {"archivos": archivos, "stat": git(directorio, "diff", "--stat").strip(),
            "diff": diff[:DIFF_MAX] + (f"\n… diff truncado ({len(diff)} caracteres)" if len(diff) > DIFF_MAX else "")}


SOLO_LECTURA = {"write": False, "edit": False, "patch": False, "bash": False}  # pedidos de información

# Lo que ningún agente debe leer: va en cada sesión de OpenCode 2. Es un freno, no un muro: la consola
# corre con tu usuario y un comando ingenioso podría saltarse los patrones (medido con archivos canario,
# 2026-11-01: sin esto, «type» con ruta absoluta leía el .env de arriba y la lectura salía de la carpeta).
_SECRETOS = ("*.env", "*.env.*", "*auth.json*", "*opencode.db*", "*.ssh*", "*.claude.json*")
REGLAS_SECRETOS = [{"action": "external_directory", "resource": "*", "effect": "deny"},
                   *({"action": a, "resource": r, "effect": "deny"} for a in ("read", "edit", "shell", "grep", "glob")
                     for r in _SECRETOS),
                   {"action": "shell", "resource": "*.env*", "effect": "deny"}]

_V2: dict[str, bool] = {}  # url -> si ese servidor habla la API de OpenCode 2


def api_v2() -> bool:
    """OpenCode 2 (la app de escritorio, 2.x) cambió la API: /api/session, /prompt, /interrupt…
    Los modelos gratis de OpenCode solo responden en la 2 (medido el 2026-10-24: 1.19.4 de npm
    se queda mudo; 2.1.4 contesta en 10 s)."""
    base = url()
    if base not in _V2:
        try:
            with _cliente() as c:
                _V2[base] = c.get("/api/session/active", timeout=5).status_code == 200
        except httpx.HTTPError:
            return False  # sin respuesta: no se anota, se vuelve a preguntar la próxima vez
    return _V2[base]


def hay_v2() -> bool:
    """Sin preguntarle al servidor: lo que ya se sabe de él, o si el ejecutable es el de la app 2."""
    return _V2.get(url(), "opencode-cli" in os.path.basename(ejecutable() or "").lower())


def ejecutar(directorio: str, especificacion: str, modelo: str, tiempo_max_s: int,
             al_evento=lambda texto: None, al_crear_sesion=lambda sid: None, sin_avance_s: int = 0,
             herramientas: dict | None = None, presupuesto_tokens: int = 0,
             max_turnos: int = 0, max_archivos: int = 0, paso_max_s: int = 900) -> dict:
    """Crea la sesión, manda la especificación y la sigue hasta que termine o
    venza el tiempo. Con sin_avance_s, corta antes si el modelo no da ninguna
    señal en ese tiempo (medido el 2026-10-23: el modelo gratis se quedó 300 s
    mudo y luego DeepSeek de pago lo resolvió en 24 s). Devuelve el resumen del
    ejecutor, tokens y los cambios reales. Con presupuesto_tokens, max_turnos y
    max_archivos (0 = sin límite) corta también si la tarea se pasa del tope de
    lectura, de turnos o de archivos tocados. paso_max_s limita cada paso abierto
    (0 = sin techo)."""
    if api_v2():
        return _ejecutar_v2(directorio, especificacion, modelo, tiempo_max_s, al_evento,
                            al_crear_sesion, sin_avance_s, herramientas, presupuesto_tokens,
                            max_turnos, max_archivos, paso_max_s)
    q = {"directory": directorio}
    with _cliente() as c:
        sid = c.post("/session", params=q, json={"title": especificacion.splitlines()[0][:80]}).json()["id"]
        al_crear_sesion(sid)
        cuerpo = {"model": separar_modelo(modelo), "parts": [{"type": "text", "text": especificacion}]}
        if herramientas:
            cuerpo["tools"] = herramientas
        r = c.post(f"/session/{sid}/prompt_async", params=q, json=cuerpo)
        r.raise_for_status()
        vistos, inicio, abortada, mensajes = set(), time.time(), False, []
        avance, ultimo_avance, motivo = 0, time.time(), None
        presupuesto_agotado = False
        while True:
            time.sleep(2)
            mensajes = c.get(f"/session/{sid}/message", params=q).json()
            for m in mensajes:
                for p in m.get("parts", []):
                    linea = describir_parte(p)
                    clave = (p.get("id"), (p.get("state") or {}).get("status"))
                    if linea and clave not in vistos:
                        vistos.add(clave)
                        al_evento(linea)
            # Cualquier parte nueva o texto que crece cuenta como señal de vida.
            ahora = sum(len(m.get("parts", [])) + sum(len(p.get("text") or "") for p in m.get("parts", []))
                        for m in mensajes if m["info"].get("role") == "assistant")
            normalizados = [{"type": "assistant", "time": m["info"].get("time"),
                             "content": m.get("parts")}
                            for m in mensajes if m["info"].get("role") == "assistant"]
            if (ahora != avance or comando_corriendo(p for m in mensajes for p in m.get("parts", []))
                    or _paso_abierto(normalizados)):
                avance, ultimo_avance = ahora, time.time()
            ocupada = sid in c.get("/session/status", params=q).json()
            if not ocupada and time.time() - inicio > 4:
                break
            tope = _motivo_exceso(contar(mensajes, False), presupuesto_tokens, max_turnos, max_archivos)
            if tope:
                motivo, presupuesto_agotado = tope, True
            elif time.time() - inicio > tiempo_max_s:
                motivo = f"se pasó del tiempo máximo de {tiempo_max_s} s"
            else:
                motivo = _motivo_silencio(normalizados, sin_avance_s, paso_max_s,
                                          ultimo_avance, time.time())
            if motivo:
                c.post(f"/session/{sid}/abort", params=q)
                al_evento(f"abortada: {motivo}")
                abortada = True
                break
    asistente = [m for m in mensajes if m["info"].get("role") == "assistant"]
    texto = [p.get("text", "") for p in (asistente[-1]["parts"] if asistente else []) if p.get("type") == "text"]
    error = next((m["info"]["error"] for m in reversed(asistente) if m["info"].get("error")), None)
    tokens = lambda campo: sum((m["info"].get("tokens") or {}).get(campo, 0) for m in asistente)
    return {
        "sesion": sid, "abortada": abortada, "motivo_aborto": motivo, "error": error,
        "presupuesto_agotado": presupuesto_agotado, "contadores": contar(mensajes, False),
        "segundos": round(time.time() - inicio),
        "resumen_ejecutor": "\n".join(texto).strip(),
        "tokens_entrada": tokens("input") + sum((m["info"].get("tokens") or {}).get("cache", {}).get("read", 0) for m in asistente),
        "tokens_salida": tokens("output"),
        "costo_usd": round(sum(m["info"].get("cost") or 0 for m in asistente), 4),
        **(cambios(directorio) if not herramientas else {"archivos": [], "stat": "", "diff": ""}),
    }


def es_secreto(ruta: str) -> bool:
    """¿Es un archivo de llaves? Un .env o .env.algo, salvo el .env.ejemplo, que no tiene nada."""
    nombre = os.path.basename(str(ruta).replace(chr(92), "/")).lower()
    return (nombre == ".env" or nombre.startswith(".env.") or nombre.endswith(".env")) and nombre != ".env.ejemplo"


def _permiso_v2(pedido: dict, directorio: str) -> str:
    """OpenCode 2 pide permiso para salir de la carpeta y cosas así: dentro del worktree se
    concede esa vez; fuera de él, se niega (la IA trabaja solo en su copia)."""
    raiz = os.path.normcase(os.path.abspath(directorio))
    for r in pedido.get("resources") or []:
        if es_secreto(r):
            return "reject"
        ruta = os.path.normcase(os.path.abspath(r))
        if os.path.isabs(r) and ruta != raiz and not ruta.startswith(raiz + os.sep):
            return "reject"
    return "reject" if "external" in str(pedido.get("action", "")) else "once"


def _ejecutar_v2(directorio, especificacion, modelo, tiempo_max_s, al_evento, al_crear_sesion,
                 sin_avance_s, herramientas, presupuesto_tokens=0, max_turnos=0, max_archivos=0,
                 paso_max_s=900) -> dict:
    """Lo mismo que ejecutar() con la API de OpenCode 2 (puente/OPENCODE2_openapi.json):
    la sesión lleva modelo, carpeta y permisos; los mensajes vienen del más nuevo al más viejo
    y el texto y las herramientas van en 'content'."""
    prov, _, mid = modelo.partition("/")
    cuerpo = {"title": especificacion.splitlines()[0][:80], "model": {"id": mid, "providerID": prov},
              "location": {"directory": directorio}}
    cuerpo["permissions"] = list(REGLAS_SECRETOS)
    if herramientas:  # solo lectura: en la 2 se niega por permiso (la consola se llama 'shell')
        cuerpo["permissions"] += [{"action": a, "resource": "*", "effect": "deny"}
                                  for a in [*(k for k, v in herramientas.items() if not v), "shell"]]
    with _cliente() as c:
        r = c.post("/api/session", json=cuerpo)
        r.raise_for_status()
        sid = r.json()["data"]["id"]
        al_crear_sesion(sid)
        c.post(f"/api/session/{sid}/prompt", json={"text": especificacion}).raise_for_status()
        vistos, inicio, abortada, mensajes = set(), time.time(), False, []
        avance, ultimo_avance, motivo = 0, time.time(), None
        presupuesto_agotado = False
        while True:
            time.sleep(2)
            mensajes = list(reversed(c.get(f"/api/session/{sid}/message").json().get("data", [])))
            asistente = [m for m in mensajes if m.get("type") == "assistant"]
            for m in asistente:
                for i, p in enumerate(m.get("content") or []):
                    linea = describir_parte(p)
                    clave = (m.get("id"), p.get("id") or i, (p.get("state") or {}).get("status"))
                    if linea and clave not in vistos:
                        vistos.add(clave)
                        al_evento(linea)
            ahora = sum(len(m.get("content") or []) + sum(len(p.get("text") or "") for p in m.get("content") or [])
                        for m in asistente)
            if (ahora != avance or comando_corriendo(p for m in asistente for p in m.get("content") or [])
                    or _paso_abierto(asistente)):
                avance, ultimo_avance = ahora, time.time()
            for pedido in c.get(f"/api/session/{sid}/permission").json().get("data", []):
                decision = _permiso_v2(pedido, directorio)
                c.post(f"/api/session/{sid}/permission/{pedido['id']}/reply", json={"decision": decision})
                al_evento(f"{'permitió' if decision == 'once' else 'negó'} {pedido.get('action')} "
                          f"{' '.join(pedido.get('resources') or [])[:90]}")
                ultimo_avance = time.time()
            ocupada = sid in (c.get("/api/session/active").json().get("data") or {})
            if not ocupada and time.time() - inicio > 4:
                break
            tope = _motivo_exceso(contar(mensajes, True), presupuesto_tokens, max_turnos, max_archivos)
            if tope:
                motivo, presupuesto_agotado = tope, True
            elif time.time() - inicio > tiempo_max_s:
                motivo = f"se pasó del tiempo máximo de {tiempo_max_s} s"
            else:
                motivo = _motivo_silencio(asistente, sin_avance_s, paso_max_s,
                                          ultimo_avance, time.time())
            if motivo:
                c.post(f"/api/session/{sid}/interrupt")
                al_evento(f"abortada: {motivo}")
                abortada = True
                break
    asistente = [m for m in mensajes if m.get("type") == "assistant"]
    texto = [p.get("text", "") for p in (asistente[-1].get("content") or [] if asistente else [])
             if p.get("type") == "text"]
    error = next((m["error"] for m in reversed(mensajes) if m.get("type") in ("assistant", "idle")
                  and m.get("error")), None)
    if not error and mensajes and mensajes[-1].get("type") == "idle" and mensajes[-1].get("outcome") not in (None, "succeeded"):
        error = f"OpenCode terminó con «{mensajes[-1]['outcome']}»"
    tokens = lambda campo: sum((m.get("tokens") or {}).get(campo, 0) for m in asistente)
    return {
        "sesion": sid, "abortada": abortada, "motivo_aborto": motivo,
        "error": error if isinstance(error, (str, type(None))) else json.dumps(error, ensure_ascii=False)[:500],
        "presupuesto_agotado": presupuesto_agotado, "contadores": contar(mensajes, True),
        "segundos": round(time.time() - inicio),
        "resumen_ejecutor": "\n".join(texto).strip(),
        "tokens_entrada": tokens("input") + sum((m.get("tokens") or {}).get("cache", {}).get("read", 0) for m in asistente),
        "tokens_salida": tokens("output"),
        "costo_usd": round(sum(m.get("cost") or 0 for m in asistente), 4),
        **(cambios(directorio) if not herramientas else {"archivos": [], "stat": "", "diff": ""}),
    }


def abortar(sesion: str, directorio: str) -> bool:
    with _cliente() as c:
        if api_v2():
            return c.post(f"/api/session/{sesion}/interrupt").status_code in (200, 204)
        return c.post(f"/session/{sesion}/abort", params={"directory": directorio}).status_code == 200


def _version(carpeta: Path) -> tuple:
    """'2.1.4-x64' -> (2, 1, 4) para quedarse con la más nueva."""
    numeros = carpeta.name.split("-")[0].split(".")
    return tuple(int(n) if n.isdigit() else 0 for n in numeros)


def ejecutable() -> str | None:
    """El de la configuración (opencode.ejecutable, p. ej. una versión .exe); si no, el CLI de la
    app de escritorio de OpenCode (la 2, la única con la que responden los modelos gratis; npm
    sigue en la 1); si no, el de npm aunque el PATH de esta ventana sea de antes de instalarlo."""
    propio = CONFIG["opencode"].get("ejecutable")
    if propio and Path(propio).is_file():
        return str(propio)
    app = Path(os.environ.get("APPDATA", "")) / "ai.opencode.desktop" / "cli"
    clis = [d / "opencode-cli.exe" for d in app.glob("*") if (d / "opencode-cli.exe").is_file()] if app.is_dir() else []
    if clis:
        return str(max(clis, key=lambda f: _version(f.parent)))
    # Recién instalada, la app aún no copió su CLI a %APPDATA% (lo hace al abrirse): viene en su
    # instalación (2.1.4, 2026-10-26, equipo de la oficina; antes el Doctor decía «falta OpenCode 2»).
    instalado = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "@opencodedesktop" / "resources" / "opencode-cli.exe"
    if instalado.is_file():
        return str(instalado)
    npm = Path(os.environ.get("APPDATA", "")) / "npm"
    # Detrás del atajo opencode.cmd de npm está el .exe real: lanzarlo directo. Por el .cmd, un
    # Ctrl+C preguntaba «¿Desea terminar el trabajo por lotes?» y lo tumbaba (2026-10-23).
    real = npm / "node_modules" / "opencode-ai" / "bin" / "opencode.exe"
    if real.is_file():
        return str(real)
    hallado = shutil.which("opencode")
    if hallado and hallado.lower().endswith(".cmd"):
        junto = Path(hallado).parent / "node_modules" / "opencode-ai" / "bin" / "opencode.exe"
        if junto.is_file():
            return str(junto)
    return hallado or (str(npm / "opencode.cmd") if (npm / "opencode.cmd").exists() else None)


def ocupante(p: int) -> psutil.Process | None:
    """El proceso que escucha en el puerto, si hay uno. En la oficina (Windows 11 26300, psutil 7.2.2, medido el
    2026-11-05) un socket en escucha sale con estado NONE, no LISTEN: cuenta todo el que no tiene par remoto."""
    try:
        for c in psutil.net_connections(kind="tcp"):
            escucha = c.status == psutil.CONN_LISTEN or (c.status == psutil.CONN_NONE and not c.raddr)
            if c.laddr and c.laddr.port == p and escucha and c.pid:
                return psutil.Process(c.pid)
    except psutil.Error:
        pass
    return None


def _es_opencode(proc: psutil.Process) -> bool:
    try:
        linea = " ".join(proc.cmdline()).lower()
    except psutil.Error:
        return False
    return "opencode" in linea and "serve" in linea


def _matar_arbol(proc: psutil.Process) -> None:
    try:
        for hijo in proc.children(recursive=True):
            hijo.kill()
        proc.kill()
        proc.wait(5)
    except psutil.Error:
        pass


def _huella_config() -> str:
    import hashlib
    return hashlib.sha256(_config_opencode().read_bytes()).hexdigest()[:16]


def _config_opencode():
    """opencode/opencode.json, o su copia con las APIs que la persona agregó (puente/apis_extra.py)."""
    from . import apis_extra, broker
    try:
        return apis_extra.config_opencode(broker.puerto())
    except (OSError, ValueError):
        return RAIZ / "opencode" / "opencode.json"


def _anotar(ok: bool, motivo: str) -> None:
    try:
        previo = json.loads(ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previo = {}
    # «config»: la huella de opencode.json con la que arrancó el servidor que corre ahora.
    config = _huella_config() if motivo.startswith(("arrancó", "respondió")) else previo.get("config")
    ESTADO.write_text(json.dumps({"ok": ok, "motivo": motivo, "hora": time.strftime("%Y-%m-%d %H:%M:%S"),
                                  "puerto": puerto(), "ejecutable": ejecutable(), "config": config},
                                 ensure_ascii=False), encoding="utf-8")
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"--- {time.strftime('%H:%M:%S')} supervisor: {motivo}\n")


def _esperar(segundos: int) -> bool:
    for _ in range(segundos):
        if disponible():
            return True
        time.sleep(1)
    return disponible()


def _lanzar(exe: str, p: int) -> None:
    _V2.clear()  # el nuevo puede hablar otra versión de la API
    # SIN llaves: las APIs de pago se usan a través del broker de Neutron (puente/broker.py),
    # así un comando que escriba la IA dentro de OpenCode no tiene qué leer.
    env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in ("API_KEY", "SECRET", "TOKEN"))}
    env["OPENCODE_CONFIG"] = str(_config_opencode())
    env["NEUTRON_EJECUTOR"] = "1"  # lo que corra la IA no toca los servicios reales (config.dentro_de_tarea)
    # Sin el CLAUDE.md global del dueño ni sus skills de Claude: OpenCode los carga por defecto en cada
    # sesión y se pagan en cada turno (la tarea 91 cargó la skill ias-web y leyó plataformas.md). Las
    # instrucciones de la tarea son su especificación y el AGENTS.md del proyecto (docs de OpenCode, «Rules»).
    env["OPENCODE_DISABLE_CLAUDE_CODE_PROMPT"] = "1"
    env["OPENCODE_DISABLE_CLAUDE_CODE_SKILLS"] = "1"
    base = [exe] if exe.lower().endswith(".exe") else ["cmd", "/c", exe]
    comando = base + ["serve", "--port", str(p), "--hostname", "127.0.0.1"]
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} arranca {exe} en el puerto {p}\n")
        log.flush()
        # Desprendido de quien lo lanza: si se cierra la sesión de Claude o la ventana, sigue vivo.
        # Con consola oculta (CREATE_NO_WINDOW) en vez de sin consola (DETACHED_PROCESS): así sus
        # hijos (cada servidor MCP, cada `git` de sus herramientas) heredan esa consola invisible en
        # lugar de crear una ventana por comando. El 2026-10-28 el dueño reportó decenas de ventanas
        # de terminal al delegar una tarea, imposibles de usar.
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        args = dict(env=env, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=RAIZ)
        try:
            procesos.lanzar(comando, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **args)
        except OSError:  # el trabajo que nos contiene no deja salirse de él
            procesos.lanzar(comando, creationflags=flags, **args)


def iniciar_servidor(espera_s: int = 90) -> bool:
    """Deja `opencode serve` respondiendo (y el broker de llaves, por el que habla con las APIs de
    pago). La primera vez tarda: instala sus proveedores con npm."""
    from . import broker  # aquí y no arriba: broker importa gasto → registro, y opencode se importa antes
    if dentro_de_tarea():
        return disponible()  # una tarea no arranca, relanza ni cierra el OpenCode de verdad
    if not broker.asegurar():
        _anotar(False, "el broker de llaves no arrancó: mira datos\\broker.log")
    if disponible():
        # Sobrevive a cerrar Neutron: si opencode.json cambió desde que arrancó, relanzarlo para que lo tome.
        try:
            arranco_con = json.loads(ESTADO.read_text(encoding="utf-8")).get("config")
        except (OSError, ValueError):
            arranco_con = None
        proc = ocupante(puerto())
        if not (proc and _es_opencode(proc)):
            return True
        try:  # ¿corre otro OpenCode que el que toca? (p. ej. el 1 de npm y ya está la app 2)
            otro_exe = os.path.normcase(proc.exe()) != os.path.normcase(ejecutable() or proc.exe())
        except psutil.Error:
            otro_exe = False
        if arranco_con in (None, _huella_config()) and not otro_exe:
            return True
        _anotar(False, f"corre {proc.exe()} y toca {ejecutable()}: se relanza" if otro_exe else
                "opencode.json cambió desde que arrancó: se relanza para que lo tome")
        _matar_arbol(proc)
        _V2.clear()
    exe = ejecutable()
    if not exe:
        _anotar(False, "OpenCode no está instalado: corre scripts\\setup.ps1 (necesita Node.js) "
                       "o pon la ruta del .exe en config\\orquestador.yaml (opencode.ejecutable)")
        return False
    # Otro proceso de Neutron (el panel, el MCP) ya lo está arrancando: esperar, no lanzar otro.
    if CANDADO.exists() and time.time() - CANDADO.stat().st_mtime < espera_s:
        return _esperar(espera_s)
    CANDADO.write_text(str(os.getpid()))
    try:
        p = puerto_base()
        for _ in range(20):
            proc = ocupante(p)
            if proc is None:
                break
            sondeo = _sondear(p)
            if sondeo == "ok":  # el nuestro, en un puerto que no estaba anotado
                PUERTO.write_text(str(p))
                return True
            if _es_opencode(proc) and sondeo == "no":
                if time.time() - proc.create_time() < espera_s:  # todavía arrancando: darle tiempo
                    PUERTO.write_text(str(p))
                    if _esperar(espera_s):
                        _anotar(True, f"respondió en el puerto {p}")
                        return True
                _anotar(False, f"OpenCode colgado en el puerto {p} (proceso {proc.pid}): se cierra y se relanza")
                _matar_arbol(proc)
                break
            p += 1  # lo ocupa otro programa (u otro OpenCode con otra contraseña): siguiente puerto
        else:
            _anotar(False, f"no hay puerto libre entre {puerto_base()} y {p}")
            return False
        PUERTO.write_text(str(p))
        _lanzar(exe, p)
        if _esperar(espera_s):
            _anotar(True, f"arrancó en el puerto {p}" + ("" if p == puerto_base() else
                                                         f" ({puerto_base()} estaba ocupado por otro programa)"))
            return True
        _anotar(False, f"arrancó pero no respondió en {espera_s} s: mira datos\\opencode.log")
        return False
    finally:
        CANDADO.unlink(missing_ok=True)


def apagar() -> bool:
    """Cierra el OpenCode de Neutron (solo si lo que escucha en su puerto es OpenCode). True si cerró algo."""
    if dentro_de_tarea():
        return False
    proc = ocupante(puerto())
    if not (proc and _es_opencode(proc)):
        return False
    _matar_arbol(proc)
    _anotar(False, f"apagado al cerrar Neutron (proceso {proc.pid})")
    return True


def reiniciar() -> bool:
    """Cierra el OpenCode de Neutron (si es OpenCode) y lo vuelve a levantar."""
    if dentro_de_tarea():
        return disponible()
    proc = ocupante(puerto())
    if proc and _es_opencode(proc):
        _matar_arbol(proc)
        _anotar(False, f"reinicio pedido: se cerró el proceso {proc.pid}")
    return iniciar_servidor()


def diagnostico() -> dict:
    """Para el panel y los errores: si responde, por qué no, y el final de los logs."""
    try:
        estado = json.loads(ESTADO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        estado = {}
    ok = disponible()
    proc = ocupante(puerto())
    motivo = ("responde" if ok else
              "no está instalado" if not ejecutable() else
              f"el puerto {puerto()} lo ocupa {proc.name()} (proceso {proc.pid})" if proc and not _es_opencode(proc) else
              estado.get("motivo") or "no está corriendo")
    cola = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-15:] if LOG.exists() else []
    propio = max(LOG_PROPIO.glob("*.log"), key=lambda f: f.stat().st_mtime, default=None) if LOG_PROPIO.is_dir() else None
    return {"ok": ok, "motivo": motivo, "url": url(), "ejecutable": ejecutable(), "ultimo": estado,
            "log": cola, "log_opencode": propio.read_text(encoding="utf-8", errors="replace").splitlines()[-10:]
            if propio else []}
