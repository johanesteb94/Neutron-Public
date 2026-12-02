"""Directorio de agentes (el dueño, 2026-11-11): quién es quién entre los agentes pequeños de Neutron.

Cada agente se presenta en una línea (qué hace), con su modelo, si corre en este equipo o en la nube, cuándo actúa
y lo último que hizo. Es la cara de «multiagente haciendo cositas pequeñas que suman algo grande»: el dueño ve que
están activos y para qué sirve cada uno. Solo lee el estado que cada pieza ya guarda; no corre nada.
"""

from datetime import datetime
from pathlib import Path

from .config import BANDEJA, CONFIG

# Minutos en los que un agente cuenta como activo (el panel muestra quién trabaja AHORA, no «hizo algo hoy»).
ACTIVO_MIN = 10


def _hora(iso: str | None) -> str:
    """«hoy 14:05», «ayer 09:10» o «2026-11-08»."""
    if not iso:
        return ""
    try:
        cuando = datetime.fromisoformat(str(iso)[:19])
    except ValueError:
        return str(iso)[:16]
    dias = (datetime.now().date() - cuando.date()).days
    return {0: f"hoy {cuando:%H:%M}", 1: f"ayer {cuando:%H:%M}"}.get(dias, f"{cuando:%Y-%m-%d}")


def _hace_min(cuando, ahora: datetime | None = None) -> int | None:
    """Minutos enteros desde una marca ISO o datetime; None si no hay marca o no se puede leer (nunca negativo)."""
    if isinstance(cuando, datetime):
        marca = cuando
    elif cuando:
        try:
            marca = datetime.fromisoformat(str(cuando)[:19])
        except (ValueError, TypeError):
            return None
    else:
        return None
    try:
        return max(0, int(((ahora or datetime.now()) - marca).total_seconds() // 60))
    except (OverflowError, ValueError, TypeError):
        return None


def _agente(nombre, emoji, bio, modelo, donde, cuando, ultimo="", cifras="", estado="ok",
            hace: int | None = None) -> dict:
    return {"nombre": nombre, "emoji": emoji, "bio": bio, "modelo": modelo, "donde": donde, "cuando": cuando,
            "ultimo": ultimo, "cifras": cifras, "estado": estado,
            "hace_min": hace, "activo": hace is not None and hace <= ACTIVO_MIN}


def _vigilantes() -> list[dict]:
    from . import vigilantes
    salida = []
    for v in vigilantes.estado():
        u = v.get("ultimo") or {}
        que = (f"miro {v['url']}" if v["tipo"] == "web" else f"corro las pruebas de {v.get('proyecto') or 'un proyecto'}")
        mision = f"Mi tarea: {v['rol'].strip().rstrip('.')}" if v.get("rol") else que.capitalize()
        bio = f"Soy un vigilante. {mision}. Si encuentro algo comprobado, lo dejo en el tablero y te aviso."
        cuando = (f"cada {v['cada_min']} min" + (f" (le toca en {v['toca_en_min']} min)" if v["toca_en_min"] else "")
                  if v["cada_min"] else "a pedido")
        estado = "" if not u.get("cuando") else "aviso" if u.get("hay_algo") else "ok" if u.get("hay_algo") is False else "error"
        salida.append(_agente(v["nombre"], "👁", bio, v["modelo"], "este equipo", cuando,
                              f"{_hora(u.get('cuando'))}: {u.get('resumen', '')}" if u.get("cuando") else "aún no ha revisado",
                              estado=estado or "ok", hace=_hace_min(u.get("cuando"))))
    return salida


def _lecciones() -> dict:
    from . import lecciones
    datos = lecciones.listar()
    todas = [(p, x) for p, lista in datos.items() for x in lista]
    ultima = max(todas, key=lambda px: px[1].get("fecha", ""), default=None)
    return _agente("Cuaderno de lecciones", "📚",
                   "Cuando una prueba falla, escribo una lección de una línea (con su cita comprobada) y la paso a "
                   "los encargos siguientes del mismo proyecto, para no tropezar dos veces.",
                   (CONFIG.get("lecciones") or {}).get("modelo", ""), "este equipo", "cuando falla una prueba",
                   f"{_hora(ultima[1].get('fecha'))} ({ultima[0]}): {ultima[1]['texto']}" if ultima else "aún no hay lecciones",
                   f"{len(todas)} lección(es) en {len(datos)} proyecto(s)" if todas else "",
                   hace=_hace_min(ultima[1].get("fecha") if ultima else None))


def _encargos() -> dict:
    from . import encargos
    planes = encargos.listar(50)
    por_aprobar = sum(p["estado"] == "por_aprobar" for p in planes)
    ultimo = planes[0] if planes else None
    modelo = (CONFIG.get("encargos") or {}).get("modelo") or (CONFIG.get("lecciones") or {}).get("modelo", "")
    return _agente("Preparador de encargos", "🧩",
                   "Tomo un pedido en palabras normales, busco dónde va el cambio y lo parto en encargos precisos. "
                   "Soy un borrador: tú los revisas y los lanzas.",
                   modelo, "este equipo", "a pedido («🧩 Prepararlo primero»)",
                   f"{_hora(ultimo['fecha'])} ({ultimo['proyecto']}): {ultimo['pedido'][:120]}" if ultimo else "aún no ha preparado nada",
                   f"{por_aprobar} por aprobar · {len(planes)} en total" if planes else "",
                   "aviso" if por_aprobar else "ok", hace=_hace_min(ultimo["fecha"] if ultimo else None))


def _asesores() -> dict:
    from . import asesores_web
    nombres = ", ".join(p["nombre"] for p in asesores_web.PLATAFORMAS.values())
    ultimo, nav, marca = "", asesores_web.registrado(), None
    if nav is not None:
        try:
            estado = nav.estado()
            p, reg = max(((p, r) for p, r in estado.items() if isinstance(r, dict) and r.get("ultima_consulta")),
                         key=lambda pr: pr[1]["ultima_consulta"], default=(None, None))
            if p:
                marca = reg["ultima_consulta"]
                ultimo = f"{_hora(reg['ultima_consulta'])}: le pregunté a {asesores_web.PLATAFORMAS[p]['nombre']}" \
                         + (f" (falló: {reg['error'][:80]})" if reg.get("error") else "")
        except Exception:  # noqa: BLE001 — el directorio no se cae por un asesor
            pass
    if not ultimo:
        archivos = sorted(Path(BANDEJA).glob("*.md"), key=lambda a: a.stat().st_mtime) if Path(BANDEJA).is_dir() else []
        if archivos:
            marca = datetime.fromtimestamp(archivos[-1].stat().st_mtime)
            ultimo = f"{_hora(marca.isoformat())}: {archivos[-1].stem[11:90]}"
    activo = (CONFIG.get("asesores_web") or {}).get("activo", False)
    hace = _hace_min(marca)
    return _agente("Asesores web", "💬",
                   f"Pregunto con amabilidad a {nombres} con tu sesión, sin gastar cupo. Doy segundas opiniones y, "
                   "si se acaba el cupo de los modelos, sigo con encargos pequeños.",
                   "tu sesión en cada página", "la nube (gratis)", "a pedido y cuando se acaba el cupo",
                   ultimo or "aún no ha consultado", "" if activo else "apagado en la configuración",
                   "ok" if activo else "aviso", hace=hace)


def _criterios() -> dict:
    """El revisor de criterios (tablero #94): su último veredicto es el último evento «📋 criterios» de una tarea."""
    from . import registro
    from .terminado import _modelo
    con = registro.conectar()
    fila = con.execute("SELECT tarea_id, hora, texto FROM eventos WHERE texto LIKE '📋 criterios%' "
                       "ORDER BY id DESC LIMIT 1").fetchone()
    hace = None
    if fila:
        try:
            t = con.execute("SELECT terminada, creada FROM tareas WHERE id = ?", (fila[0],)).fetchone()
            fecha = (t["terminada"] or t["creada"]) if t else None
            if fecha and fila[1]:
                hace = _hace_min(f"{str(fecha)[:10]}T{fila[1]}")
        except Exception:  # noqa: BLE001 — si la marca no se puede leer, el agente sigue sin «hace»
            hace = None
    activo = (CONFIG.get("terminado") or {}).get("activo", True)
    return _agente("Revisor de criterios", "📋",
                   "Cuando las pruebas de una tarea pasan, reviso cada criterio del encargo contra lo que de verdad "
                   "cambió y solo doy por cumplido el que puedo citar del código.",
                   _modelo(), "este equipo", "al pasar la verificación de una tarea",
                   f"{_hora(fila[1])} (tarea {fila[0]}): {fila[2].splitlines()[0][len('📋 criterios: '):][:120]}"
                   if fila else "aún no ha revisado ninguna tarea",
                   "" if activo else "apagado en la configuración", "ok" if activo else "aviso", hace=hace)


def _investigador() -> dict:
    """investigar_web: su última investigación es el JSON más nuevo de datos/investigaciones."""
    import json
    from . import investigar
    archivos = sorted(Path(investigar.CARPETA).glob("*.json")) if Path(investigar.CARPETA).is_dir() else []
    ultimo, marca = "", None
    if archivos:
        try:
            marca = datetime.fromtimestamp(archivos[-1].stat().st_mtime)
            d = json.loads(archivos[-1].read_text(encoding="utf-8"))
            utiles = sum(1 for f in d.get("fuentes", []) if f.get("responde"))
            ultimo = (f"{_hora(marca.isoformat())}: «{d['pregunta'][:90]}» "
                      f"({utiles} de {len(d.get('fuentes', []))} fuentes con cita)")
        except (OSError, ValueError, KeyError):
            ultimo = ""
    return _agente("Investigador", "🔎",
                   f"Busco un dato en {', '.join(investigar.sitios()) or 'internet'} cuando Claude u OpenCode lo "
                   "piden: leo las respuestas y solo devuelvo las citas que de verdad están en la página.",
                   investigar._modelo(), "este equipo (lee internet)", "a pedido (investigar_web)",
                   ultimo or "aún no ha investigado", f"{len(archivos)} investigación(es)" if archivos else "",
                   hace=_hace_min(marca))


def _fijos() -> list[dict]:
    o = CONFIG.get("ollama") or {}
    return [
        _agente("Revisor de páginas", "🖼", "Cuando una tarea hace una página HTML, la abro sin red y miro cómo se "
                "ve (día, noche y celular) antes de que la revises.", o.get("modelo_vision", ""), "este equipo",
                "al terminar una tarea con página"),
        _agente("Auditor de seguridad", "🛡", "Busco llaves pegadas y fallos de seguridad en el código; cada hallazgo "
                "lo confirmo contra la línea real.", ", ".join((CONFIG.get("auditoria") or {}).get("modelos") or []),
                "este equipo", "a pedido (ollama_auditar)"),
        _agente("Guía de teléfono", "📒", "Escribo una línea por archivo y función (qué hace y dónde está) para que "
                "los demás encuentren las cosas sin leer de más.", o.get("modelo_lector", ""), "este equipo",
                "a pedido (guia_armar)"),
        _agente("Efectos de sonido", "🔊", "Hago efectos para tus videos (transiciones, clics, pasos, lluvia) con "
                "Earshot, en la CPU y sin internet; si los pides en español, los traduzco antes.",
                (CONFIG.get("sonido") or {}).get("modelo") or "bonsai-2:4b", "este equipo",
                "a pedido (Estudio o sonido_local)"),
        _agente("Buscador de audio libre", "🎵", "Busco música y sonidos que se pueden usar dando crédito (Openverse) "
                "y guardo el crédito de cada uno por ti.", "", "este equipo (lee internet)",
                "a pedido (Estudio o audio_libre)"),
        _agente("Buscador de imágenes libres", "🖼", "Busco fotos, ilustraciones y dibujos SVG que se pueden usar "
                "dando crédito (Openverse), reviso que el archivo sea de verdad una imagen y guardo su crédito.", "",
                "este equipo (lee internet)", "a pedido (Estudio o imagen_libre)"),
        _agente("Render de animaciones", "🎞", "Convierto una animación hecha con código en video, GIF o imagen, "
                "aquí mismo y sin internet.", "", "este equipo", "a pedido (animacion_html)"),
    ]


def directorio() -> list[dict]:
    """Todos los agentes, cada uno con su presentación y su última actividad. Una pieza rota no tumba el resto."""
    salida = []
    for parte in (_vigilantes, _lecciones, _encargos, _criterios, _investigador, _asesores, _fijos):
        try:
            r = parte()
            salida += r if isinstance(r, list) else [r]
        except Exception as e:  # noqa: BLE001
            salida.append(_agente(parte.__name__.strip("_").capitalize(), "⚠", f"No pude leer su estado ({e}).",
                                  "", "", "", estado="error"))
    return _sin_modelo(salida)


def _instalados() -> set[str] | None:
    """Los modelos que tiene Ollama (sin «:latest»), o None si no responde: entonces no se avisa nada."""
    from . import local
    try:
        r = local.get(f"{(CONFIG.get('ollama') or {}).get('url', 'http://127.0.0.1:11434')}/api/tags", timeout=3)
        r.raise_for_status()
        return {m["name"].lower().removesuffix(":latest") for m in r.json().get("models", [])}
    except Exception:  # noqa: BLE001
        return None


def _sin_modelo(lista: list[dict]) -> list[dict]:
    """Un agente cuyo modelo local no está instalado no puede trabajar (2026-11-14: el auditor pedía qwen2.5-coder:7b
    y el portátil no lo tenía): se avisa en el directorio en vez de fallar en silencio cuando lo llamen."""
    hay = _instalados()
    if hay is None:
        return lista
    for a in lista:
        if a["donde"].startswith("este equipo") and a["modelo"]:
            faltan = [m.strip() for m in a["modelo"].split(",") if m.strip() and not m.strip().startswith("colibri/")
                      and m.strip().lower().removesuffix(":latest") not in hay]
            if faltan:
                a["cifras"] = ((a["cifras"] + " · ") if a["cifras"] else "") + f"falta {', '.join(faltan)} en Ollama"
                a["estado"] = "aviso"
    return lista


def texto(lista: list[dict] | None = None) -> str:
    lista = directorio() if lista is None else lista
    return "\n".join(f"{a['emoji']} {a['nombre']} — {a['bio']}\n   modelo: {a['modelo'] or '—'} · {a['donde']} · "
                     f"{a['cuando']}" + (f" · {a['cifras']}" if a["cifras"] else "")
                     + (f"\n   último: {a['ultimo']}" if a["ultimo"] else "") for a in lista)
