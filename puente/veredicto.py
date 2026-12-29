"""veredicto.py — una sola voz al integrar o traer (tablero #137, fase «búnker»).

Decisión del dueño (2026-11-25): las piezas del búnker no sacan cada una su reporte; hablan juntas y SOLO cuando se
pide o en el momento de integrar o traer. Sin modelo: cada pieza da hallazgos con nivel y el peor gana.
  «Puedes traerlo» · «Revisa esto antes: …» · «No lo traigas: …», con el detalle plegado debajo.
Solo corre lo que aplica: sin dependencias nuevas no se consulta OSV; sin copia de trabajo no hay contrato.

Piezas: impacto (firmas que rompen a otros), contrato (lo que el ejecutor debía cumplir), dependencias (OSV, nombres
parecidos, lockfile), secretos en lo agregado, calidad (archivos que cruzan las 1000 líneas, funciones copiadas; como
nota, funciones muy largas y comentarios con adornos de IA) y la última verificación.
"""

from __future__ import annotations

from pathlib import Path

_ORDEN = {"bien": 0, "revisar": 1, "rompe": 2}
CABEZA = {"bien": "Puedes traerlo", "revisar": "Revisa esto antes", "rompe": "No lo traigas"}


def _h(pieza: str, nivel: str, texto: str) -> dict:
    return {"pieza": pieza, "nivel": nivel, "texto": texto}


def _de_impacto(r: dict | None) -> list[dict]:
    if not r:
        return []
    salida = []
    for h in r.get("hallazgos") or []:
        que = f"«{h['simbolo']}» de {h['archivo']}" if h["simbolo"] else h["archivo"]
        quien = ", ".join(sorted({u["archivo"] for u in h["usan"]})[:3])
        if h["tipo"] in ("quitada", "borrado"):
            accion = "se borra" if h["tipo"] == "borrado" else "se quita"
            salida.append(_h("impacto", "rompe", f"{que} {accion} y todavía lo usa {quien}."))
        else:
            salida.append(_h("impacto", "revisar", f"cambia la forma de {que} y lo usa {quien} "
                                                   f"({h['antes']} → {h['despues']})."))
    return salida


def _de_contrato(r: dict | None) -> list[dict]:
    return [_h("contrato", h["nivel"], h["texto"]) for h in (r or {}).get("hallazgos") or []]


def _de_dependencias(nuevas: list[str], alertas: list[str]) -> list[dict]:
    if not nuevas:
        return []
    salida = [_h("dependencias", "revisar", "Agrega dependencias que hay que aprobar (instalarlas ejecuta código "
                                             f"de terceros): {', '.join(nuevas[:8])}.")]
    for a in alertas:
        grave = "vulnerabilidad" in a or "paquete falso" in a or "se publicó hace" in a
        salida.append(_h("dependencias", "rompe" if grave else "revisar", a))
    return salida


def _de_secretos(secretos: list[dict]) -> list[dict]:
    if not secretos:
        return []
    sitios = "; ".join(f"{s['archivo']}:{s['linea']} ({s['tipo']})" for s in secretos[:5])
    return [_h("secretos", "rompe", f"Agrega posibles secretos al código: {sitios}. Van en .env, no en el código.")]


def _de_seguridad(directorio: str, clave: str) -> list[dict]:
    """Lo que dejó la última prueba de seguridad (puente/ataque), si sigue valiendo para este código. No la corre:
    encender la app es lento; esto solo LEE el informe. Las fallas demostradas pesan; las dudas, avisan."""
    from . import ataque
    r = ataque.ultimo(clave, directorio)
    if not r or not r.get("vigente"):
        return []
    salida = []
    for h in ataque.confirmadas(r):
        nivel = "rompe" if h["severidad"] == "alta" else "revisar"
        salida.append(_h("seguridad", nivel, f"{h['titulo']} ({h['donde']})."))
    dudas = len(r["hallazgos"]) - len(ataque.confirmadas(r))
    if dudas and not salida:
        salida.append(_h("seguridad", "revisar", f"La prueba de seguridad dejó {dudas} señal(es) por revisar."))
    return salida


def _de_calidad(repo, base: str) -> list[dict]:
    """Lo que vuelve el código más difícil de mantener (puente/calidad.py). Si no se puede medir, no estorba."""
    from . import calidad
    try:
        return [_h("calidad", h["nivel"], h["texto"]) for h in calidad.revisar(repo, base)["hallazgos"]]
    except Exception:  # noqa: BLE001 — una señal de calidad nunca tumba el veredicto
        return []


def _de_verificacion(v: dict | None) -> list[dict]:
    if not v or not v.get("estado"):
        return [_h("pruebas", "revisar", "Nadie corrió sus pruebas todavía.")]
    if v["estado"] == "fallo":
        return [_h("pruebas", "rompe", f"Sus pruebas fallan (`{str(v.get('comando', ''))[:80]}`).")]
    return []


def juntar(hallazgos: list[dict], que: str = "") -> dict:
    """El peor nivel gana; la cabeza dice el primero de ese nivel en palabras simples."""
    nivel = max((h["nivel"] for h in hallazgos), key=_ORDEN.get, default="bien")
    if nivel == "bien":
        cabeza = f"{CABEZA['bien']}" + (f": {que}" if que else ".")
    else:
        peor = next(h for h in hallazgos if h["nivel"] == nivel)
        texto = peor["texto"][0].lower() + peor["texto"][1:]
        cabeza = f"{CABEZA[nivel]}: {texto}"
        otros = len([h for h in hallazgos if h["nivel"] != "bien"]) - 1
        if otros > 0:
            cabeza += f" (y {otros} cosa(s) más en el detalle)"
    orden = sorted(hallazgos, key=lambda h: -_ORDEN[h["nivel"]])
    return {"nivel": nivel, "cabeza": cabeza, "hallazgos": orden}


def texto(v: dict) -> str:
    """La cabeza y, debajo, el detalle («Ver detalles»)."""
    if len(v["hallazgos"]) <= 1:
        return v["cabeza"]  # un solo hallazgo ya va entero en la cabeza
    marca = {"rompe": "⛔", "revisar": "⚠", "bien": "✓"}
    return v["cabeza"] + "\n\nVer detalles:\n" + "\n".join(f"  {marca[h['nivel']]} [{h['pieza']}] {h['texto']}"
                                                         for h in v["hallazgos"])


def de_tarea(tid: int) -> dict:
    """El veredicto de una tarea ANTES de integrarla (su copia de trabajo contra su base)."""
    from . import laboratorio, registro
    con = registro.conectar()
    t = registro.tarea(con, tid)
    if not t:
        raise ValueError(f"No encuentro la tarea {tid}.")
    if not t.get("rama") or not Path(t.get("directorio") or "").is_dir():
        raise ValueError(f"La tarea {tid} ya no tiene su copia de trabajo (se integró, se descartó o se reintentó): "
                         f"para lo que está en la zona de pruebas, pide el veredicto del proyecto.")
    hallazgos = []
    hallazgos += _de_impacto(laboratorio.impacto_de_tarea(t))
    hallazgos += _de_contrato(laboratorio.contrato_de_tarea(tid))
    nuevas = laboratorio._dependencias_nuevas(t)
    hallazgos += _de_dependencias(nuevas, laboratorio.alertas_dependencias(t, nuevas) if nuevas else [])
    hallazgos += _de_secretos(laboratorio._secretos_de_la_tarea(t["directorio"], t.get("base") or ""))
    hallazgos += _de_seguridad(t["directorio"], f"tarea-{tid}")
    if t.get("base"):
        hallazgos += _de_calidad(t["directorio"], t["base"])
    corridas = registro.corridas(con, tid)  # la más reciente primero
    ultima = corridas[0] if corridas else None
    hallazgos += _de_verificacion({"estado": ultima.get("estado"), "comando": ultima.get("comando")}
                                  if ultima and ultima.get("estado") in ("paso", "fallo") else None)
    return juntar(hallazgos, f"la tarea {tid} no rompe nada de lo que se puede comprobar.")


def de_proyecto(proyecto: str) -> dict:
    """El veredicto de lo que está en la zona de pruebas (dev) y todavía no en el proyecto: antes de «Traer a mi
    proyecto». Compara dev contra lo que el proyecto tiene hoy (su HEAD)."""
    from . import aislamiento, ecosistemas, impacto, laboratorio
    from .privacidad import privacidad, proyectos
    conf = proyectos().get(proyecto)
    if not conf:
        raise ValueError(f"No conozco el proyecto «{proyecto}».")
    repo = conf["ruta_abs"]
    dev = aislamiento.ruta_dev(proyecto, repo)
    if not Path(dev).is_dir():
        return juntar([], "no hay zona de pruebas: no hay nada que traer.")
    try:
        pendiente = aislamiento.pendiente_en_dev(repo)
    except RuntimeError as e:
        # Visto en un proyecto (2026-11-25): «no merge base» — la zona de pruebas ya no comparte historia con el proyecto.
        motivo = ("la zona de pruebas ya no comparte historia con tu proyecto (¿se reescribió la historia del "
                  "proyecto?): traerla podría pisar cambios. Pide que la rehagan desde tu proyecto."
                  if "merge base" in str(e) else f"no pude comparar la zona de pruebas con tu proyecto: {e}")
        return juntar([_h("zona de pruebas", "rompe", motivo[0].upper() + motivo[1:])])
    if not pendiente["archivos"]:
        return juntar([], "la zona de pruebas no tiene nada nuevo para tu proyecto.")
    base = aislamiento._git(repo, "rev-parse", "HEAD").strip()
    hallazgos = []
    try:
        r = impacto.de_cambio(dev, base)
        hallazgos += _de_impacto(r)
    except ValueError as e:
        hallazgos.append(_h("impacto", "revisar", f"No pude comparar la zona de pruebas con tu proyecto: {e}"))
    nuevas = ecosistemas.dependencias_nuevas(dev, base, laboratorio.perfil(proyecto))
    if nuevas:
        from . import dependencias_seguras
        solo_local = privacidad(ruta=repo)[1] == "solo_local"
        try:
            alertas = dependencias_seguras.revisar(nuevas, consultar_red=not solo_local, directorio=dev)["alertas"]
        except Exception:  # noqa: BLE001
            alertas = ["no se pudieron revisar: revísalas a mano"]
        hallazgos += _de_dependencias(nuevas, alertas)
    hallazgos += _de_secretos(laboratorio._secretos_de_la_tarea(str(dev), base))
    hallazgos += _de_calidad(dev, base)
    n = len(pendiente["archivos"])
    return juntar(hallazgos, f"{n} archivo(s) listos y nada de lo que se puede comprobar se rompe.")
