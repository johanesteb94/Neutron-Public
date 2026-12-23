"""Pruebas de flujo: ¿lo que se construyó FUNCIONA como lo usaría una persona? (2026-12-22)

Un solo motor de pasos con dos juegos de «manos»:
  nivel 1  `web.ManosWeb`  Playwright (Edge sin red) sobre una copia de la app en la jaula. Siempre.
  nivel 2  `escritorio.ManosEscritorio`  el controlador de computador de NOCA en una distro WSL propia con pantalla
           virtual (Xvfb): teclado y ratón virtuales, nunca los del equipo. Solo cuando se pide.

Reglas (de la crítica de ChatGPT, Gemini y DeepSeek, 2026-12-22; bandeja de Asesores):
1. El CÓDIGO lleva el estado. Una IA local pequeña (bonsai, sin «pensar») elige UNA acción por turno de una lista
   cerrada, en JSON, sobre la lista de botones y campos que ve el código. Nunca encadena pasos sola.
2. Un validador rechaza lo que no está permitido (referencia inventada, acción fuera de la lista, botones de pago).
3. Juzga el código: el flujo «pasó» solo si cada criterio se comprobó en la pantalla final. Lo que diga el modelo no
   cuenta. Sin criterios no hay juez: queda «sin juez», nunca «pasó».
4. Lo que funcionó queda como RECETA (pasos por nombre, no por posición): se repite sin modelo, igual cada vez.
"""

from __future__ import annotations

import json
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from ..config import CONFIG, DATOS

CARPETA = DATOS / "flujos"
ACCIONES = ("clic", "escribir", "elegir", "marcar", "tecla", "esperar", "fin")
TECLAS = ("Enter", "Tab", "Escape", "ArrowDown", "ArrowUp", "ArrowLeft", "ArrowRight", "Backspace", "Space")
EDITABLES = {"textbox", "searchbox", "spinbutton", "combobox", "textarea", "text"}
MARCABLES = {"checkbox", "radio", "switch"}
# Nunca, aunque sea una copia: algo de la app podría salir de ella (un cobro, una base remota).
PELIGROSOS = re.compile(r"(?i)(\bpag(o|ar)\b|cobr|checkout|transfer|reembols|refund|eliminar (mi )?cuenta|borrar todo|"
                        r"delete account|shutdown|apagar|formatear|vaciar)")
# Borrar un registro en la copia es una prueba legítima, pero solo si el objetivo lo pide.
BORRAR = re.compile(r"(?i)(borra|elimin|delete|remove|quitar)")
MAX_PASOS = 12
SISTEMA = (
    "Eres un probador de software. Ves la pantalla de una aplicación como una lista de elementos con su referencia "
    "(p. ej. e3), su rol y su nombre. Tu trabajo: elegir la SIGUIENTE acción para cumplir el objetivo, una sola. "
    "Responde SOLO un JSON: {\"accion\": \"clic|escribir|elegir|marcar|tecla|esperar|fin\", \"ref\": \"e3\", "
    "\"texto\": \"...\", \"motivo\": \"...\"}. "
    "clic, escribir, elegir y marcar necesitan una ref de la lista (nunca inventes una). escribir y elegir llevan el "
    "texto a escribir o la opción a elegir; usa datos de prueba inventados, nunca datos reales. tecla lleva el nombre de "
    "la tecla (Enter, Tab, Escape). esperar lleva un texto que debe aparecer. Si el objetivo ya se cumplió, responde "
    "{\"accion\": \"fin\"}. Si no puedes avanzar, también \"fin\" con el motivo.")


def _norm(texto: str) -> str:
    plano = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", plano).strip()


# ---- Pasos y criterios en palabras --------------------------------------------------------------------------

_LINEA = re.compile(r"^\s*(?:\d+[.)]\s*)?([^:]+?)\s*:\s*(.*)$")
_ALIAS = {"click": "clic", "pulsar": "clic", "presionar": "tecla", "escribe": "escribir", "llenar": "escribir",
          "rellenar": "escribir", "elige": "elegir", "seleccionar": "elegir", "marca": "marcar", "check": "marcar",
          "espera": "esperar", "tecla": "tecla"}


def leer_pasos(texto) -> list[dict]:
    """«clic: Guardar», «escribir: Nombre = Ana», «elegir: Sede = Norte», «marcar: Acepto», «tecla: Enter»,
    «esperar: Guardado». También acepta la receta en JSON que devuelve una corrida anterior."""
    if isinstance(texto, list):
        return [dict(p) for p in texto]
    texto = str(texto or "").strip()
    if not texto:
        return []
    if texto.startswith("["):
        return [dict(p) for p in json.loads(texto)]
    pasos = []
    for linea in texto.splitlines():
        m = _LINEA.match(linea)
        if not m:
            continue
        accion = _ALIAS.get(_norm(m.group(1)), _norm(m.group(1)))
        resto = m.group(2).strip()
        if accion not in ACCIONES or accion == "fin":
            raise ValueError(f"No entiendo el paso «{linea.strip()}». Usa: clic, escribir, elegir, marcar, tecla o "
                             "esperar, seguido de dos puntos.")
        if accion in ("escribir", "elegir"):
            nombre, _, valor = resto.partition("=")
            pasos.append({"accion": accion, "nombre": nombre.strip(), "texto": valor.strip()})
        elif accion in ("tecla", "esperar"):
            pasos.append({"accion": accion, "texto": resto})
        else:
            pasos.append({"accion": accion, "nombre": resto})
    return pasos


_CRITERIOS = {"texto": "texto", "ver": "texto", "aparece": "texto", "no texto": "no_texto", "no aparece": "no_texto",
              "url": "url", "elemento": "elemento", "boton": "elemento", "sin errores": "sin_errores"}


def leer_criterios(texto) -> list[dict]:
    """«texto: Guardado», «no texto: Error», «url: /lista», «elemento: Ana López», «sin errores»."""
    if isinstance(texto, list):
        return [dict(c) for c in texto]
    salida = []
    for linea in str(texto or "").splitlines():
        linea = linea.strip().lstrip("-•* ").strip()
        if not linea:
            continue
        if _norm(linea) in ("sin errores", "sin errores de consola"):
            salida.append({"tipo": "sin_errores", "valor": ""})
            continue
        m = _LINEA.match(linea)
        tipo = _CRITERIOS.get(_norm(m.group(1))) if m else None
        if not tipo:
            raise ValueError(f"No entiendo el criterio «{linea}». Usa: texto, no texto, url, elemento o «sin errores».")
        salida.append({"tipo": tipo, "valor": m.group(2).strip()})
    return salida


def texto_receta(pasos: list[dict]) -> str:
    """La receta en palabras (la misma forma que lee `leer_pasos`)."""
    lineas = []
    for p in pasos:
        if p["accion"] in ("escribir", "elegir"):
            lineas.append(f"{p['accion']}: {p.get('nombre', '')} = {p.get('texto', '')}")
        elif p["accion"] in ("tecla", "esperar"):
            lineas.append(f"{p['accion']}: {p.get('texto', '')}")
        else:
            lineas.append(f"{p['accion']}: {p.get('nombre', '')}")
    return "\n".join(lineas)


# ---- Validar lo que propone el modelo -----------------------------------------------------------------------

def buscar(elementos: list[dict], nombre: str, accion: str = "") -> dict | None:
    """El elemento con ese nombre (exacto primero, después que lo contenga), del tipo que sirve para la acción."""
    buscado = _norm(nombre)
    if not buscado:
        return None
    sirve = [e for e in elementos if _sirve(e, accion)] or elementos
    for igual in (lambda n: n == buscado, lambda n: n.startswith(buscado), lambda n: buscado in n):
        for e in sirve:
            if igual(_norm(e["nombre"])):
                return e
    return None


def _sirve(e: dict, accion: str) -> bool:
    if accion == "escribir":
        return e["rol"] in EDITABLES
    if accion == "elegir":
        return e["rol"] in ("combobox", "listbox") or bool(e.get("opciones"))
    if accion == "marcar":
        return e["rol"] in MARCABLES
    return True


def corregir(paso: dict, elementos: list[dict]) -> str:
    """Arregla, sin adivinar, el error más común de un modelo pequeño (medido con bonsai el 2026-12-22: 2 de 5
    corridas): «clic» o «escribir» sobre una lista desplegable con un texto que ES una de sus opciones quiere decir
    «elegir». Devuelve la nota de lo corregido ('' si no tocó nada)."""
    e = next((x for x in elementos if x["ref"] == paso.get("ref")), None)
    texto = _norm(paso.get("texto") or "")
    if e and e.get("opciones") and paso.get("accion") in ("clic", "escribir") and texto \
            and texto in [_norm(o) for o in e["opciones"]]:
        paso["accion"] = "elegir"
        return f"«{e['nombre']}» es una lista: se eligió la opción en vez de {('hacer clic' if texto else 'escribir')}"
    return ""


def validar(paso: dict, elementos: list[dict], objetivo: str) -> str:
    """'' si se puede hacer; si no, el motivo en palabras (va al modelo en el turno siguiente)."""
    accion = paso.get("accion")
    if accion not in ACCIONES:
        return f"«{accion}» no es una acción permitida"
    if accion == "fin":
        return ""
    if accion == "tecla":
        return "" if paso.get("texto") in TECLAS else f"la tecla debe ser una de {', '.join(TECLAS)}"
    if accion == "esperar":
        return "" if str(paso.get("texto") or "").strip() else "esperar necesita el texto que debe aparecer"
    e = next((x for x in elementos if x["ref"] == paso.get("ref")), None)
    if e is None:
        return f"la referencia «{paso.get('ref')}» no está en la pantalla: usa una de la lista"
    if not e.get("habilitado", True):
        return f"«{e['nombre']}» está deshabilitado"
    if not _sirve(e, accion):
        return f"«{e['nombre']}» ({e['rol']}) no sirve para {accion}"
    if PELIGROSOS.search(e["nombre"]):
        return f"«{e['nombre']}» parece un pago o algo que no se deshace: no se toca en una prueba"
    if accion == "clic" and BORRAR.search(e["nombre"]) and not BORRAR.search(objetivo):
        return f"«{e['nombre']}» borra algo y el objetivo no lo pide"
    if accion in ("escribir", "elegir") and not str(paso.get("texto") or "").strip():
        return f"{accion} necesita el texto"
    if len(str(paso.get("texto") or "")) > 300:
        return "el texto es demasiado largo para una prueba"
    return ""


# ---- El modelo propone ----------------------------------------------------------------------------------------

def modelo_local() -> str:
    return str((CONFIG.get("flujo") or {}).get("modelo") or "bonsai-2:4b")


def _pantalla(obs: dict) -> str:
    lineas = [f"Dirección: {obs.get('url', '')}", f"Título: {obs.get('titulo', '')}", "Elementos:"]
    for e in obs["elementos"][:80]:
        extra = f" valor=«{e['valor']}»" if e.get("valor") else ""
        extra += f" opciones={e['opciones'][:10]}" if e.get("opciones") else ""
        extra += " (deshabilitado)" if not e.get("habilitado", True) else ""
        lineas.append(f"  {e['ref']} {e['rol']} «{e['nombre']}»{extra}")
    lineas.append(f"Texto visible: {obs.get('texto', '')[:1200]}")
    return "\n".join(lineas)


def proponer_con_ollama(objetivo: str, criterios: list[dict], obs: dict, historial: list[str],
                        modelo: str = "") -> dict:
    from .. import modelos
    criterios_txt = "; ".join(f"{c['tipo']}: {c['valor']}".strip(": ") for c in criterios) or "(ninguno)"
    prompt = (f"Objetivo: {objetivo}\nCómo se sabrá que funcionó: {criterios_txt}\n\nLo que ya hiciste:\n"
              + ("\n".join(historial[-6:]) or "(nada todavía)") + f"\n\nLa pantalla ahora:\n{_pantalla(obs)}\n\n"
              "¿Cuál es la siguiente acción? Solo el JSON.")
    crudo = modelos.ollama_chat(prompt, modelo or modelo_local(), sistema=SISTEMA, formato_json=True,
                                tiempo_max=180, pensar=False)
    try:
        paso = json.loads(crudo)
    except ValueError:
        return {"accion": "?", "motivo": f"respuesta que no es JSON: {crudo[:80]}"}
    return paso if isinstance(paso, dict) else {"accion": "?", "motivo": "no devolvió un objeto"}


# ---- El recorrido -------------------------------------------------------------------------------------------

@dataclass
class Resultado:
    veredicto: str = "sin juez"            # pasó | falló | sin juez | incompleto
    pasos: list[dict] = field(default_factory=list)
    criterios: list[dict] = field(default_factory=list)
    receta: list[dict] = field(default_factory=list)
    errores_consola: list[str] = field(default_factory=list)
    motivo: str = ""
    segundos: float = 0
    rechazados: int = 0
    modelo: str = ""
    carpeta: str = ""

    def dict(self) -> dict:
        return self.__dict__.copy()


def recorrer(manos, objetivo: str = "", criterios=None, pasos=None, max_pasos: int = MAX_PASOS,
             proponer=None, modelo: str = "", carpeta: Path | None = None, avisar=None,
             detener: threading.Event | None = None) -> Resultado:
    """Recorre la app con `manos` y la juzga. Con `pasos` repite la receta sin modelo; si no, el modelo propone uno
    a la vez. `proponer(objetivo, criterios, obs, historial)` se puede cambiar (las pruebas usan uno fijo)."""
    avisar, detener = avisar or (lambda t: None), detener or threading.Event()
    criterios, pasos = leer_criterios(criterios), leer_pasos(pasos)
    if not pasos and not objetivo.strip():
        raise ValueError("Dime el objetivo en palabras («crear un cliente y verlo en la lista») o los pasos.")
    if carpeta:
        carpeta.mkdir(parents=True, exist_ok=True)
    r = Resultado(modelo="" if pasos else (modelo or modelo_local()), carpeta=str(carpeta or ""))
    proponer = proponer or (lambda o, c, ob, h: proponer_con_ollama(o, c, ob, h, modelo))
    inicio, historial, seguidos, repetidos = time.time(), [], 0, {}

    def evidencia(n: int) -> str:
        if not carpeta:
            return ""
        archivo = carpeta / f"paso-{n:02d}.png"
        try:
            manos.captura(archivo)
            return archivo.name
        except Exception:  # noqa: BLE001 — una captura que falla no tumba la prueba
            return ""

    for n in range(1, (len(pasos) if pasos else max_pasos) + 1):
        if detener.is_set():
            r.motivo = "lo detuviste"
            break
        obs = manos.observar()
        if pasos:
            receta = pasos[n - 1]
            paso = dict(receta)
            if paso["accion"] in ("clic", "escribir", "elegir", "marcar"):
                e = buscar(obs["elementos"], paso.get("nombre", ""), paso["accion"])
                if e is None:
                    r.pasos.append({"n": n, **receta, "estado": "no encontrado"})
                    r.motivo = f"paso {n}: no encontré «{paso.get('nombre')}» en la pantalla"
                    r.veredicto = "falló"
                    break
                paso["ref"] = e["ref"]
        else:
            avisar(f"Paso {n}: el modelo mira la pantalla ({len(obs['elementos'])} elementos)")
            paso = proponer(objetivo, criterios, obs, historial)
            if paso.get("accion") == "fin":
                r.pasos.append({"n": n, "accion": "fin", "motivo": str(paso.get("motivo") or "")[:200],
                                "estado": "fin"})
                break
            arreglo = corregir(paso, obs["elementos"])
            if arreglo:
                avisar(f"Paso {n}: {arreglo}")
            problema = validar(paso, obs["elementos"], objetivo)
            if problema:
                r.rechazados += 1
                seguidos += 1
                historial.append(f"- RECHAZADO {json.dumps(paso, ensure_ascii=False)[:150]}: {problema}")
                r.pasos.append({"n": n, **{k: paso.get(k) for k in ("accion", "ref", "texto")},
                                "estado": "rechazado", "motivo": problema})
                if seguidos >= 3:
                    r.motivo = "el modelo propuso 3 pasos no válidos seguidos"
                    break
                continue
            seguidos = 0
            e = next((x for x in obs["elementos"] if x["ref"] == paso.get("ref")), None)
            clave = (paso["accion"], (e or {}).get("nombre"), paso.get("texto"))
            repetidos[clave] = repetidos.get(clave, 0) + 1
            if repetidos[clave] > 2:
                r.motivo = f"el modelo repite «{paso['accion']} {(e or {}).get('nombre', paso.get('texto'))}» sin avanzar"
                break
            if e:
                paso["nombre"] = e["nombre"]
        hecho = manos.hacer(paso)
        archivo = evidencia(n)
        estado = "hecho" if hecho.get("ok") else "falló"
        nombre = paso.get("nombre") or ""
        r.pasos.append({"n": n, "accion": paso["accion"], "nombre": nombre, "texto": paso.get("texto", ""),
                        "estado": estado, "detalle": hecho.get("detalle", ""), "captura": archivo,
                        "motivo": str(paso.get("motivo") or "")[:200]})
        avisar(f"Paso {n}: {paso['accion']} {nombre or paso.get('texto', '')} → {estado}")
        historial.append(f"- {paso['accion']} {('«' + nombre + '»') if nombre else ''} "
                         f"{('= ' + str(paso.get('texto'))) if paso.get('texto') else ''} → {estado}"
                         + (f" ({hecho.get('detalle')})" if hecho.get("detalle") else ""))
        if hecho.get("ok"):
            r.receta.append({k: v for k, v in (("accion", paso["accion"]), ("nombre", nombre),
                                                ("texto", paso.get("texto", ""))) if v})
        elif pasos:
            r.motivo = f"paso {n}: {hecho.get('detalle') or 'no se pudo hacer'}"
            r.veredicto = "falló"
            break
    else:
        if not pasos:
            r.motivo = r.motivo or f"llegó al tope de {max_pasos} pasos"

    # El juez: el código, sobre la pantalla final.
    final = evidencia(99)
    for c in criterios:
        ok, detalle = manos.comprobar(c)
        r.criterios.append({**c, "ok": ok, "detalle": detalle})
    r.errores_consola = list(getattr(manos, "errores", [])[:10])
    if r.veredicto != "falló":
        if not criterios:
            r.veredicto = "sin juez"
        elif all(c["ok"] for c in r.criterios):
            r.veredicto = "pasó"
        else:
            r.veredicto = "falló"
    if final:
        r.pasos.append({"n": len(r.pasos) + 1, "accion": "final", "captura": final, "estado": "captura"})
    r.segundos = round(time.time() - inicio, 1)
    return r


# ---- En palabras --------------------------------------------------------------------------------------------

CABEZA = {"pasó": "Funciona: se cumplió cada criterio, comprobado por código.",
          "falló": "No funciona como se espera.",
          "sin juez": "Recorrido hecho, pero sin criterios no se puede decir si funciona.",
          "incompleto": "No se pudo terminar el recorrido."}


def informe(r: Resultado | dict, titulo: str, objetivo: str = "") -> str:
    r = r if isinstance(r, dict) else r.dict()
    t = [f"# Prueba de flujo: {titulo}", "", f"**{CABEZA.get(r['veredicto'], r['veredicto'])}**"
         + (f" {r['motivo']}." if r.get("motivo") else ""), ""]
    if objetivo:
        t += [f"Objetivo: {objetivo}", ""]
    t += [f"{len([p for p in r['pasos'] if p['estado'] in ('hecho', 'falló')])} paso(s) · {r['segundos']} s · "
          + (f"pasos propuestos por {r['modelo']} ({r['rechazados']} rechazado(s) por el validador)" if r.get("modelo")
             else "receta repetida sin modelo"), "", "## Criterios (los juzga el código)", ""]
    t += [f"- {'✓' if c['ok'] else '✗'} {c['tipo']}: {c['valor']} — {c['detalle']}" for c in r["criterios"]] \
        or ["- (ninguno: agrega criterios para que haya juez)"]
    t += ["", "## Pasos", ""]
    for p in r["pasos"]:
        if p["accion"] == "final":
            continue
        quien = p.get("nombre") or p.get("ref") or ""
        valor = f" = {p['texto']}" if p.get("texto") and p["accion"] in ("escribir", "elegir", "tecla", "esperar") \
            else ""
        t.append(f"{p['n']}. {p['accion']} {quien}{valor} — {p['estado']}"
                 + (f" ({p.get('detalle') or p.get('motivo')})" if (p.get("detalle") or p.get("motivo")) else ""))
    if r.get("errores_consola"):
        t += ["", "## Errores de la consola", ""] + [f"- {e[:200]}" for e in r["errores_consola"]]
    if r.get("receta"):
        t += ["", "## Receta (para repetirla sin modelo)", "", "```", texto_receta(r["receta"]), "```"]
    return "\n".join(t)


# ---- En segundo plano (el panel) ----------------------------------------------------------------------------

_candado = threading.Lock()
_vivos: dict[str, dict] = {}


def _seguro(clave: str) -> str:
    return re.sub(r"[^\w\-]", "_", clave)


def carpeta_de(clave: str) -> Path:
    return CARPETA / _seguro(clave)


def lanzar(clave: str, trabajo, al_terminar=None) -> dict:
    """Corre `trabajo(avisar, detener) -> dict` en un hilo. Una prueba de flujo a la vez (usan la tarjeta de video)."""
    with _candado:
        if any(v["estado"] == "corriendo" for v in _vivos.values()):
            raise ValueError("Ya hay una prueba de flujo corriendo: espera a que termine o detenla.")
        vivo = _vivos[clave] = {"estado": "corriendo", "pasos": [], "_detener": threading.Event()}

    def avisar(texto):
        vivo["pasos"] = (vivo["pasos"] + [texto])[-60:]

    def correr():
        try:
            r = trabajo(avisar, vivo["_detener"])
            carpeta_de(clave).mkdir(parents=True, exist_ok=True)
            (carpeta_de(clave) / "resultado.json").write_text(json.dumps(r, ensure_ascii=False, indent=1),
                                                              encoding="utf-8")
            if al_terminar:
                al_terminar(r)
            vivo["estado"] = "listo"
        except Exception as e:  # noqa: BLE001 — el hilo no puede morir callado
            vivo.update(estado="error", motivo=str(e)[:400])

    threading.Thread(target=correr, daemon=True, name=f"flujo-{clave}").start()
    return estado(clave)


def estado(clave: str) -> dict:
    vivo = _vivos.get(clave) or {"estado": "nada", "pasos": []}
    e = {k: v for k, v in vivo.items() if not k.startswith("_")}
    if e["estado"] != "corriendo":
        try:
            e["resultado"] = json.loads((carpeta_de(clave) / "resultado.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return e


def parar(clave: str) -> bool:
    vivo = _vivos.get(clave)
    if not vivo or vivo["estado"] != "corriendo":
        return False
    vivo["_detener"].set()
    return True
