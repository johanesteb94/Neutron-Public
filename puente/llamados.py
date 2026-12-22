"""Bitácora de llamados (tablero #113): cada vez que algo invoca a una IA queda un renglón.

Quién llamó (claude por el MCP, opencode por el MCP, el panel, o neutron solo), a quién (el agente del
directorio: OpenCode, Revisor de criterios, Cuaderno de lecciones, un vigilante, Investigador, Asesores web,
Ollama, NVIDIA…), con qué modelo, para qué (tarea N o herramienta), cuándo empezó, cuánto duró y cómo
terminó. La oficina del panel (`/oficina`) la lee por `/api/llamados` para mostrar quién convoca a quién, y
sirve de materia prima al centro de conocimiento (#95, etapa 3).

Un llamado es un TRABAJO, no cada mensaje al modelo: «revisar los criterios de la tarea 12» es uno aunque
el revisor hable con gemma cuatro veces. La bitácora nunca tumba el trabajo que anota: si SQLite falla, se
sigue sin anotar.

Quién llama se resuelve así: lo que se pasa explícito (`quien=`) > el contexto (`como("neutron")`, que
también viaja a los hilos con `con_quien`) > el origen del proceso (`fijar_origen`: el MCP pone claude u
opencode al arrancar, el panel pone panel). Lo automático (lecciones, criterios, vigilantes con reloj) va
como «neutron».
"""

import contextlib
import contextvars
import logging
import os
from datetime import datetime, timedelta

from . import clientes, registro

log = logging.getLogger(__name__)

# Quién puede llamar: los clientes MCP que se reconocen (puente/clientes.py) más el panel y neutron solo.
QUIENES = tuple(clientes.CONOCIDOS)
ESTADOS = ("en_curso", "ok", "fallo", "sin_cierre")
# Un llamado abierto hace más de esto se da por perdido (el proceso que lo anotó se cerró sin cerrarlo).
SIN_CIERRE_H = 3
CONSERVAR = 5000   # renglones; los más viejos se borran de vez en cuando
TEXTO_MAX = 300
RUTA = None   # None: la base de tareas (datos/tareas.db). Las pruebas la cambian por una temporal.

ESQUEMA = """
CREATE TABLE IF NOT EXISTS llamados (
  id INTEGER PRIMARY KEY, inicio TEXT, fin TEXT, segundos REAL,
  quien TEXT, a_quien TEXT, modelo TEXT, para TEXT, tarea_id INTEGER, proyecto TEXT,
  estado TEXT DEFAULT 'en_curso', resultado TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS llamados_inicio ON llamados (inicio);
CREATE TABLE IF NOT EXISTS usos_mcp (
  id INTEGER PRIMARY KEY, inicio TEXT, herramienta TEXT, quien TEXT, cliente TEXT,
  segundos REAL, estado TEXT, proyecto TEXT
);
CREATE INDEX IF NOT EXISTS usos_mcp_inicio ON usos_mcp (inicio);
CREATE TABLE IF NOT EXISTS conexiones_mcp (
  id INTEGER PRIMARY KEY, inicio TEXT, quien TEXT, cliente TEXT, pid INTEGER, proceso REAL
);
"""

_origen = "neutron"
_quien: contextvars.ContextVar[str | None] = contextvars.ContextVar("neutron_quien_llama", default=None)
_abierto: contextvars.ContextVar[str | None] = contextvars.ContextVar("neutron_llamado_abierto", default=None)


def fijar_origen(quien: str) -> None:
    """Quién llama por omisión en este proceso (servidor_mcp: claude u opencode; panel: panel)."""
    global _origen
    _origen = _normal(quien)


def _normal(quien: str | None) -> str:
    q = (quien or "").strip().lower()
    return q if q in QUIENES else "neutron"


def quien_llama() -> str:
    return _quien.get() or _origen


@contextlib.contextmanager
def como(quien: str):
    """Todo lo que se llame dentro de este bloque (en este hilo) cuenta como llamado por 'quien'."""
    marca = _quien.set(_normal(quien))
    try:
        yield
    finally:
        _quien.reset(marca)


def con_quien(quien: str, funcion, *args, **kwargs):
    """Corre funcion(*args) como 'quien': para pasar el que llama a un hilo (los hilos no heredan el contexto)."""
    with como(quien):
        return funcion(*args, **kwargs)


def quien_de_tarea(t: dict) -> str:
    """El origen guardado en una tarea (claude, codex, chatgpt…; dueno = pedida desde el panel)."""
    origen = (t or {}).get("origen") or ""
    return "panel" if origen == "dueno" else _normal(origen)


def _conectar(con=None):
    con = con or registro.conectar(RUTA)
    con.executescript(ESQUEMA)
    # 2026-11-19: el proceso que abrió el llamado. Si ya no existe (se cerró la sesión de Claude con un hilo dentro),
    # el llamado no puede seguir «trabajando»: el panel mostró la guía en curso 56 min con la GPU en 0 %.
    if "pid" not in {c[1] for c in con.execute("PRAGMA table_info(llamados)")}:
        con.execute("ALTER TABLE llamados ADD COLUMN pid INTEGER")
        con.commit()
    return con


def _vivo(pid) -> bool:
    if not pid:
        return True   # los de antes de la columna: se juzgan solo por el tiempo
    try:
        import psutil
        return psutil.pid_exists(int(pid))
    except Exception:  # noqa: BLE001 — sin saberlo, no se da por muerto
        return True


def _corto(texto, tope: int = TEXTO_MAX) -> str:
    texto = " ".join(str(texto or "").split())
    return texto if len(texto) <= tope else texto[:tope - 1] + "…"


def abrir(a_quien: str, para: str, modelo: str = "", tarea_id: int | None = None, proyecto: str = "",
          quien: str | None = None, con=None) -> int:
    """Anota que empezó un llamado y devuelve su número (0 si no se pudo anotar: el trabajo sigue igual)."""
    try:
        con = _conectar(con)
        cur = con.execute(
            "INSERT INTO llamados (inicio, quien, a_quien, modelo, para, tarea_id, proyecto, estado, pid)"
            " VALUES (?,?,?,?,?,?,?, 'en_curso', ?)",
            (registro.ahora(), _normal(quien) if quien else quien_llama(), _corto(a_quien, 80), _corto(modelo, 80),
             _corto(para), tarea_id, _corto(proyecto, 80), os.getpid()))
        con.commit()
        nid = cur.lastrowid
        if nid % 200 == 0:
            con.execute("DELETE FROM llamados WHERE id <= ?", (nid - CONSERVAR,))
            con.commit()
        return nid
    except Exception as e:  # noqa: BLE001 — la bitácora nunca tumba el trabajo
        log.warning("bitácora de llamados: no se pudo anotar (%s)", e)
        return 0


def cerrar(nid: int, estado: str = "ok", resultado: str = "", con=None) -> None:
    if not nid:
        return
    try:
        con = _conectar(con)
        fila = con.execute("SELECT inicio FROM llamados WHERE id = ?", (nid,)).fetchone()
        if not fila:
            return
        fin = datetime.now()
        segundos = round((fin - datetime.fromisoformat(fila["inicio"])).total_seconds(), 1)
        con.execute("UPDATE llamados SET fin = ?, segundos = ?, estado = ?, resultado = ? WHERE id = ?",
                    (fin.isoformat(timespec="seconds"), segundos, estado if estado in ESTADOS else "ok",
                     _corto(resultado), nid))
        con.commit()
    except Exception as e:  # noqa: BLE001
        log.warning("bitácora de llamados: no se pudo cerrar %s (%s)", nid, e)


@contextlib.contextmanager
def llamado(a_quien: str, para: str, modelo: str = "", tarea_id: int | None = None, proyecto: str = "",
            quien: str | None = None):
    """Anota el llamado mientras dura el bloque. El bloque puede poner nota["resultado"] y nota["estado"]
    ("ok" o "fallo"); si lanza un error, queda «fallo» con el tipo de error y el error sigue su camino."""
    nota = {"estado": "ok", "resultado": ""}
    if _abierto.get() == a_quien:
        # Ya se anota un llamado a este mismo agente (p. ej. una tarea web/chatgpt que por dentro le pregunta a
        # Asesores web): el de adentro es parte del de afuera, no otro llamado.
        yield nota
        return
    nid = abrir(a_quien, para, modelo, tarea_id, proyecto, quien)
    marca = _abierto.set(a_quien)
    try:
        yield nota
    except BaseException as e:
        cerrar(nid, "fallo", f"{type(e).__name__}: {e}")
        raise
    finally:
        _abierto.reset(marca)
    cerrar(nid, nota.get("estado") or "ok", nota.get("resultado") or "")


def recientes(limite: int = 40, desde_id: int = 0, con=None) -> list[dict]:
    """Los últimos llamados, del más nuevo al más viejo. Los abiertos traen 'segundos' contados hasta ahora;
    uno abierto hace más de SIN_CIERRE_H horas sale como «sin_cierre» (se cerró el proceso que lo anotó)."""
    limite = max(1, min(int(limite or 40), 500))
    con = _conectar(con)
    filas = con.execute("SELECT * FROM llamados WHERE id > ? ORDER BY id DESC LIMIT ?",
                        (int(desde_id or 0), limite)).fetchall()
    ahora = datetime.now()
    salida = []
    for f in filas:
        d = dict(f)
        try:
            inicio = datetime.fromisoformat(d["inicio"])
        except (TypeError, ValueError):
            inicio = ahora
        if d["estado"] == "en_curso":
            if ahora - inicio > timedelta(hours=SIN_CIERRE_H) or not _vivo(d.get("pid")):
                d["estado"] = "sin_cierre"
            else:
                d["segundos"] = round((ahora - inicio).total_seconds(), 1)
        d["hace_s"] = max(0, round((ahora - inicio).total_seconds()))
        salida.append(d)
    return salida


def texto(lista: list[dict] | None = None) -> str:
    """Para el MCP o un registro: una línea por llamado."""
    lista = recientes(20) if lista is None else lista
    marcas = {"en_curso": "⏳", "ok": "✓", "fallo": "✗", "sin_cierre": "?"}
    return "\n".join(
        f"{marcas.get(d['estado'], '·')} {d['inicio'][11:16]} {d['quien']} → {d['a_quien']}"
        + (f" ({d['modelo']})" if d["modelo"] else "") + f": {d['para']}"
        + (f" · {d['segundos']:.0f} s" if d.get("segundos") is not None else "")
        + (f" · {d['resultado']}" if d.get("resultado") else "") for d in lista) or "Aún no hay llamados."


# Uso de herramientas MCP (2026-12-03, medición): cada herramienta que se llama, quién la llamó, cuánto tardó y cómo
# terminó. Sirve para saber qué se usa (y qué sobra en los ~24 mil tokens de esquemas que carga cada cliente) y qué
# es lento. Barato: un INSERT por llamada; nunca tumba la herramienta.
def anotar_uso(herramienta: str, quien: str, cliente: str, segundos: float, estado: str, proyecto: str = "",
               con=None) -> None:
    try:
        con = _conectar(con)
        cur = con.execute("INSERT INTO usos_mcp (inicio, herramienta, quien, cliente, segundos, estado, proyecto)"
                          " VALUES (?,?,?,?,?,?,?)",
                          (registro.ahora(), _corto(herramienta, 60), _normal(quien), _corto(cliente, 60),
                           round(float(segundos), 2), estado if estado in ("ok", "rechazado", "error") else "ok",
                           _corto(proyecto, 80)))
        con.commit()
        if cur.lastrowid % 500 == 0:
            con.execute("DELETE FROM usos_mcp WHERE id <= ?", (cur.lastrowid - 20 * CONSERVAR,))
            con.commit()
    except Exception as e:  # noqa: BLE001 — la medición nunca tumba la herramienta
        log.warning("uso de herramientas: no se pudo anotar (%s)", e)


# Conexiones MCP (2026-12-22): usos_mcp solo anota herramientas USADAS; Codex conectado que aún no llamó ninguna no
# aparecía en ninguna parte. Cada IA que saluda queda aquí con el proceso de su servidor MCP: mientras viva, está
# conectada. `proceso` es la hora de creación del proceso: Windows reutiliza los pid.
def anotar_conexion(quien: str, cliente: str, con=None) -> None:
    try:
        import psutil
        con = _conectar(con)
        con.execute("INSERT INTO conexiones_mcp (inicio, quien, cliente, pid, proceso) VALUES (?,?,?,?,?)",
                    (registro.ahora(), _normal(quien), _corto(cliente, 60), os.getpid(),
                     psutil.Process().create_time()))
        con.execute("DELETE FROM conexiones_mcp WHERE id <= (SELECT MAX(id) FROM conexiones_mcp) - 500")
        con.commit()
    except Exception as e:  # noqa: BLE001 — anotar nunca tumba la conexión
        log.warning("conexiones MCP: no se pudo anotar (%s)", e)


def _proceso_vivo(pid, creado) -> bool:
    try:
        import psutil
        return abs(psutil.Process(int(pid)).create_time() - float(creado)) < 2
    except Exception:  # noqa: BLE001 — ya no existe, o no se puede leer: no se afirma que siga conectada
        return False


def conexiones(dias: int = 30, con=None) -> list[dict]:
    """Las conexiones MCP recientes, de la más nueva a la más vieja, con `viva`: ¿su proceso sigue abierto?"""
    con = _conectar(con)
    desde = (datetime.now() - timedelta(days=max(1, int(dias or 30)))).isoformat(timespec="seconds")
    filas = con.execute("SELECT * FROM conexiones_mcp WHERE inicio >= ? ORDER BY id DESC", (desde,)).fetchall()
    return [dict(f) | {"viva": _proceso_vivo(f["pid"], f["proceso"])} for f in filas]


def quienes_usan(dias: int = 30, con=None) -> list[dict]:
    """Una fila por IA: sesiones abiertas ahora, llamadas en `dias` y la última señal (conexión o llamada)."""
    por: dict[str, dict] = {}

    def fila(quien):
        return por.setdefault(quien, {"quien": quien, "etiqueta": clientes.etiqueta(quien), "veces": 0,
                                      "conectadas": 0, "ultima": ""})
    for c in clientes_vistos(dias, con):
        d = fila(c["quien"])
        d["veces"] += c["veces"]
        d["ultima"] = max(d["ultima"], c["ultima"])
    for c in conexiones(dias, con):
        d = fila(c["quien"])
        d["conectadas"] += c["viva"]
        d["ultima"] = max(d["ultima"], c["inicio"])
    return sorted(por.values(), key=lambda d: (d["conectadas"] > 0, d["ultima"]), reverse=True)


def usos(dias: int = 7, con=None) -> list[dict]:
    """Por herramienta en los últimos `dias`: veces, quiénes, rechazadas, segundos promedio y máximo."""
    con = _conectar(con)
    desde = (datetime.now() - timedelta(days=max(1, int(dias or 7)))).isoformat(timespec="seconds")
    filas = con.execute(
        "SELECT herramienta, COUNT(*) AS veces, GROUP_CONCAT(DISTINCT quien) AS quienes,"
        " SUM(estado != 'ok') AS fallas, ROUND(AVG(segundos), 2) AS promedio_s, MAX(segundos) AS maximo_s"
        " FROM usos_mcp WHERE inicio >= ? GROUP BY herramienta ORDER BY veces DESC", (desde,)).fetchall()
    return [dict(f) for f in filas]


def ultimas_herramientas(quien: str, minutos: int = 30, limite: int = 20, con=None) -> list[str]:
    """Las últimas herramientas que llamó `quien` en los últimos `minutos`, de la más vieja a la más nueva (rumbo)."""
    try:
        con = _conectar(con)
        desde = (datetime.now() - timedelta(minutes=max(1, int(minutos)))).isoformat(timespec="seconds")
        filas = con.execute("SELECT herramienta FROM usos_mcp WHERE quien = ? AND inicio >= ? ORDER BY id DESC LIMIT ?",
                            (_normal(quien), desde, max(1, int(limite)))).fetchall()
        return [f["herramienta"] for f in reversed(filas)]
    except Exception as e:  # noqa: BLE001 — el rumbo nunca tumba la herramienta
        log.warning("rumbo: no se pudo leer usos_mcp (%s)", e)
        return []


def clientes_vistos(dias: int = 30, con=None) -> list[dict]:
    """Los clientes que usaron Neutron: quién, el nombre crudo que mandó, cuántas veces y la última."""
    con = _conectar(con)
    desde = (datetime.now() - timedelta(days=max(1, int(dias or 30)))).isoformat(timespec="seconds")
    filas = con.execute("SELECT quien, cliente, COUNT(*) AS veces, MAX(inicio) AS ultima FROM usos_mcp"
                        " WHERE inicio >= ? GROUP BY quien, cliente ORDER BY ultima DESC", (desde,)).fetchall()
    return [dict(f) | {"etiqueta": clientes.etiqueta(f["quien"])} for f in filas]


def texto_usos(dias: int = 7) -> str:
    lista = usos(dias)
    if not lista:
        return f"Ninguna herramienta usada en {dias} día(s)."
    return "\n".join(f"{u['herramienta']}: {u['veces']} vez/veces · {u['quienes']} · {u['promedio_s']} s prom."
                     f" (máx. {u['maximo_s']} s)" + (f" · {u['fallas']} rechazada(s)" if u["fallas"] else "")
                     for u in lista)
