"""Ración de los planes con cupo: que el mes alcance, y no insistir donde el proveedor ya dijo «se acabó».

Antes Neutron solo tenía tope para las APIs de pago (puente/gasto.py, en USD). Con el plan OpenCode Go y los
gratis se enteraba cuando el proveedor cortaba: el 2026-11-06 un día de ~20 tareas agotó la SEMANA de Go y dejó
el mes en 59 % (el dueño: «no tiene límites establecidos… ya nos consumimos mucho del mes»).

Medido ese día con el registro: la semana de Go se agotó con ~16 M de tokens (entrada + salida) y eso fue la mitad
del mes (~32 M). Sin ración, dos semanas de trabajo se comen el mes.

Dos cosas:
- **Ración** (config `cupos:`): por familia de modelos (`go`, `deepseek`…), tokens por día, por semana (de lunes
  a domingo) y por mes (últimos 30 días). Se cuenta con el registro de tareas; como el plan es de la cuenta y no
  del equipo, se suman las tareas de los otros equipos (sus instantáneas en OneDrive), sin repetir.
- **Pausa**: cuando el proveedor avisa de su límite (5 horas, semana, mes, gratis del día, sin saldo), la familia
  queda en pausa el tiempo que corresponde y se anota cuánto se había usado, para afinar la ración.

La escalera (`laboratorio.siguiente`, `primer_escalon`, `modelo_de_pedido`) salta lo que no esté disponible.
"""

import json
import sqlite3
import time
from datetime import datetime, timedelta

from . import registro
from .config import CONFIG, DATOS

ARCHIVO = DATOS / "cupos.json"   # pausas y lo aprendido de los avisos del proveedor
VENTANAS = ("diario", "semanal", "mensual")
NOMBRE = {"diario": "de hoy", "semanal": "de esta semana", "mensual": "del mes"}
CORTO = {"diario": "hoy", "semanal": "esta semana", "mensual": "mes"}
CACHE_S = 30                    # el panel pregunta cada 30 s: no releer las bases en cada llamada
_cache: dict = {}

# Qué dijo el proveedor → cuánto se pausa la familia y qué ventana se aprendió. El orden importa.
AVISOS = (
    ("monthly", 72 * 3600, "mensual", "se acabó su cupo del mes"),
    ("weekly", 12 * 3600, "semanal", "se acabó su cupo de la semana"),
    ("5 hour", 2 * 3600, "", "se acabó su cupo de 5 horas"),
    ("free usage limit", 3 * 3600, "", "se acabó el cupo gratis de hoy"),
    ("free-limit", 3 * 3600, "", "se acabó el cupo gratis de hoy"),
    ("insufficient balance", 24 * 3600, "", "no tiene saldo"),
    ("insufficient_quota", 24 * 3600, "", "no tiene saldo"),
    # Gemini gratis (2026-11-20, otro equipo): «HTTP 429 … RESOURCE_EXHAUSTED»; si solo dice 429, pidió esperar un rato.
    ("resource_exhausted", 3600, "", "se acabó su cupo gratis por ahora"),
    ("http 429", 15 * 60, "", "pidió esperar: demasiadas peticiones"),
    # AIHubMix (2026-11-24): sus modelos gratis exigen una recarga; sin ella, la cuenta solo prueba 10 veces.
    ("have not been recharged", 24 * 3600, "", "pide una recarga para seguir con sus modelos gratis"),
    ("go-limit", 2 * 3600, "", "se acabó su cupo"),
    ("usage limit", 2 * 3600, "", "se acabó su cupo"),
)


def familia(modelo: str) -> str:
    """«go» de «go/kimi-k3.1-pro»: el cupo es del plan entero, no de un modelo."""
    return (modelo or "").split("/")[0]


def raciones() -> dict:
    """{familia: {diario_tokens, semanal_tokens, mensual_tokens}} de la config (0 o ausente = sin límite)."""
    from . import apis_extra
    return apis_extra.raciones() | {f: {k: int(v or 0) for k, v in (r or {}).items()}
                                    for f, r in (CONFIG.get("cupos") or {}).items() if isinstance(r, dict)}


def _desde(ahora: datetime) -> dict:
    hoy = ahora.replace(hour=0, minute=0, second=0, microsecond=0)
    return {"diario": hoy, "semanal": hoy - timedelta(days=hoy.weekday()), "mensual": ahora - timedelta(days=30)}


def _otras_bases() -> list:
    """Las instantáneas del historial de los otros equipos en OneDrive (puente/nube.py). El plan es de la cuenta."""
    try:
        from . import nube, privacidad
        carpeta = nube.carpeta()
        if carpeta is None:
            return []
        propia = f"tareas-{privacidad.equipo()}.db"
        return [p for p in (carpeta / "historial").glob("tareas-*.db") if p.name != propia]
    except Exception:  # sin OneDrive o a medio sincronizar: se cuenta solo lo de este equipo
        return []


def _filas(desde: str) -> list[tuple]:
    """(creada, modelo, título, tokens) de este equipo y de los otros, sin repetir (un equipo recién instalado
    arranca con el historial de otro)."""
    consulta = ("SELECT creada, modelo, titulo, COALESCE(tokens_entrada, 0) + COALESCE(tokens_salida, 0) "
                "FROM tareas WHERE creada >= ? AND modelo IS NOT NULL")
    vistas, filas = set(), []
    bases = [None] + _otras_bases()
    for base in bases:
        try:
            con = registro.conectar() if base is None else sqlite3.connect(f"file:{base.as_posix()}?mode=ro", uri=True)
            leidas = [tuple(f) for f in con.execute(consulta, (desde,)).fetchall()]
            if base is not None:
                con.close()
        except sqlite3.Error:
            continue
        for f in leidas:
            if f[:3] not in vistas:
                vistas.add(f[:3])
                filas.append(f)
    return filas


def uso(ahora: datetime | None = None) -> dict:
    """{familia: {diario: tokens, semanal: tokens, mensual: tokens, tareas_hoy: n}}."""
    ahora = ahora or datetime.now()
    clave = ("uso", ahora.strftime("%Y-%m-%dT%H:%M"))
    if clave in _cache and time.time() - _cache[clave][0] < CACHE_S:
        return _cache[clave][1]
    desde = _desde(ahora)
    total: dict = {}
    for creada, modelo, _titulo, tokens in _filas(desde["mensual"].isoformat(timespec="seconds")):
        u = total.setdefault(familia(modelo), {"diario": 0, "semanal": 0, "mensual": 0, "tareas_hoy": 0})
        for ventana in VENTANAS:
            if creada >= desde[ventana].isoformat(timespec="seconds"):
                u[ventana] += tokens
        if creada >= desde["diario"].isoformat(timespec="seconds"):
            u["tareas_hoy"] += 1
    _cache.clear()
    _cache[clave] = (time.time(), total)
    return total


def _leer() -> dict:
    try:
        return json.loads(ARCHIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def pausas(ahora: float | None = None) -> dict:
    """{familia: {hasta (hora unix), motivo}} de las pausas que siguen vigentes."""
    ahora = ahora or time.time()
    return {f: p for f, p in (_leer().get("pausas") or {}).items() if p.get("hasta", 0) > ahora}


def anotar_limite(modelo: str, motivo: str) -> str:
    """El proveedor dijo que no hay más: pausa la familia y guarda lo usado hasta ahí. Devuelve la frase para la
    bitácora, o '' si el motivo no es de cupo."""
    texto = (motivo or "").lower()
    aviso = next((a for a in AVISOS if a[0] in texto), None)
    if aviso is None:
        return ""
    _palabra, segundos, ventana, frase = aviso
    fam, datos = familia(modelo), _leer()
    hasta = time.time() + segundos
    datos.setdefault("pausas", {})[fam] = {"hasta": hasta, "motivo": frase}
    if ventana:  # lo usado cuando cortó es lo que de verdad da el plan en esa ventana
        usado = uso().get(fam, {}).get(ventana, 0)
        if usado:
            datos.setdefault("visto", {}).setdefault(fam, {})[ventana] = {
                "tokens": usado, "cuando": datetime.now().isoformat(timespec="minutes")}
    try:
        ARCHIVO.write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    vuelve = datetime.fromtimestamp(hasta)
    cuando = vuelve.strftime("%H:%M") if vuelve.date() == datetime.now().date() else vuelve.strftime("%d/%m %H:%M")
    return f"{fam}: {frase}; no se vuelve a intentar hasta {cuando}"


def disponible(modelo: str, ahora: datetime | None = None) -> tuple[bool, str]:
    """¿Se puede usar este modelo ahora? Si no, el motivo en palabras simples."""
    fam = familia(modelo)
    pausa = pausas().get(fam)
    if pausa:
        vuelve = datetime.fromtimestamp(pausa["hasta"])
        return False, f"{fam} {pausa['motivo']} (se vuelve a probar el {vuelve:%d/%m} a las {vuelve:%H:%M})"
    racion = raciones().get(fam)
    if not racion:
        return True, ""
    usado = uso(ahora).get(fam, {})
    for ventana in VENTANAS:
        tope = racion.get(f"{ventana}_tokens", 0)
        if tope and usado.get(ventana, 0) >= tope:
            return False, (f"la ración {NOMBRE[ventana]} de {fam} ya se usó ({_millones(usado[ventana])} de "
                           f"{_millones(tope)} tokens): así alcanza el mes. Se cambia en «cupos» (config o equipo.yaml)")
    return True, ""


def _millones(n: int) -> str:
    return f"{n / 1e6:.1f} M".replace(".", ",")


def estado(ahora: datetime | None = None) -> list[dict]:
    """Para el panel y `recursos()`: cada familia con ración o en pausa, con lo usado y lo que queda."""
    usado, racion, pausa, visto = uso(ahora), raciones(), pausas(), _leer().get("visto") or {}
    salida = []
    for fam in sorted(set(racion) | set(pausa)):
        ventanas = {}
        for v in VENTANAS:
            tope = (racion.get(fam) or {}).get(f"{v}_tokens", 0)
            if tope:
                u = usado.get(fam, {}).get(v, 0)
                ventanas[v] = {"usado": u, "racion": tope, "pct": min(999, round(100 * u / tope))}
        libre, motivo = disponible(fam + "/x", ahora)
        salida.append({"familia": fam, "ventanas": ventanas, "disponible": libre, "motivo": motivo,
                       "tareas_hoy": usado.get(fam, {}).get("tareas_hoy", 0),
                       "pausa_hasta": (pausa.get(fam) or {}).get("hasta"), "visto": visto.get(fam) or {}})
    return salida


def texto(e: list[dict] | None = None) -> str:
    """Una línea por familia, en palabras simples."""
    lineas = []
    for f in (estado() if e is None else e):
        partes = [f"{CORTO[v]} {d['pct']} % ({_millones(d['usado'])} de {_millones(d['racion'])})"
                  for v, d in f["ventanas"].items()]
        marca = "🟢" if f["disponible"] else "🔴"
        lineas.append(f"{marca} {f['familia']}: " + (" · ".join(partes) or "sin ración")
                      + ("" if f["disponible"] else f" — {f['motivo']}"))
    return "\n".join(lineas) or "Sin raciones configuradas."
