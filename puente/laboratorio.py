"""El laboratorio: delegar código a OpenCode, ver lo que devolvió y correrlo.

Lo que devuelve un ejecutor es una propuesta. Aquí se corre su verificación (o
cualquier comando) en su carpeta, para verlo funcionar en vez de solo leer el
código; si no sirve, se reintenta con otro modelo partiendo de lo que ya hizo.
Lo usan el servidor MCP (Claude) y el panel (el dueño).
"""

import json
import re
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path

from . import aislamiento, apis_extra, artefactos, auditoria, broker, cupos, directorio, ejecutor_agy, ejecutor_web, gasto, jaula, lecciones, llamados, opencode, preguntas, registro
from .config import CONFIG, DATOS
from .privacidad import exigir_nube, privacidad, proyecto_de_ruta, proyectos
from .paquete import para_tarea
from . import clientes, procesos, salud

SALIDA_MAX = 30_000
MARCA_INTENTO = "\n\n## Intento anterior"
# Una corrida 'corriendo' más vieja que esto quedó colgada (p. ej. la app se cerró a media
# verificación) y no cuenta: correr() la corta a los 1200 s, así que 1500 deja aire para no
# frenar la integración por una que ya no va a terminar (tablero #80).
VIGENCIA_CORRIDA_S = 1500


def verificacion_de(directorio: str) -> str:
    """El comando de verificación del proyecto al que pertenece la carpeta: el de su perfil o, si no tiene, el que el
    propio proyecto declara (el «test» de package.json, cargo test…: puente/ecosistemas). Nunca uno adivinado."""
    if not directorio:
        return ""
    propio = proyecto_de_ruta(directorio)[1].get("verificacion", "")
    if propio:
        return propio
    try:
        from . import ecosistemas
        return ecosistemas.comando_pruebas(directorio)[0]
    except OSError:
        return ""


_PROHIBIDO_EN_SEGMENTO = ("&", "|", ";", ">", "<", "`", "$(", "\n")


def verificacion_segmento(t: dict) -> str:
    """La verificación propia de un segmento de obra: la línea «VERIFICACIÓN: <comando>» del pedido.
    Así cada segmento prueba solo su parte y no falla por las pruebas de los otros, que aún no llegan
    (obra modo día, 2026-11-04: B pasó a pago por eso). Solo vale si usa el mismo programa que la
    verificación del proyecto y sin encadenar comandos: ningún modelo elige ejecutables."""
    pedido = (t.get("especificacion") or "").split(MARCA_INTENTO)[0]
    base = verificacion_de(t.get("directorio", "")).split()
    for linea in pedido.splitlines():
        cabeza, _, resto = linea.partition(":")
        if cabeza.strip().upper() not in ("VERIFICACIÓN", "VERIFICACION"):
            continue
        comando = resto.strip()
        if comando and base and _solo_el_programa(comando, base[0]):
            return comando
    return ""


def _solo_el_programa(comando: str, programa: str) -> bool:
    """¿Cada parte de «a && b» usa el programa de la verificación del proyecto y nada más? Antes un «&&» anulaba
    la línea entera: los encargos con «pytest … && pyflakes …» corrían la suite completa (10 min) en vez de su
    prueba (2026-11-10)."""
    partes = [p.strip() for p in comando.split("&&")]
    return all(p and p.split()[0] == programa and not any(x in p for x in _PROHIBIDO_EN_SEGMENTO) for p in partes)


_RUTA_SEGURA = re.compile(r"^[\w./\\-]+$")   # lo que puede ir en un comando sin comillas


def verificacion_rapida(t: dict, archivos: list[str]) -> str:
    """Las pruebas del área que tocó la tarea. Medido el 2026-11-10: la verificación completa de Neutron tarda
    ~10 min y corría en la tarea y otra vez al integrar, 20 min de pruebas por cambio. La completa sigue
    corriendo SIEMPRE al integrar (es la que deja entrar al proyecto); en la tarea basta con lo suyo: las
    pruebas que cambió y la `tests/test_<módulo>.py` de cada módulo que tocó. Solo proyectos con pytest; sin
    ninguna prueba que corresponda devuelve '' y corre la completa. El comando lo arma Neutron con el programa
    del proyecto: ningún modelo elige ejecutables."""
    if not CONFIG.get("laboratorio", {}).get("pruebas_por_area", True):
        return ""
    completa = verificacion_de(t.get("directorio", ""))
    base = completa.split()
    if not base or "-m pytest" not in completa:
        return ""
    carpeta = Path(t["directorio"])
    limpios = [a.replace("\\", "/") for a in archivos or []
               if a.endswith(".py") and _RUTA_SEGURA.match(a) and (carpeta / a).is_file()]
    pruebas = []
    for a in limpios:
        nombre = Path(a).name
        candidata = a if nombre.startswith("test_") else f"tests/test_{Path(a).stem}.py"
        if candidata not in pruebas and (carpeta / candidata).is_file():
            pruebas.append(candidata)
    if not pruebas:
        return ""
    comando = f"{base[0]} -m pytest -q " + " ".join(pruebas[:20])
    if "-m pyflakes" in completa:
        comando += f" && {base[0]} -m pyflakes " + " ".join(limpios[:40])
    return comando


def _recortar(texto: str) -> str:
    """El principio y, sobre todo, el final: ahí están el error y el resumen de los tests."""
    if len(texto) <= SALIDA_MAX:
        return texto
    return texto[:5000] + f"\n… ({len(texto) - SALIDA_MAX:,} caracteres recortados) …\n" + texto[-(SALIDA_MAX - 5000):]


def gratis(modelo: str) -> bool:
    return modelo.endswith("-free")


def perfil(proyecto: str) -> dict:
    """Cómo se trabaja ese proyecto (proyectos.yaml): entorno, verificacion, compilar, migrar…"""
    return proyectos().get(proyecto, {})


ENTORNO_TXT = {"propio": "con su propio .venv (copia del real)", "perfil": "con el entorno del perfil del proyecto",
               "ninguno": "sin entorno de Python", "fallo": "SIN entorno propio (no se pudo crear): usa el del proyecto",
               "sin_uv": "SIN entorno propio (falta uv): usa el del proyecto"}


def delegar_inicio(ruta_repo: str, especificacion: str, titulo: str, modelo: str = "", intento: int = 1,
                   continuar_de: dict | None = None, origen: str = "", modo: str = "desarrollo") -> int:
    """Valida y registra la tarea y le crea su worktree con su propio entorno (o, en un
    reintento, sigue en el de la anterior). Un pedido de información no necesita worktree:
    lee el proyecto real con las herramientas de escritura apagadas. Devuelve el id."""
    ruta_repo = str(Path(ruta_repo).resolve())
    # Quién la pidió (#161): el cliente MCP que llama (claude, codex, chatgpt…), salvo que se diga.
    origen = origen or llamados.quien_llama()
    proyecto = exigir_nube(ruta=ruta_repo)  # los ejecutores de código son de nube
    if not (Path(ruta_repo) / ".git").exists():
        raise ValueError(f"{ruta_repo} no es un repositorio git: sin git no se pueden ver ni deshacer los cambios.")
    if not opencode.iniciar_servidor():
        raise RuntimeError("OpenCode no responde: " + opencode.diagnostico()["motivo"])
    con = registro.conectar()
    # Un reintento usa justo el modelo pedido: si preferido() cambiara el último escalón (la API de DeepSeek) por
    # su go/…, la escalera volvería a empezar sin fin y la API nunca serviría de respaldo (tarea 150, 2026-10-30).
    modelo = modelo if intento > 1 and modelo else modelo_de_pedido(modo, modelo)
    gasto.exigir(modelo)  # frena los modelos de pago si se llegó al tope del día o del mes
    tid = registro.nueva_tarea(con, proyecto=proyecto, tipo="codigo", titulo=titulo, ejecutor=modelo.split("/")[0],
                               modelo=modelo, especificacion=especificacion, directorio=ruta_repo)
    registro.actualizar_tarea(con, tid, intento=intento, repo=ruta_repo, origen=origen, modo=modo)
    if modo == "informacion":
        registro.evento(con, tid, "pedido de información: lee el proyecto sin poder cambiar nada")
    elif continuar_de and continuar_de.get("rama"):
        # El reintento sigue en el mismo worktree: parte de lo que ya hizo el anterior.
        registro.actualizar_tarea(con, tid, directorio=continuar_de["directorio"], rama=continuar_de["rama"],
                                  base=continuar_de.get("base"))
        registro.actualizar_tarea(con, continuar_de["id"], rama=None)  # el worktree pasa a la tarea nueva
        registro.evento(con, tid, f"sigue en el worktree de la tarea {continuar_de['id']} ({continuar_de['rama']})")
    elif CONFIG["opencode"].get("aislar", True):
        try:
            w = aislamiento.crear(ruta_repo, proyecto, tid, perfil(proyecto).get("entorno", ""))
        except (RuntimeError, ValueError, OSError) as e:
            registro.actualizar_tarea(con, tid, estado="fallida", notas=str(e)[:500])
            raise
        registro.actualizar_tarea(con, tid, directorio=w["directorio"], rama=w["rama"], base=w["base"])
        e = w["entorno"]
        registro.evento(con, tid, f"trabaja aparte: rama {w['rama']} (desde {w['desde']}) en worktrees\\"
                        f"{Path(w['directorio']).name}, {ENTORNO_TXT.get(e['modo'], e['modo'])}"
                        + (f" en {e['segundos']} s" if e["modo"] == "propio" else "")
                        + (f" · enlazados: {', '.join(w['enlaces'])}" if w["enlaces"] else ""))
        otros = [x for x in (e.get("ecosistemas") or []) if not (x.get("ecosistema") == "python" and x.get("carpeta") == ".")]
        if otros:
            registro.evento(con, tid, "ecosistemas: " + " · ".join(
                f"{x['ecosistema']}{'' if x.get('carpeta', '.') == '.' else ' en ' + x['carpeta'] + '/'} {x['modo']}"
                + (f" ({x['detalle'][:120]})" if x.get("modo") not in ("propio", "perfil") and x.get("detalle") else "")
                for x in otros))
        if w["pendientes"]:
            registro.evento(con, tid, "ojo: el proyecto tiene cambios sin commit que el ejecutor no ve (parte del "
                            f"último commit): {', '.join(w['pendientes'])[:200]}")
    registro.evento(con, tid, f"sesión de OpenCode con {modelo}" + (f" · intento {intento}" if intento > 1 else ""))
    return tid


def nota_entorno(directorio: str) -> str:
    """Cómo instalar una librería sin salirse de la tarea. El 2026-10-24 los pedidos del dueño se
    frenaban en «hay que instalar X»: el worktree tiene su propio .venv, instalar ahí no daña nada
    (integrar se niega hasta que Claude revise las dependencias nuevas)."""
    venv = Path(directorio) / ".venv" / "Scripts" / "python.exe"
    if not venv.exists():
        return ""
    return ("\n\nEntorno: esta carpeta tiene su propio .venv, aparte del proyecto real. Si necesitas una "
            "librería nueva, instálala tú y sigue (no te detengas a pedir permiso): "
            "uv pip install --python .venv\\Scripts\\python.exe <paquete> "
            "(nunca pip global ni otro Python); agrégala a requirements.txt y dilo en el resumen.")


# Lo que se lee se vuelve a pagar en cada turno: el 2026-10-27, 17 tareas hicieron 354 lecturas (unas 21
# por tarea) y cada respuesta reenviaba unos 85 mil tokens (tablero #21). Va en toda tarea.
NOTA_LECTURA = ("\n\nLectura: lee solo lo necesario, porque cada archivo leído se vuelve a pagar en cada turno. "
                "Ubícate con grep antes de abrir nada y, en archivos grandes, usa read con offset y limit. Nunca "
                "hagas glob de toda la carpeta. No abras .venv, .venv-*, cache-uv, datos, worktrees, dist, build, "
                "historial ni puente/panel/index.html (se genera).")


def _preparar_mapa(con, tid: int, t: dict) -> str:
    """Deja al día el directorio y la memoria de esa copia y devuelve la instrucción para abrirlos. Si falla, la
    tarea sigue sin mapa: leerá de más, pero no se pierde (tablero #40)."""
    carpeta = t["directorio"]
    if not CONFIG["opencode"].get("mapa", True):
        return ""
    try:
        mapa = directorio.preparar(carpeta, t.get("proyecto") or "", f"{t.get('titulo') or ''} {(t.get('especificacion') or '')[:300]}")
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as e:
        registro.evento(con, tid, f"ojo: no se pudo armar el mapa del proyecto ({e})")
        return ""
    if not mapa:
        return ""
    registro.evento(con, tid, f"mapa del proyecto: {mapa['archivos']} archivos, {mapa['notas']} notas")
    return directorio.nota(carpeta) + _llevar_guia(con, tid, t)


def _resumen_del_proyecto(t: dict) -> str:
    """La memoria compartida del proyecto (puente/resumen_proyecto.py): qué es y qué se quiere lograr, en corto. Sin
    resumen escrito, nada: la tarea sigue igual (se arma con el MCP proyecto_resumen)."""
    try:
        from . import resumen_proyecto
        corto = resumen_proyecto.corto(t.get("repo") or t["directorio"])
    except Exception:  # noqa: BLE001
        return ""
    return f"\n\nQUÉ ES ESTE PROYECTO (léelo antes de empezar): {corto}\n" if corto else ""


def _skills_de_tarea(con, tid: int, t: dict) -> str:
    """Solo las skills que pide esta tarea (puente/skills_tarea.py), copiadas a su carpeta y con un índice corto en el
    encargo. Queda anotado cuáles entraron y por qué. Si algo falla, la tarea sigue sin skills."""
    try:
        from . import skills_tarea
        texto = f"{t.get('titulo') or ''}\n{t.get('especificacion') or ''}"
        indice, elegidas = skills_tarea.preparar(t["directorio"], texto)
    except Exception as e:  # noqa: BLE001
        registro.evento(con, tid, f"ojo: no se pudieron elegir las skills ({e})")
        return ""
    if elegidas:
        registro.evento(con, tid, "🧩 skills: " + ", ".join(f"{e['nombre']} ({e['motivo']}"
                                                         + (f", {e['puntaje']})" if e["puntaje"] < 1 else ")") for e in elegidas))
    return indice


NOTA_GUIA = ("\n\nGuía de teléfono: {ruta} tiene una línea por archivo y función (nombre — qué hace — dónde). "
             "Para encontrar algo por lo que hace, busca en ella con grep (no la abras entera) y luego abre solo esas "
             "líneas del archivo. Las marcadas [m] las escribió un modelo local: confírmalas.")


def _llevar_guia(con, tid: int, t: dict) -> str:
    """Lectura a demanda: la guía de teléfono del proyecto (puente/guia.py, la arma Ollama) se copia a la
    carpeta de la tarea, que es otra copia y no la tiene. Así el ejecutor ubica por significado con grep
    en vez de leer archivos enteros. Sin guía, nada: la tarea sigue con el mapa."""
    origen = Path(t.get("repo") or "") / ".neutron" / "guia" / "GUIA.md"
    if not t.get("repo") or not origen.is_file():
        return ""
    try:
        destino = Path(t["directorio"]) / ".neutron" / "guia" / "GUIA.md"
        if destino.resolve() != origen.resolve():
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(origen.read_bytes())
    except OSError as e:
        registro.evento(con, tid, f"ojo: no se pudo llevar la guía ({e})")
        return ""
    return NOTA_GUIA.format(ruta=".neutron/guia/GUIA.md")


def _paquete(con, tid: int, t: dict) -> str:
    if not CONFIG["opencode"].get("paquete", True):
        return ""
    carpeta = t["directorio"]
    pedido = t["especificacion"].split(MARCA_INTENTO)[0]
    try:
        texto = para_tarea(Path(carpeta), pedido, directorio.archivos(carpeta))
        texto = directorio._sin_secretos(texto, "PAQUETE.md")
    except (OSError, ValueError, RecursionError) as e:
        registro.evento(con, tid, f"ojo: no se pudo armar el paquete ({e})")
        return ""
    if not texto:
        return ""
    registro.evento(con, tid, f"paquete de contexto: {len(texto)} caracteres")
    return "\n\n" + texto


def _lecciones(con, tid: int, t: dict) -> str:
    """Las lecciones del proyecto más parecidas al pedido (puente/lecciones.py). Si falla, la tarea sigue sin ellas."""
    try:
        nota = lecciones.para_encargo(t.get("proyecto") or "", (t.get("especificacion") or "").split(MARCA_INTENTO)[0])
    except (OSError, ValueError) as e:
        registro.evento(con, tid, f"ojo: no se pudieron leer las lecciones ({e})")
        return ""
    if nota:
        registro.evento(con, tid, f"📚 lleva {nota.count(chr(10) + '- ')} lección(es) de tareas anteriores")
    return nota


def _aprender(tid: int, t: dict, v: dict) -> None:
    """Una prueba que falló enseña algo: el modelo local escribe la lección en segundo plano (no hace esperar)."""
    def anotar(r: dict) -> None:
        if r.get("guardada"):
            registro.evento(registro.conectar(), tid, f"📚 lección nueva: {r['leccion'][:160]}")
    lecciones.de_fallo_en_fondo(t.get("proyecto") or "", tid, (t.get("especificacion") or "").split(MARCA_INTENTO)[0],
                                v.get("comando") or "", v.get("salida") or "", al_terminar=anotar)


def _criterios_en_fondo(tid: int, t: dict, diff: str, salida: str) -> threading.Thread | None:
    """Que las pruebas pasen no basta (tablero #94, etapa 2): el modelo local revisa cada criterio del encargo
    contra el diff y la salida, con cita comprobada (puente/terminado.py). Va en segundo plano, como las lecciones:
    la tarea ya quedó por revisar y nadie espera. Lo que concluye queda en un evento «📋 criterios» del paquete."""
    from . import terminado
    especificacion = (t.get("especificacion") or "").split(MARCA_INTENTO)[0]
    if not (CONFIG.get("terminado") or {}).get("activo", True) or not terminado.criterios(especificacion):
        return None

    def revisar() -> None:
        con = registro.conectar()
        try:
            with llamados.llamado("Revisor de criterios", f"tarea {tid}: criterios de «{t.get('titulo') or ''}»",
                                  terminado._modelo(), tid, t.get("proyecto") or "", quien="neutron") as nota:
                res = terminado.evaluar(especificacion, diff, salida)
                nota["resultado"] = res.get("resumen") or ""
        except Exception as e:  # noqa: BLE001 — sin Ollama la tarea sigue igual, solo sin este aviso
            registro.evento(con, tid, f"ojo: no se pudieron revisar los criterios ({type(e).__name__})")
            return
        registro.evento(con, tid, f"📋 criterios: {res['resumen']}\n{terminado.texto(res)}"[:2000])

    hilo = threading.Thread(target=revisar, daemon=True, name=f"criterios-{tid}")
    hilo.start()
    return hilo


def _sin_avance(t: dict) -> int:
    """Cuánto silencio se le aguanta a un modelo antes de pasar al siguiente. Los del plan de OpenCode Go
    son buenos y pueden pensar más de 2 minutos con una especificación larga: con los 60 s de los gratis se
    cortaban y se perdía lo hecho (tareas 138 y 139, 2026-10-30). El último de la escalera no se corta."""
    if not _con_respaldo(t):
        return 0
    if t["modelo"].startswith("go/"):
        return CONFIG["opencode"].get("sin_avance_plan_s", 300)
    return CONFIG["opencode"].get("sin_avance_s", 60)


def delegar_correr(tid: int, tiempo_max_s: int = 0) -> dict:
    """Corre la tarea (ver _delegar_correr) y, si es un segmento de una obra, avisa a la obra: se publica la nota
    que dejó para los segmentos que dependen de él y se lanzan los que quedaron desbloqueados (puente/colaboracion.py,
    2026-11-12). Una tarea suelta no cambia en nada."""
    r = _delegar_correr(tid, tiempo_max_s)
    if "segmento «" in (registro.tarea(registro.conectar(), r.get("tarea_id") or tid) or {}).get("especificacion", ""):
        try:
            from . import colaboracion
            colaboracion.al_terminar(r.get("tarea_id") or tid, r)
        except Exception as e:  # noqa: BLE001 — la obra no debe tumbar la tarea que ya terminó
            registro.evento(registro.conectar(), r.get("tarea_id") or tid, f"ojo: la obra no se pudo poner al día ({e})")
    return r


def _delegar_correr(tid: int, tiempo_max_s: int = 0) -> dict:
    """Corre la tarea en OpenCode, guarda lo que devolvió y el diff, y si el
    proyecto tiene verificación la corre sola: así se ve si funciona. Si el
    modelo era gratis y no sirvió, pasa una vez, sola, al modelo de respaldo."""
    con = registro.conectar()
    t = registro.tarea(con, tid)
    info = t.get("modo") == "informacion"
    aprendido = "" if info else _lecciones(con, tid, t)
    try:
        with llamados.llamado("Asesores web" if t["modelo"].startswith(ejecutor_web.PREFIJO)
                              else "Antigravity" if t["modelo"].startswith(ejecutor_agy.PREFIJO) else "OpenCode",
                              f"tarea {tid}: {t.get('titulo') or ''}", t["modelo"], tid, t.get("proyecto") or "",
                              quien=llamados.quien_de_tarea(t)) as nota:
            r = _ejecutor(con, tid, t, info, aprendido, tiempo_max_s)
            nota.update(_resultado_llamado(r))
    except Exception as e:
        registro.actualizar_tarea(con, tid, estado="fallida", notas=str(e)[:500])
        if _con_respaldo(t):
            r = _pasar_a_respaldo(tid, f"el modelo gratis falló: {str(e)[:200]}", tiempo_max_s)
            if r:
                return r
        raise
    return _tras_ejecutor(con, tid, t, info, r, tiempo_max_s)


def _resultado_llamado(r: dict) -> dict:
    """Cómo terminó el llamado al ejecutor, en una línea para la bitácora (y la oficina)."""
    archivos = len(r.get("archivos") or [])
    if r.get("presupuesto_agotado"):
        return {"estado": "fallo", "resultado": f"cortado: {r.get('motivo_aborto') or 'se pasó del presupuesto'}"}
    if r.get("error"):
        return {"estado": "fallo", "resultado": f"error: {str(r['error'])[:160]}"}
    if r.get("abortada"):
        return {"estado": "fallo", "resultado": f"se detuvo · {archivos} archivo(s)"}
    return {"estado": "ok", "resultado": f"entregó {archivos} archivo(s) cambiado(s)" if archivos else "respondió"}


def _ejecutor(con, tid: int, t: dict, info: bool, aprendido: str, tiempo_max_s: int) -> dict:
    """La llamada al ejecutor: OpenCode; con web/<plataforma>, una IA web de un solo disparo; con agy/<modelo>,
    Antigravity CLI (un agente que edita en la copia; las pruebas las corre Neutron después)."""
    if t["modelo"].startswith(ejecutor_agy.PREFIJO):
        return ejecutor_agy.ejecutar(
            t["directorio"], t["especificacion"] + _skills_de_tarea(con, tid, t) + _resumen_del_proyecto(t) + aprendido,
            t["modelo"], tiempo_max_s or CONFIG["opencode"]["tiempo_max_s"],
            al_evento=lambda texto: registro.evento(con, tid, texto), solo_responder=info)
    # Una IA web no tiene herramientas: recibe el encargo con sus archivos y Neutron aplica lo que devuelve.
    return (ejecutor_web.ejecutar(
            t["directorio"], t["especificacion"] + aprendido, t["modelo"], proyecto=t["proyecto"],
            al_evento=lambda texto: registro.evento(con, tid, texto), solo_responder=info,
        ) if t["modelo"].startswith(ejecutor_web.PREFIJO) else opencode.ejecutar(
                              t["directorio"], t["especificacion"] + NOTA_LECTURA
                              + ("" if info else preguntas.NOTA) + _preparar_mapa(con, tid, t)
                              + _skills_de_tarea(con, tid, t) + _resumen_del_proyecto(t)
                              + _paquete(con, tid, t) + aprendido
                              + ("" if info else nota_entorno(t["directorio"])), t["modelo"],
                              tiempo_max_s or CONFIG["opencode"]["tiempo_max_s"],
                              al_evento=lambda texto: registro.evento(con, tid, texto),
                              al_crear_sesion=lambda sid: registro.actualizar_tarea(con, tid, sesion=sid),
                              sin_avance_s=_sin_avance(t),
                              herramientas=opencode.SOLO_LECTURA if info else None,
                              presupuesto_tokens=CONFIG["opencode"].get("presupuesto_tokens", 0),
                              max_turnos=CONFIG["opencode"].get("max_turnos", 0),
                              max_archivos=CONFIG["opencode"].get("max_archivos", 0)))


def _tras_ejecutor(con, tid: int, t: dict, info: bool, r: dict, tiempo_max_s: int) -> dict:
    """Lo que sigue a la respuesta del ejecutor: guardar, verificar, reintentar o dejar por revisar."""
    if r.get("error") and not _con_respaldo(t):
        # El último peldaño también avisa de su límite (2026-11-11: la API de DeepSeek sin saldo): sin esto solo
        # se anotaba la pausa al bajar de escalón, y la tarea siguiente volvía a intentarlo.
        pausa = cupos.anotar_limite(t["modelo"], json.dumps(r["error"], ensure_ascii=False))
        if pausa:
            registro.evento(con, tid, f"⏳ {pausa}")
    segmento = verificacion_segmento(t)
    v_cortada = None
    if r.get("presupuesto_agotado") and segmento and r.get("archivos"):
        # Cortado no es fallido (tarea 214): si lo que dejó ya pasa la prueba de su segmento, se revisa.
        registro.actualizar_tarea(con, tid, diff=r["diff"], archivos=json.dumps(r["archivos"], ensure_ascii=False))
        v_cortada = correr(tid, segmento)
        if v_cortada["estado"] == "paso":
            registro.evento(con, tid, f"✂ se cortó ({r.get('motivo_aborto')}), pero su prueba pasa: queda por revisar")
            r.update(presupuesto_agotado=False, abortada=False, error=None)
    if r.get("presupuesto_agotado"):
        # Se pasó del tope de lectura, turnos o archivos: se corta sin pasar al respaldo,
        # para no gastar el doble en otro modelo que también leería sin límite.
        motivo = r.get("motivo_aborto") or "se pasó del presupuesto"
        registro.actualizar_tarea(con, tid, estado="abortada", resumen=r.get("resumen_ejecutor"),
                                  notas=f"presupuesto agotado: {motivo}"[:500],
                                  tokens_entrada=r.get("tokens_entrada", 0), tokens_salida=r.get("tokens_salida", 0),
                                  costo_usd=r.get("costo_usd", 0))
        registro.evento(con, tid, f"⛔ presupuesto agotado: {motivo}")
        r.update(tarea_id=tid, estado="abortada", modelo=t["modelo"], rama=t["rama"], verificacion=None)
        return r
    if (registro.tarea(con, tid) or {}).get("estado") == "pausada":
        # La pausó Claude o el dueño: se guarda lo hecho hasta aquí y se retoma después. Vale aunque OpenCode no diga
        # «abortada»: pausada a los pocos segundos terminó con el error «interrupted», se tomó como un fallo del
        # modelo gratis y la escalera la pasó sola a Gemini (tarea 253 → 254, 2026-11-17).
        registro.actualizar_tarea(con, tid, estado="pausada", resumen=r["resumen_ejecutor"], diff=r["diff"],
                                  archivos=json.dumps(r["archivos"], ensure_ascii=False), costo_usd=r["costo_usd"])
        registro.evento(con, tid, f"⏸ pausada tras {r['segundos']} s · {len(r['archivos'])} archivo(s) cambiado(s)")
        r.update(tarea_id=tid, estado="pausada", modelo=t["modelo"], rama=t["rama"], verificacion=None)
        return r
    if not info and not r.get("abortada"):
        pregunta = preguntas.leer(t["directorio"])
        if pregunta:
            return _atender_pregunta(con, tid, t, r, pregunta, tiempo_max_s)
    if info:
        estado = "abortada" if r["abortada"] else ("fallida" if r["error"] or not r["resumen_ejecutor"] else "respondida")
        registro.actualizar_tarea(con, tid, estado=estado, resumen=r["resumen_ejecutor"], costo_usd=r["costo_usd"],
                                  tokens_entrada=r["tokens_entrada"], tokens_salida=r["tokens_salida"])
        registro.evento(con, tid, f"respondió en {r['segundos']} s" if estado == "respondida" else f"terminó: {estado}")
        r.update(tarea_id=tid, estado=estado, modelo=t["modelo"], rama=None, verificacion=None)
        if estado != "respondida" and _con_respaldo(t):
            motivo = ("el modelo gratis no respondió" if not r.get("error")
                      else "no terminó: " + json.dumps(r["error"], ensure_ascii=False)[:200])
            return _pasar_a_respaldo(tid, motivo, tiempo_max_s) or r
        return r
    estado = "abortada" if r["abortada"] else ("fallida" if r["error"] else "por_revisar")
    # tokens_ahorrados era tokens_entrada // 2, una métrica inventada; queda en 0 hasta
    # medir el ahorro real con el mapa del proyecto.
    registro.actualizar_tarea(con, tid, estado=estado, resumen=r["resumen_ejecutor"], diff=r["diff"],
                              archivos=json.dumps(r["archivos"], ensure_ascii=False),
                              tokens_entrada=r["tokens_entrada"], tokens_salida=r["tokens_salida"],
                              costo_usd=r["costo_usd"], tokens_ahorrados=0,
                              notas=json.dumps(r["error"], ensure_ascii=False)[:500] if r["error"] else None)
    registro.evento(con, tid, f"terminó en {r['segundos']} s · {len(r['archivos'])} archivo(s) cambiado(s)")
    rapida = "" if segmento else verificacion_rapida(t, r["archivos"])
    comando = segmento or rapida or verificacion_de(t["directorio"])
    if rapida and estado == "por_revisar" and r["archivos"] and not v_cortada:
        registro.evento(con, tid, "prueba rápida: solo lo que tocó la tarea; todas las pruebas corren al integrar")
    v = (v_cortada or correr(tid, comando)) if comando and estado == "por_revisar" and r["archivos"] else None
    if v and v["estado"] == "fallo":
        _aprender(tid, t, v)
    if v and v["estado"] == "paso" and estado == "por_revisar":
        _criterios_en_fondo(tid, t, r.get("diff") or "", v.get("salida") or "")
    if estado == "por_revisar" and r["archivos"]:
        try:  # lo que se puede abrir y probar a mano (puente/artefactos.py); si falla, la tarea sigue igual
            hechos = artefactos.detectar(tid, con)
            if hechos:
                registro.evento(con, tid, f"🧪 {len(hechos)} artefacto(s) para probar: "
                                + ", ".join(f"{a['nombre']} ({a['tipo']})" for a in hechos)[:200])
                from . import revisor_web
                revisor_web.revisar_tarea(
                    tid, hechos, con, pedido=(t["especificacion"] or "").split(MARCA_INTENTO)[0])
        except (OSError, ValueError, RuntimeError) as e:
            registro.evento(con, tid, f"ojo: no se pudieron registrar sus artefactos ({e})")
    r.update(tarea_id=tid, estado=estado, modelo=t["modelo"], rama=t["rama"], verificacion=v)
    if _con_respaldo(t):
        motivo = (r.get("motivo_aborto") or "se abortó" if r["abortada"]
                  else "no terminó: " + json.dumps(r["error"], ensure_ascii=False)[:200] if estado != "por_revisar"
                  else ("no cambió ningún archivo" + _aviso_del_proveedor(r)) if not r["archivos"]
                  else f"la verificación terminó «{v['estado']}»" if v and v["estado"] != "paso" else "")
        if motivo:
            return _pasar_a_respaldo(tid, motivo, tiempo_max_s) or r
    return r


def _aviso_del_proveedor(r: dict) -> str:
    """Algunos proveedores devuelven su límite como si fuera la respuesta del modelo, sin error (2026-11-24, AIHubMix:
    «accounts that have not been recharged can only try 10 times»). Si el resumen corto del ejecutor es un aviso de
    cupo, va en el motivo: así cupos lo pausa en vez de volver a intentarlo en la tarea siguiente."""
    texto = (r.get("resumen_ejecutor") or "").strip()
    if not texto or len(texto) > 600 or not any(a[0] in texto.lower() for a in cupos.AVISOS):
        return ""
    return f" (el proveedor dijo: {texto[:200]})"


def escalera() -> list[str]:
    """Los modelos en orden: lo gratis primero, el plan de OpenCode Go, al final el de pago
    (config: opencode.escalera). Sin OpenCode 2, los gratis de OpenCode no responden: se saltan;
    sin la llave de un proveedor opcional (OpenCode Go, Gemini), sus modelos también."""
    lista = list(CONFIG["opencode"].get("escalera") or [CONFIG["opencode"]["modelo"]])
    extra = [m for m in apis_extra.escalones() if m not in lista]  # las gratis que la persona agregó en el panel
    lista = lista[:1] + extra + lista[1:]
    filtrada = lista
    if not opencode.hay_v2():
        filtrada = [m for m in filtrada if not m.startswith("opencode/")]
    filtrada = [m for m in filtrada if _tiene_llave(m)]
    if not ejecutor_web.disponible():  # las IAs web viven en la app: fuera de ella (el MCP) ese peldaño no existe
        filtrada = [m for m in filtrada if not m.startswith(ejecutor_web.PREFIJO)]
    if any(m.startswith(ejecutor_agy.PREFIJO) for m in filtrada) and not ejecutor_agy.disponible():
        # Sin agy instalado, sin sesión o con el cupo semanal bajo la reserva: ese peldaño no existe ahora.
        filtrada = [m for m in filtrada if not m.startswith(ejecutor_agy.PREFIJO)]
    return filtrada or lista


def _libre(modelo: str, mudos: dict) -> bool:
    """¿Se puede intentar ahora? Ni mudo ni con la ración gastada o en pausa por aviso del proveedor."""
    return modelo not in mudos and cupos.disponible(modelo)[0]


OPCIONALES = ("go", "gemini")  # se saltan sin su llave; los demás siguen (su error de llave se ve en la tarea)


def _tiene_llave(modelo: str) -> bool:
    """Un escalón opcional (OpenCode Go, Gemini) solo sirve si está la llave de su proveedor."""
    proveedor = modelo.split("/")[0]
    extra = apis_extra.proveedores()
    if proveedor in extra:
        return bool(broker.llave(extra[proveedor][1]))
    if proveedor not in OPCIONALES:
        return True
    variable = broker.PROVEEDORES[proveedor][1]
    return not variable or bool(broker.llave(variable))


def preferido(modelo: str) -> str:
    """El modelo que conviene usar: con la llave de OpenCode Go, un deepseek/<id> que tenga
    equivalente go/<id> en opencode.modelos se cambia por el del plan (sin pagar por uso)."""
    if not broker.llave("OPENCODE_GO_API_KEY"):
        return modelo
    if modelo.startswith("deepseek/"):
        go = "go/" + modelo[len("deepseek/"):]
        if go in (CONFIG["opencode"].get("modelos") or []):
            return go
    return modelo


MUDOS = DATOS / "modelos-mudos.json"
PAUSA_MUDO_S = 2 * 3600


def _mudos() -> dict:
    try:
        return {m: t for m, t in json.loads(MUDOS.read_text(encoding="utf-8")).items() if time.time() - t < PAUSA_MUDO_S}
    except (OSError, ValueError):
        return {}


def marcar_mudo(modelo: str) -> None:
    """Cortacircuitos: un gratis que agotó su cuota se queda mudo (no da error). Durante 2 h se salta,
    para no perder sus 60 s de espera en cada pedido. Los gratis de OpenCode comparten la cuota
    (medido el 2026-10-24: agotada con DeepSeek, GLM, MiMo y Big Pickle también quedaron mudos), así
    que uno mudo de OpenCode apaga a todos los de OpenCode. Igual con el plan Go: su límite de 5 h es
    del plan entero, no de un modelo (2026-11-04)."""
    prefijo = next((p for p in ("opencode/", "go/") if modelo.startswith(p)), None)
    familia = [m for m in CONFIG["opencode"].get("modelos", []) + escalera()
               if prefijo and m.startswith(prefijo)] or [modelo]
    ahora = time.time()
    MUDOS.write_text(json.dumps(_mudos() | {m: ahora for m in set(familia) | {modelo}}), encoding="utf-8")


def siguiente(modelo: str) -> str | None:
    """El escalón que sigue a este modelo (saltando los que están mudos), o None si es el último o
    no está en la escalera (un modelo elegido a mano fuera de ella no escala solo)."""
    e, mudos = escalera(), _mudos()
    if modelo not in e:
        return None
    resto = e[e.index(modelo) + 1:]
    libre = next((m for m in resto if _libre(m, mudos)), None)
    if libre:
        return libre
    # Nadie libre: el último se intenta solo si únicamente estaba «mudo». Si el proveedor dijo que no tiene saldo o
    # que se acabó el cupo, no (2026-11-20, otro equipo: la obra cayó en la API de DeepSeek sin saldo → 402).
    if resto and cupos.disponible(resto[-1])[0]:
        return resto[-1]
    return None


def primer_escalon() -> str:
    """El modelo con que empieza una tarea sin modelo elegido: el primero que no está mudo."""
    e, mudos = escalera(), _mudos()
    return next((m for m in e if _libre(m, mudos)), e[-1])


def modelo_de_pedido(modo: str, modelo: str = "") -> str:
    """El modelo con que empieza un pedido del dueño: el que se eligió a mano, si lo hay.

    Un pedido de «información» (leer y explicar) empieza en el modelo bueno de `v2.modelo_plan`:
    con el gratis se quedaba mudo y encadenaba cuatro reintentos sin responder nunca (medido el
    2026-10-28, tareas 100-103). Un pedido de desarrollo sigue empezando en el primer escalón."""
    if modelo:  # también el elegido a mano o el del modo simple: con el plan de Go, no se paga por uso
        elegido = preferido(modelo)
        # La ración vale también para lo elegido a mano: el 2026-11-06 Claude pidió go/… en cada tarea,
        # saltándose los gratis, y la semana de Go se agotó en un día.
        return elegido if cupos.disponible(elegido)[0] else primer_escalon()
    if modo == "informacion":
        return preferido(CONFIG.get("v2", {}).get("modelo_plan") or primer_escalon())
    return primer_escalon()


def es_limite_del_plan(motivo: str) -> bool:
    """¿El error es que se acabó el cupo del plan Go («OpenCode Go 5 hour usage limit reached»)?"""
    texto = (motivo or "").lower()
    return "go-limit" in texto or "usage limit" in texto


def elegir_respaldo(actual: str, motivo: str, probados: frozenset[str] | set[str] = frozenset()) -> str | None:
    """A qué modelo pasar. Si el plan Go se agotó, primero un gratis de OpenCode que no esté mudo y
    solo después el de pago: en la escalera los gratis van antes que Go, así que «el siguiente» de
    un go/* era directo el de pago (obra directorio, 2026-11-04: pasó a DeepSeek de pago con los
    gratis disponibles).

    Y antes de bajar a un escalón DE PAGO, un go/* libre que este pedido no haya probado (`probados`: los modelos
    de sus intentos). 2026-12-04, tarea 305: empezó en web/chatgpt (elegido a mano, después de Go en la escalera),
    «el siguiente» fue la API de DeepSeek sin saldo y Go nunca se intentó; con Go salió en 78 s."""
    mudos = _mudos()
    plan_agotado = actual.startswith("go/") and es_limite_del_plan(motivo)
    if plan_agotado:
        gratis = next((m for m in escalera() if m.startswith("opencode/") and _libre(m, mudos)), None)
        if gratis:
            return gratis
    candidato = siguiente(actual)
    if candidato and not plan_agotado and gasto.es_pago(candidato):
        go = next((m for m in escalera() if m.startswith("go/") and m != actual and m not in probados
                   and _libre(m, mudos)), None)
        if go:
            return go
    return candidato


def _cadena(tid: int, con=None) -> list[int]:
    """Los ids de la cadena de reintentos de esta tarea, del primer intento a ella."""
    con = con or registro.conectar()
    ids, actual = [], tid
    while actual and actual not in ids:
        ids.append(actual)
        fila = con.execute("SELECT tarea_id FROM eventos WHERE texto LIKE ? LIMIT 1",
                           (f"reintentada en la tarea {actual} con%",)).fetchone()
        actual = fila["tarea_id"] if fila else None
    return ids[::-1]


def _modelos_probados(tid: int) -> set[str]:
    """Los modelos de toda la cadena de reintentos de esta tarea (ella y las que la precedieron)."""
    con = registro.conectar()
    return {t["modelo"] for t in (registro.tarea(con, i) for i in _cadena(tid, con)) if t and t.get("modelo")}


def detener_por_fallos(tid: int, motivo: str) -> list[str]:
    """Tablero #4: si este fallo y los anteriores de la cadena suman `opencode.parar_tras_fallos` (2) fallos DEL
    ENCARGO, la escalera no sigue: otro modelo no arregla un encargo que no se entiende o pide algo imposible. Los
    fallos del proveedor (cupo, mudo, llave) no cuentan. Devuelve la evidencia de cada intento ([] = seguir)."""
    limite = int(CONFIG["opencode"].get("parar_tras_fallos", 2) or 0)
    if limite <= 0 or not salud.del_encargo(motivo):
        return []
    con = registro.conectar()
    ids = _cadena(tid, con)
    motivos = {}
    for i in ids[:-1]:
        fila = con.execute("SELECT texto FROM eventos WHERE tarea_id=? AND texto LIKE '↪ paso automático%' "
                           "ORDER BY id DESC LIMIT 1", (i,)).fetchone()
        if fila:
            motivos[i] = fila["texto"].split(": ", 1)[-1]
    motivos[tid] = motivo
    if sum(salud.del_encargo(m) for m in motivos.values()) < limite:
        return []
    evidencia = []
    for i in ids:
        t = registro.tarea(con, i) or {}
        try:
            n = len(json.loads(t.get("archivos") or "[]"))
        except ValueError:
            n = 0
        ultima = next(iter(registro.corridas(con, i)), None)
        pruebas = f" · pruebas «{ultima['estado']}» (`{str(ultima['comando'])[:60]}`)" if ultima else ""
        evidencia.append(f"#{i} {t.get('modelo') or '?'}: {motivos.get(i) or t.get('estado') or '?'} · "
                         f"{n} archivo(s){pruebas}")
    return evidencia


def _con_respaldo(t: dict) -> bool:
    if siguiente(t["modelo"]) is None:
        return False
    # Una propuesta de una comparación (puente/propuestas.py) no baja de escalón: si ChatGPT falló, eso es lo que
    # hay que ver, no lo que haga el modelo siguiente.
    from . import propuestas
    return not (t.get("id") and propuestas.de_tarea(t["id"]))


# Estados en que la tarea sigue siendo del ejecutor. En cualquier otro, Claude o el dueño ya la tomaron.
ESCALABLES = ("en_curso", "por_revisar", "fallida", "abortada")


def _pasar_a_respaldo(tid: int, motivo: str, tiempo_max_s: int) -> dict | None:
    """Baja un escalón, solo; delegar_correr seguirá bajando si ese tampoco sirve. None si el
    escalón es de pago y el tope de gasto no lo deja, o si mientras tanto alguien ya tomó la tarea
    (la integró, la cerró o la pausó): quien llama se queda con lo que hay."""
    t = registro.tarea(registro.conectar(), tid)
    if t.get("estado", "en_curso") not in ESCALABLES:
        # 2026-11-05 (tablero #80): la tarea queda «por revisar» antes de su verificación completa. Claude
        # integró la 232 mientras esa verificación corría; falló después y la escalera abrió 233-238 sobre un
        # código que ya tenía el cambio (20 min del plan Go y US$0,07 de pago).
        registro.evento(registro.conectar(), tid, f"no se reintenta ({motivo}): ya está «{t['estado']}»")
        return None
    actual = t["modelo"]
    try:
        evidencia = detener_por_fallos(tid, motivo)
    except Exception:  # noqa: BLE001 — sin registro, la escalera de siempre: medir nunca frena
        evidencia = []
    if evidencia:
        texto = ("⏹ La escalera se detuvo: el encargo falló dos veces por sí mismo (no por cupo ni por el proveedor), "
                 "y otro modelo no lo arregla. Revisa el encargo (criterios, archivos permitidos, si pide algo "
                 "posible) antes de reintentar. Evidencia de cada intento: " + " | ".join(evidencia))
        registro.evento(registro.conectar(), tid, texto[:2000])
        registro.actualizar_tarea(registro.conectar(), tid, notas=texto[:500])
        return None
    if "señal" in motivo and not actual.startswith("go/"):  # mudo: casi siempre es la cuota del gratis agotada
        marcar_mudo(actual)  # los del plan no: su cupo agotado responde 429, y su silencio es que están pensando
    if actual.startswith("go/") and es_limite_del_plan(motivo):
        marcar_mudo(actual)  # todo el plan Go queda en pausa: las tareas nuevas empiezan en los gratis
    pausa = cupos.anotar_limite(actual, motivo)  # el proveedor dijo «se acabó»: no insistir hasta que toque
    if pausa:
        registro.evento(registro.conectar(), tid, f"⏳ {pausa}")
    try:
        probados = _modelos_probados(tid)
    except Exception:  # noqa: BLE001 — sin registro, la escalera de siempre
        probados = {actual}
    respaldo = elegir_respaldo(actual, motivo, probados=probados)
    if not respaldo:
        pausados = "; ".join(f"{fam}: {p['motivo']}" for fam, p in cupos.pausas().items()) or "todos los escalones probados"
        registro.evento(registro.conectar(), tid, f"⛔ no hay a quién pasarla ahora ({pausados}). Queda para revisar o "
                        "reintentar más tarde; no se usa un modelo de pago sin saldo.")
        return None
    try:
        gasto.exigir(respaldo)
    except gasto.TopeDeGasto as e:
        registro.evento(registro.conectar(), tid, f"no pasó a {respaldo}: {e}")
        return None
    aviso = (" · ⚠ gratis, pero puede usar tus datos" if respaldo in (CONFIG["opencode"].get("usan_datos") or [])
             else " · de pago" if gasto.es_pago(respaldo) else "")
    registro.evento(registro.conectar(), tid, f"↪ paso automático a {respaldo}{aviso}: {motivo}")
    r = delegar_correr(preparar_reintento(tid, respaldo, f"Reintento automático: {motivo}."), tiempo_max_s)
    r["respaldo_de"] = {"tarea_id": tid, "motivo": motivo}
    return r


def _atender_pregunta(con, tid: int, t: dict, r: dict, pregunta: str, tiempo_max_s: int) -> dict:
    """C5: guarda lo hecho, clasifica la pregunta con el modelo local y la enruta. «ubicar» la responde la
    guía y la tarea sigue sola (no dos veces seguidas); lo demás espera a Claude o al dueño."""
    registro.actualizar_tarea(con, tid, resumen=r.get("resumen_ejecutor"), diff=r.get("diff"),
                              archivos=json.dumps(r.get("archivos") or [], ensure_ascii=False),
                              tokens_entrada=r.get("tokens_entrada", 0), tokens_salida=r.get("tokens_salida", 0),
                              costo_usd=r.get("costo_usd", 0))
    c = preguntas.clasificar(pregunta)
    registro.evento(con, tid, f"❓ preguntó ({c['tipo']}, según {'el modelo local' if c['fuente'] == 'modelo' else 'sus palabras'}): "
                    f"{c['resumen'][:160]}")
    if c["tipo"] == "ubicar" and preguntas.MARCA_AUTO not in (t["especificacion"] or ""):
        respuesta = preguntas.responder_ubicar(t.get("repo") or t["directorio"], pregunta)
        if respuesta:
            registro.actualizar_tarea(con, tid, estado="pregunta", notas=f"Pregunta (ubicar): {pregunta}"[:2000])
            registro.evento(con, tid, f"{preguntas.MARCA_AUTO}: la guía de teléfono responde y la tarea sigue")
            nota = (f"{preguntas.MARCA_AUTO} a tu pregunta «{c['resumen']}», de la guía de teléfono "
                    f"(nombre — qué hace — archivo:línea; es una pista):\n{respuesta}\nAbre solo esas líneas; si no está "
                    "ahí, búscalo con grep (y en config/ si es un valor), y sigue.")
            return delegar_correr(preparar_reintento(tid, t["modelo"], nota), tiempo_max_s)
    quien = "el dueño" if c["tipo"] == "decision" else "Claude"
    registro.actualizar_tarea(con, tid, estado="pregunta",
                              notas=f"Pregunta ({c['tipo']}, la responde {quien}): {pregunta}"[:2000])
    registro.evento(con, tid, f"⏸ espera la respuesta {'del dueño' if c['tipo'] == 'decision' else 'de Claude'}: "
                    f"responder_pregunta({tid}, …)")
    r.update(tarea_id=tid, estado="pregunta", modelo=t["modelo"], rama=t["rama"], verificacion=None,
             pregunta=pregunta, tipo_pregunta=c["tipo"])
    return r


def preparar_respuesta(tid: int, respuesta: str) -> int:
    """C5: sigue una tarea que preguntó, en su mismo worktree y modelo, con la respuesta."""
    t = registro.tarea(registro.conectar(), tid)
    if not t or t["estado"] != "pregunta":
        raise ValueError("Esa tarea no está esperando una respuesta.")
    if not respuesta.strip():
        raise ValueError("Escribe la respuesta.")
    pregunta = (t.get("notas") or "").split(": ", 1)[-1]
    return preparar_reintento(tid, t["modelo"], f"Respuesta a tu pregunta («{pregunta[:300]}»): {respuesta.strip()}")


def dependencias(tid: int) -> list[str]:
    """Las dependencias que la tarea agregó (requirements*.txt, pyproject.toml): se aprueban antes de integrar."""
    t = registro.tarea(registro.conectar(), tid)
    if not t or not t.get("rama") or not Path(t["directorio"]).is_dir():
        return []
    return _dependencias_nuevas(t)


def _dependencias_nuevas(t: dict) -> list[str]:
    """De todos los ecosistemas del proyecto (Python, Node, Rust y lo que el perfil mande vigilar): puente/ecosistemas."""
    from . import ecosistemas
    return ecosistemas.dependencias_nuevas(t["directorio"], t.get("base") or "", perfil(t.get("proyecto") or ""))


def alertas_dependencias(t: dict, nuevas: list[str]) -> list[str]:
    """Vulnerabilidades (OSV.dev) y nombres sospechosos de las dependencias que agregó la tarea (tablero #94,
    etapa 1). Un proyecto solo_local no consulta OSV: hasta los nombres de sus paquetes se quedan aquí.
    Si la revisión misma falla, se dice y se sigue: la aprobación sigue siendo del dueño."""
    from . import dependencias_seguras
    solo_local = privacidad(ruta=t.get("repo") or "")[1] == "solo_local"
    try:
        return dependencias_seguras.revisar(nuevas, consultar_red=not solo_local,
                                            directorio=t.get("directorio") or None)["alertas"]
    except Exception as e:  # noqa: BLE001 — una revisión rota no debe impedir ver el pedido de aprobación
        return [f"no se pudieron revisar ({type(e).__name__}): revísalas a mano"]


def verificacion_en_curso(tid: int, con=None) -> dict | None:
    """La corrida de la tarea que sigue «corriendo» y es reciente: la de una verificación en marcha.
    delegar_correr deja la tarea «por revisar» y solo después corre su verificación completa (5-9 min);
    mientras esa corrida vive no se debe integrar (tablero #80). Una corrida 'corriendo' más vieja que
    VIGENCIA_CORRIDA_S quedó colgada por un cierre de la app y no cuenta. None si no hay."""
    con = con or registro.conectar()
    for corrida in registro.corridas(con, tid):
        if corrida.get("estado") != "corriendo":
            continue
        inicio = corrida.get("inicio") or ""
        try:
            edad = time.time() - datetime.fromisoformat(inicio).timestamp()
        except (TypeError, ValueError):
            continue
        if edad < VIGENCIA_CORRIDA_S:
            return corrida
    return None


def integrar(tid: int, aprobar_dependencias: bool = False, aceptar_posibles_secretos: bool = False) -> dict:
    """Fusiona la tarea en la rama de integración neutron/dev (el proyecto real no cambia) y
    corre ahí la verificación, para ver que todo lo aprobado funciona junto."""
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t or not t.get("rama"):
        raise ValueError("Esa tarea no tiene un worktree que integrar (ya se integró, se descartó o se reintentó).")
    if t["estado"] in ("en_curso", "pausada"):
        raise ValueError(f"La tarea está {t['estado'].replace('_', ' ')}: termínala o descártala antes.")
    en_curso = verificacion_en_curso(tid, con)
    if en_curso:
        inicio = en_curso.get("inicio") or ""
        desde = f"desde las {inicio[11:16]}" if len(inicio) >= 16 else ""
        raise ValueError("La verificación de la tarea sigue corriendo"
                         + (f" ({desde})" if desde else "")
                         + f": espera a que termine con esperar_tarea({tid}) y vuelve a integrar.")
    nuevas = _dependencias_nuevas(t)
    if nuevas and not aprobar_dependencias:
        alertas = alertas_dependencias(t, nuevas)
        raise ValueError("La tarea agrega dependencias nuevas, que ejecutan código de terceros al instalarse: "
                         f"{', '.join(nuevas)}."
                         + (" Alertas: " + "; ".join(alertas) + "." if alertas else " Sin alertas en OSV.")
                         + " Revísalas y apruébalas para integrar.")
    secretos = _secretos_de_la_tarea(t["directorio"], t.get("base") or "")
    if secretos and not aceptar_posibles_secretos:
        raise ValueError(_mensaje_secretos(secretos))
    impacto = impacto_de_tarea(t)
    cumplio = contrato_de_tarea(tid)
    proyecto = proyecto_de_ruta(t["repo"])[0]
    archivos = aislamiento.integrar_en_dev(t["repo"], proyecto, t["directorio"], t["rama"],
                                           f"{t['titulo']} (Neutron, tarea {tid}, {t['modelo']})")
    dev = str(aislamiento.ruta_dev(proyecto))
    registro.actualizar_tarea(con, tid, rama=None, directorio=dev,
                              estado="correcta" if t["estado"] == "por_revisar" else t["estado"])
    registro.evento(con, tid, f"⤵ integrada en dev ({aislamiento.DEV}): {', '.join(archivos)[:200]}"
                    + (f" · dependencias aprobadas: {', '.join(nuevas)}" if nuevas else ""))
    if secretos:
        registro.evento(con, tid, "⚠ integrada con posibles secretos aceptados: "
                        + "; ".join(f"{s['archivo']}:{s['linea']}" for s in secretos))
    if impacto and impacto["nivel"] != "bien":
        registro.evento(con, tid, "⚠ impacto: " + impacto["texto"].splitlines()[0][:300])
    if cumplio and cumplio["nivel"] != "bien":
        registro.evento(con, tid, "⚠ contrato: " + cumplio["texto"].splitlines()[0][:300])
    comando = verificacion_de(dev)
    v = correr(tid, comando) if comando else None  # todo lo aprobado, junto
    if v and v["estado"] == "fallo":
        _aprender(tid, t, v)
    return {"archivos": archivos, "dev": dev, "verificacion": v, "dependencias": nuevas, "impacto": impacto,
            "contrato": cumplio}


def contrato_de_tarea(tid: int) -> dict | None:
    """¿El ejecutor cumplió su contrato? (contrato.de_tarea, sin modelo; tablero #134). Al integrar o a pedido.
    None si no se pudo revisar (no frena: lo deciden las pruebas y quien revisa)."""
    from . import contrato
    try:
        r = contrato.de_tarea(tid)
    except Exception:  # noqa: BLE001
        return None
    r["texto"] = contrato.texto(r)
    return r


def impacto_de_tarea(t: dict) -> dict | None:
    """Qué le puede romper la tarea al resto del proyecto (impacto.de_cambio sobre su diff, sin modelo; tablero #133).
    Solo se calcula al integrar o cuando se pide: nada de fondo. None si no se pudo (se dice en el evento, no frena)."""
    from . import impacto as impacto_mod
    if not t.get("directorio") or not t.get("base") or not Path(t["directorio"]).is_dir():
        return None
    try:
        r = impacto_mod.de_cambio(t["directorio"], t["base"])
    except Exception:  # noqa: BLE001 — un análisis roto no debe impedir integrar: lo deciden las pruebas
        return None
    r["texto"] = impacto_mod.texto_cambio(r)
    return r


def _secretos_de_la_tarea(directorio: str, base: str) -> list[dict]:
    """Los secretos que la tarea agrega, solo en las líneas nuevas de su diff contra `base`
    (los que ya estaban en la base no cuentan). Archivos binarios: se saltan. Incluye archivos
    nuevos sin commit. Cada hallazgo trae el número de línea en el archivo final."""
    if not base or not directorio:
        return []
    from . import impacto
    hallazgos = []
    for archivo, lineas in impacto.lineas_agregadas(directorio, base).items():
        hallazgos += auditoria.buscar_secretos_en_lineas(lineas, archivo)
    return hallazgos


def _mensaje_secretos(secretos: list[dict]) -> str:
    """Qué decirle a una persona que no programa: dónde está cada secreto y qué hacer, sin el secreto."""
    sitios = "; ".join(f"{s['archivo']}:{s['linea']} ({s['tipo']})" for s in secretos)
    return ("La tarea agrega líneas con posibles secretos, que no deben quedar en el código "
            "(regla 3 de desarrollo-seguro): " + sitios + ". Sácalo a .env y vuelve a pedirlo; "
            "si es un ejemplo falso, integra con aceptar_posibles_secretos=True.")



# ---- Pedidos del dueño, pausar, retomar y esperar ----------------------------------------

PLANTILLA_PEDIDO = """Pedido del dueño desde el panel de Neutron ({modo}):

{texto}

Reglas:
- {reglas}
- Responde en español, claro y al grano. Al terminar, resume en pocas líneas qué {hiciste}.
"""


def pedir(proyecto: str, texto: str, modo: str = "desarrollo", modelo: str = "", llevar: bool = True) -> int:
    """Un pedido del dueño. «informacion»: lee el proyecto y responde sin cambiar nada.
    «desarrollo»: trabaja en su worktree; queda esperando la revisión de Claude. Con `llevar` (la casilla,
    marcada por defecto), al quedar revisado llega solo al proyecto (llevar_si_pidio)."""
    conf = proyectos().get(proyecto)
    if not conf:
        raise ValueError(f"No hay un proyecto «{proyecto}» registrado.")
    if modo not in ("informacion", "desarrollo"):
        raise ValueError("El modo es «informacion» o «desarrollo».")
    texto = texto.strip()
    if len(texto) < 10:
        raise ValueError("Cuéntale un poco más a Neutron qué necesitas (al menos una frase).")
    verif = conf.get("verificacion", "")
    reglas = ("No cambies ningún archivo: solo lee y explica." if modo == "informacion" else
              "Trabaja solo en esta carpeta. Si cambias código, agrega o actualiza sus tests"
              + (f" y verifica con: {verif}" if verif else ""))
    espec = PLANTILLA_PEDIDO.format(modo="idea o información" if modo == "informacion" else "desarrollo",
                                    texto=texto, reglas=reglas,
                                    hiciste="encontraste" if modo == "informacion" else "hiciste")
    titulo = ("❓ " if modo == "informacion" else "🛠 ") + texto.splitlines()[0][:90]
    tid = delegar_inicio(conf["ruta_abs"], espec, titulo, modelo, origen="dueno", modo=modo)
    if modo == "desarrollo" and llevar:
        registro.actualizar_tarea(registro.conectar(), tid, llevar=1)
    return tid


def pausar(tid: int) -> None:
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t or t["estado"] != "en_curso":
        raise ValueError("Solo se pausa una tarea en curso.")
    registro.actualizar_tarea(con, tid, estado="pausada")  # antes de abortar: así se sabe que no es un fallo
    registro.evento(con, tid, "⏸ pausando…")
    if t["sesion"]:
        opencode.abortar(t["sesion"], t["directorio"])


def preparar_retomar(tid: int, nota: str = "") -> int:
    """Sigue una tarea pausada: mismo worktree y mismo modelo, partiendo de lo que ya hizo."""
    t = registro.tarea(registro.conectar(), tid)
    if not t or t["estado"] != "pausada":
        raise ValueError("Solo se retoma una tarea pausada.")
    return preparar_reintento(tid, t["modelo"], ("Se pausó a medias: retoma donde quedó. " + nota).strip())


def paquete(tid: int) -> dict:
    """Lo que Claude necesita para retomar una tarea sin depender de su conversación."""
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t:
        raise ValueError(f"No hay una tarea {tid}.")
    corrida = next(iter(registro.corridas(con, tid)), None)
    return {
        "tarea_id": tid, "titulo": t["titulo"], "proyecto": t["proyecto"], "origen": t.get("origen") or "claude",
        "modo": t.get("modo") or "desarrollo", "estado": t["estado"], "modelo": t["modelo"], "intento": t["intento"],
        "objetivo": (t["especificacion"] or "").split(MARCA_INTENTO)[0][:1500], "rama": t.get("rama"),
        "carpeta": t["directorio"], "respuesta": (t["resumen"] or "")[:3000],
        "archivos": json.loads(t["archivos"]) if t.get("archivos") else [],
        "dependencias_nuevas": dependencias(tid),
        "verificacion": {k: corrida[k] for k in ("comando", "estado", "codigo")} | {"final": corrida["salida"][-1500:]}
        if corrida else None,
        "eventos": [f"{e['hora']} {e['texto']}" for e in registro.eventos(con, tid)[-10:]],
        "costo_usd": t["costo_usd"],
        "pregunta": t.get("notas") if t["estado"] == "pregunta" else None,
        "artefactos": artefactos.para_paquete(tid, con),
        "tipo": t["tipo"], "diff": (t.get("diff") or "")[:6000],
        "ubicacion": ubicacion(tid, con),
    }


def esperar(tid: int, max_s: int = 480) -> dict:
    """Espera a que la tarea deje de estar en curso y a que termine su verificación (si sigue
    corriendo), o vence max_s; devuelve su paquete."""
    fin = time.time() + max_s
    while time.time() < fin:
        con = registro.conectar()
        if registro.tarea(con, tid)["estado"] not in ("en_curso", "en_cola") and not verificacion_en_curso(tid, con):
            break
        time.sleep(3)
    return paquete(tid)


# ---- Dónde está el trabajo (pedido del dueño, 2026-10-26: «lo hizo en dev y no lo veo») ----------
# Las cuatro estaciones, con nombres para personas (crítica de ChatGPT, 2026-10-26).
ESTACIONES = {"en_pruebas": "En pruebas", "listo": "Listo para incorporar", "en_proyecto": "En tu proyecto",
              "publicado": "Publicado"}
SIGUIENTE = {"en_pruebas": "Pruébalo en el Laboratorio y márcalo «Sirve» (o que Claude lo revise).",
             "listo": "Tráelo a tu proyecto cuando quieras: «Traer a mi proyecto».",
             "en_proyecto": "Ya está en tu carpeta. Publícalo cuando quieras (Proyectos).",
             "publicado": "Ya está funcionando en producción."}


def ubicacion(tid: int, con=None) -> dict | None:
    """En qué estación está el trabajo de una tarea, en qué carpeta y qué falta. None si la tarea no
    produce archivos (una consulta, un pedido de información)."""
    con = con or registro.conectar()
    t = registro.tarea(con, tid)
    if not t or t["tipo"] not in ("codigo", "relevo") or t.get("modo") == "informacion":
        return None
    repo = t.get("repo") or perfil(t["proyecto"]).get("ruta_abs") or ""
    directorio = t.get("directorio") or ""
    if t["estado"] == "descartada":
        return {"estacion": "descartada", "etiqueta": "Descartada", "carpeta": None,
                "siguiente": "Se borró su copia: tu proyecto no cambió."}
    if t["tipo"] == "relevo":  # donde trabajó quien lo entregó: el proyecto, la zona de pruebas o una copia
        estacion = ("en_proyecto" if directorio and repo and Path(directorio) == Path(repo)
                    else "listo" if directorio.endswith("-dev") else "en_pruebas")
        carpeta = directorio
    elif t.get("rama") and directorio and Path(directorio).is_dir():
        estacion, carpeta = "en_pruebas", directorio
    elif t.get("commit_proyecto") or directorio.endswith("-dev"):
        if not t.get("commit_proyecto") and repo and _es_mia(t, aislamiento.tareas_en_dev(repo)):
            estacion, carpeta = "listo", directorio if directorio.endswith("-dev") else str(aislamiento.ruta_dev(t["proyecto"]))
        else:
            estacion, carpeta = "en_proyecto", repo
            publicada = _publicada(t, repo)
            if publicada:
                estacion, carpeta = "publicado", publicada
    else:
        return {"estacion": "sin_copia", "etiqueta": "Sin copia", "carpeta": None,
                "siguiente": "Su trabajo pasó a un reintento o no llegó a hacerse: mira la tarea más nueva."}
    return {"estacion": estacion, "etiqueta": ESTACIONES[estacion], "carpeta": carpeta, "siguiente": SIGUIENTE[estacion]}


def _es_mia(t: dict, pendientes: dict[int, str]) -> bool:
    """¿Este commit pendiente en dev es de ESTA tarea? Número y título: el número solo no basta, porque
    cada equipo numera sus tareas (en la oficina, la 34 era otra tarea que la del commit del portátil)."""
    titulo = pendientes.get(t["id"])
    return bool(titulo) and titulo.strip()[:40] == (t.get("titulo") or "").strip()[:40]


def _publicada(t: dict, repo: str) -> str | None:
    """Si el commit con que la tarea llegó al proyecto ya está en la versión de producción, dónde vive."""
    if not t.get("commit_proyecto"):
        return None
    from . import produccion  # aquí: produccion no importa laboratorio, pero así no hay ciclo posible
    f = produccion.funcionando(t["proyecto"])
    if not f or not f.get("commit"):
        return None
    r = procesos.correr(["git", "-C", repo, "merge-base", "--is-ancestor", t["commit_proyecto"], f["commit"]],
                       capture_output=True)
    return f["destino"] if r.returncode == 0 else None


def llevar_si_pidio(tid: int) -> None:
    """La casilla «Cuando esté revisado, déjalo en mi proyecto»: al marcarla «Sirve» (el dueño o Claude),
    la integra en dev (tests ahí) y la trae al proyecto con su commit. Lo que falle queda en la bitácora."""
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t or not t.get("llevar") or t["tipo"] != "codigo" or t.get("modo") == "informacion":
        return
    try:
        if t.get("rama"):
            r = integrar(tid)
            v = r.get("verificacion")
            if v and v["estado"] != "paso":
                registro.evento(con, tid, f"⚠ no se trajo a tu proyecto: en la zona de pruebas los tests terminaron "
                                f"«{v['estado']}». Revísalo en el Laboratorio.")
                return
        from . import produccion
        produccion.llevar(t["proyecto"])  # deja el «📍 quedó en tu proyecto» de cada tarea traída
    except (ValueError, RuntimeError) as e:
        registro.evento(con, tid, f"⚠ no se pudo traer a tu proyecto: {e}"[:400])


def llevar_si_pidio_en_fondo(tid: int) -> None:
    threading.Thread(target=llevar_si_pidio, args=(tid,), daemon=True, name=f"llevar-{tid}").start()


def pendientes() -> list[dict]:
    """Lo que espera a Claude: tareas por revisar o pausadas, y respuestas a pedidos del dueño sin ver."""
    con = registro.conectar()
    filas = con.execute("SELECT id FROM tareas WHERE (tipo = 'codigo' AND (estado IN ('por_revisar', 'pausada', 'pregunta') "
                        "OR (estado = 'respondida' AND origen = 'dueno' AND aprobada IS NULL))) "
                        "OR (tipo = 'relevo' AND estado = 'por_revisar') "
                        "ORDER BY id DESC LIMIT 30").fetchall()
    return [paquete(f["id"]) for f in filas]


def entregar(proyecto: str, resumen: str, pendiente: str = "", ruta: str = "", origen: str = "dueno") -> int:
    """Relevo (plan del Laboratorio, §3.8): lo que se avanzó sin Claude queda como una tarea
    «por revisar» con su resumen, lo que falta y los cambios sin commit de la carpeta, para que
    Claude lo revise con pendientes() en vez de reconstruirlo leyendo. No integra nada."""
    if not resumen.strip():
        raise ValueError("Escribe qué se hizo: es lo que Claude va a leer primero.")
    carpeta = Path(ruta).resolve() if ruta else Path(perfil(proyecto).get("ruta_abs") or "")
    if not ruta and not perfil(proyecto):
        raise ValueError(f"No hay un proyecto registrado llamado {proyecto!r}: da la 'ruta'.")
    con = registro.conectar()
    # El resumen va una sola vez (como «respuesta»); el objetivo es lo que falta. En el primer
    # relevo real (tarea 50) el texto salía dos veces en pendientes().
    tid = registro.nueva_tarea(con, proyecto=proyecto, tipo="relevo", ejecutor=origen,
                               titulo="Relevo: " + resumen.strip().splitlines()[0][:100],
                               especificacion="Falta:\n" + (pendiente.strip() or "(no lo dijo)"),
                               directorio=str(carpeta), estado="por_revisar")
    registro.actualizar_tarea(con, tid, origen=origen, resumen=resumen.strip(), modo="relevo")
    if (carpeta / ".git").exists():
        git = lambda *a: procesos.correr(["git", "-C", str(carpeta), *a], capture_output=True, text=True,
                                        encoding="utf-8", errors="replace").stdout
        lineas = [l for l in git("status", "--porcelain", "--untracked-files=all").splitlines() if l]
        diff = git("diff", "HEAD", "--stat") + "\n" + git("diff", "HEAD")
        registro.actualizar_tarea(con, tid, archivos=json.dumps([l[3:] for l in lineas], ensure_ascii=False),
                                  diff=_recortar(diff), base=git("rev-parse", "HEAD").strip() or None)
        registro.evento(con, tid, f"📦 relevo de {origen}: {len(lineas)} archivo(s) con cambios sin commit "
                        f"en la rama {git('branch', '--show-current').strip() or '¿?'}")
        try:
            hechos = artefactos.detectar(tid, con)
            if hechos:
                registro.evento(con, tid, f"🧪 {len(hechos)} artefacto(s) para probar")
        except (OSError, ValueError):
            pass
    else:
        registro.evento(con, tid, f"📦 relevo de {origen} (la carpeta no es git: sin diff)")
    return tid


def descartar(tid: int) -> None:
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t or not t.get("rama"):
        raise ValueError("Esa tarea no tiene un worktree que descartar.")
    if t["estado"] == "en_curso":
        raise ValueError("La tarea sigue en curso: abórtala primero.")
    aislamiento.descartar(t["repo"], t["directorio"], t["rama"])
    registro.actualizar_tarea(con, tid, rama=None, estado="descartada" if t["estado"] == "por_revisar" else t["estado"])
    registro.evento(con, tid, "🗑 descartada: se borraron su worktree y su rama; el proyecto no cambió")


def _matar(proceso: subprocess.Popen) -> None:
    """Con shell=True, kill() solo mata al cmd: taskkill se lleva el árbol entero."""
    procesos.correr(["taskkill", "/F", "/T", "/PID", str(proceso.pid)], capture_output=True)


def _memoria_de(directorio) -> int | None:
    """Tope de memoria de la jaula para esta carpeta: el de Android si el proyecto lo es (Gradle necesita 2-3 GB),
    None para que Jaula use su límite de siempre."""
    try:
        from . import ecosistemas
        if any(d.ecosistema == "android" for d in ecosistemas.detectar(directorio)):
            return int(CONFIG["android"]["memoria_mb"])
    except (OSError, KeyError, TypeError, ValueError):
        return None
    return None


def correr(tid: int, comando: str = "", tiempo_max_s: int = 1200, red: bool = False) -> dict:
    """Corre un comando en la carpeta de la tarea, dentro de la jaula (puente/jaula.py), y
    guarda la salida mientras sale (el panel la muestra en vivo). Sin comando, la
    verificación del proyecto. red=True deja salir a internet (p. ej. para instalar algo).

    El tope por defecto era 300 s, pero la verificación de este proyecto sola tarda ~4 min
    (medido 2026-10-28): con 300 s la verificación en dev quedó «tiempo» aunque las pruebas
    pasaban. 1200 s deja aire para pytest + pyflakes sin colgar una corrida para siempre."""
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t or not t["directorio"] or not Path(t["directorio"]).is_dir():
        raise ValueError("Esa tarea no tiene una carpeta donde correr.")
    comando = (comando or verificacion_de(t["directorio"])).strip()
    if not comando:
        raise ValueError("El proyecto no tiene comando de verificación: escribe el comando a correr.")
    cid = registro.nueva_corrida(con, tid, comando)
    registro.evento(con, tid, f"▶ corriendo{' (con internet)' if red else ''}: {comando[:90]}")
    inicio, salida, ultimo = time.time(), [], 0.0
    args = dict(cwd=t["directorio"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", env=jaula.entorno(tid, red),
                creationflags=subprocess.CREATE_NO_WINDOW)
    memoria = _memoria_de(t["directorio"])
    if memoria:  # solo un proyecto Android recibe Java, el SDK y la caché de Gradle: Python, Rust y los demás, igual
        from . import android
        args["env"] = android.entorno(args["env"])
    try:
        caja = jaula.Jaula(memoria)
        p = caja.lanzar(comando, **args)
    except OSError as e:  # sin jaula, pero igual sin llaves, sin red y escribiendo en su carpeta
        registro.evento(con, tid, f"ojo: no se pudo crear la jaula ({e}); corre sin límite de memoria ni de procesos")
        caja, p = None, procesos.lanzar(comando, shell=True, **args)
    vencio = threading.Event()
    reloj = threading.Timer(tiempo_max_s, lambda: (vencio.set(), caja.matar() if caja else _matar(p)))
    reloj.start()
    # La salida se lee en otro hilo: si el comando deja un hijo vivo con la tubería abierta, leer
    # aquí bloquearía hasta el tiempo máximo. Se espera al proceso principal y luego se cierra la
    # jaula, que mata a los rezagados y libera la tubería (medido el 2026-10-23: 31 s → al instante).
    lector = threading.Thread(target=lambda: salida.extend(p.stdout), daemon=True)
    lector.start()
    while p.poll() is None:
        time.sleep(0.5)
        if time.time() - ultimo > 1:  # SQLite: se escribe solo desde este hilo
            registro.actualizar_corrida(con, cid, salida=_recortar("".join(salida)))
            ultimo = time.time()
    codigo = p.returncode
    reloj.cancel()
    if caja:
        caja.cerrar()  # «matar al cerrar»: lo que dejó corriendo en segundo plano muere aquí
    lector.join(10)
    jaula.limpiar(tid)
    segundos = round(time.time() - inicio, 1)
    estado = "tiempo" if vencio.is_set() else ("paso" if codigo == 0 else "fallo")
    texto = _recortar("".join(salida))
    registro.actualizar_corrida(con, cid, fin=registro.ahora(), estado=estado, codigo=codigo,
                                segundos=segundos, salida=texto)
    registro.evento(con, tid, {"paso": "✓ pasó", "fallo": "✗ falló", "tiempo": "✗ se pasó del tiempo"}[estado]
                    + f" en {segundos} s: {comando[:80]}")
    return {"corrida_id": cid, "comando": comando, "estado": estado, "codigo": codigo,
            "segundos": segundos, "salida": texto}


def correr_en_fondo(tid: int, comando: str = "", red: bool = False) -> None:
    threading.Thread(target=correr, args=(tid, comando), kwargs={"red": red}, daemon=True).start()


def _relevo(con, t: dict) -> str:
    """Lo que el modelo anterior ya averiguó, para que el siguiente no empiece de cero (2026-11-10): cada bajada
    de escalón volvía a leer el proyecto entero. Qué archivos cambió, qué dijo al terminar y por dónde anduvo."""
    lineas = []
    try:
        cambiados = json.loads(t.get("archivos") or "[]")
    except ValueError:
        cambiados = []
    if cambiados:
        lineas.append("Archivos que ya cambió: " + ", ".join(cambiados[:15]))
    resumen = (t.get("resumen") or "").strip()
    if resumen:
        lineas.append("Lo que dijo al terminar:\n" + resumen[:1200])
    vistos = []
    for e in registro.eventos(con, t["id"]):
        m = re.match(r"(leyó|editó|escribió) (\S+)", e["texto"])
        if m and m.group(2) not in vistos:
            vistos.append(m.group(2))
    if vistos:
        lineas.append("Archivos que ya abrió (lo que buscas está ahí; no hace falta recorrer el proyecto): "
                      + ", ".join(vistos[-12:]))
    return ("Relevo del intento anterior:\n" + "\n".join(lineas) + "\n") if lineas else ""


def preparar_reintento(tid: int, modelo: str = "", nota: str = "") -> int:
    """Nueva tarea con la misma especificación, lo que falló la última vez y la
    nota de quien revisó. Parte de los cambios que ya están en la carpeta."""
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t or t["tipo"] != "codigo":
        raise ValueError("Solo se reintentan tareas de código.")
    if t["estado"] == "en_curso":
        raise ValueError("La tarea sigue en curso.")
    modelo = modelo or CONFIG["opencode"].get("escalar_a") or t["modelo"]
    extra = (f"{MARCA_INTENTO}: tarea {tid} con {t['modelo']}\n"
             "Sus cambios siguen en la carpeta: corrígelos o complétalos, no empieces de cero.\n"
             + _relevo(con, t))
    ultima = next(iter(registro.corridas(con, tid)), None)
    if ultima and ultima["estado"] != "corriendo":
        extra += (f"Al correr `{ultima['comando']}` terminó «{ultima['estado']}» (código {ultima['codigo']}). "
                  f"Final de la salida:\n```\n{ultima['salida'][-3000:]}\n```\n")
    if nota.strip().startswith("Reintento automático"):
        anterior = t["especificacion"].split(MARCA_INTENTO, 1)[-1]
        indicaciones = anterior.split("\nIndicación de quien revisó: ")[1:]
        humanas = [texto.strip() for texto in indicaciones
                   if not texto.strip().startswith("Reintento automático")]
        if humanas:
            extra += f"\nIndicación de quien revisó: {humanas[-1]}\n"
    if nota.strip():
        extra += f"\nIndicación de quien revisó: {nota.strip()}\n"
    base = t["especificacion"].split(MARCA_INTENTO)[0]  # los intentos no se acumulan
    nuevo = delegar_inicio(t.get("repo") or t["directorio"], base + extra, t["titulo"], modelo,
                           intento=(t["intento"] or 1) + 1, continuar_de=t,
                           origen=t.get("origen") or "claude", modo=t.get("modo") or "desarrollo")
    if t["estado"] in ("por_revisar", "pausada", "pregunta"):
        pausada = t["estado"] in ("pausada", "pregunta")
        registro.actualizar_tarea(con, tid, estado="retomada" if pausada else "fallida",
                                  notas=f"{'Retomada' if pausada else 'Reintentada'} en la tarea {nuevo} con {modelo}")
    registro.evento(con, tid, f"{'retomada' if t['estado'] == 'pausada' else 'reintentada'} en la tarea {nuevo} con {modelo}")
    return nuevo


def reintentar_en_fondo(tid: int, modelo: str = "", nota: str = "") -> int:
    nuevo = preparar_reintento(tid, modelo, nota)
    threading.Thread(target=delegar_correr, args=(nuevo,), daemon=True).start()
    return nuevo


# ---- Qué está haciendo Neutron ahora (el dueño, 2026-11-10: «no logro verlo… ni sé si está haciendo algo») ----

def _hace_s(hora: str, ahora: datetime) -> int:
    """Segundos desde un evento, que solo guarda HH:MM:SS (si da negativo, fue ayer)."""
    try:
        h, m, s = (int(x) for x in hora.split(":"))
    except ValueError:
        return 0
    d = (ahora.hour * 3600 + ahora.minute * 60 + ahora.second) - (h * 3600 + m * 60 + s)
    return d if d >= 0 else d + 86400


def actividad(ahora: datetime | None = None) -> dict:
    """Lo que el panel muestra siempre arriba: cada tarea que Neutron tiene entre manos, en qué va (trabajando,
    probando o en fila), con qué modelo, desde cuándo y cuál fue su último movimiento, en palabras simples."""
    ahora = ahora or datetime.now()
    con = registro.conectar()
    tareas, en_fila = [], 0
    for t in registro.tareas(con, 40):
        fase = ""
        if t["estado"] == "en_cola":
            en_fila += 1
            continue
        if t["estado"] == "en_curso":
            fase = "trabajando"
        elif t["estado"] in ("por_revisar", "correcta") and verificacion_en_curso(t["id"], con):
            fase = "probando"
        if not fase:
            continue
        eventos = registro.eventos(con, t["id"])
        ultimo = eventos[-1] if eventos else {"hora": "", "texto": ""}
        quieto = _hace_s(ultimo["hora"], ahora) if ultimo["hora"] else 0
        try:
            lleva = max(0, int((ahora - datetime.fromisoformat(t["creada"])).total_seconds()))
        except (TypeError, ValueError):
            lleva = 0
        frase = ("corriendo las pruebas" if fase == "probando"
                 else "pensando" if quieto > 20 else "trabajando")
        tareas.append({"id": t["id"], "titulo": t["titulo"] or "", "proyecto": t["proyecto"] or "",
                       "modelo": t["modelo"] or "", "fase": fase, "frase": frase, "lleva_s": lleva,
                       "ultimo": (ultimo["texto"] or "")[:140], "quieto_s": quieto,
                       "pidio": clientes.etiqueta(llamados.quien_de_tarea(t))})
    return {"tareas": tareas, "en_fila": en_fila, "ocupado": bool(tareas or en_fila)}
