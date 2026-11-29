"""Revisión local de artefactos HTML: Edge sin red y una pista visual de Ollama."""

import base64
import time
from pathlib import Path

from . import artefactos, modelos, registro
from .config import CONFIG, DATOS

# Lo que Edge escribe en consola cuando una carga falla: ya se cuenta en «bloqueadas» o «fallidas».
AVISO_DE_CARGA = "Failed to load resource"
# Señales de que la página tiene tema claro y oscuro (y vale la pena verla en los dos).
SENALES_DE_TEMA = ("prefers-color-scheme", "data-tema", "data-theme")
NOMBRE_ESQUEMA = {"light": "dia", "dark": "noche"}

MARCA_INTENTO = "\n\n## Intento anterior"


def _recortar(valores: list[str], limite: int = 10) -> list[str]:
    return [str(valor)[:300] for valor in valores[:limite]]


def revisar(html: Path, salida: Path, tiempo_max_s: float = 30, esquema: str | None = None,
            movil: bool = False) -> dict:
    """Abre un HTML en el Edge del equipo, bloquea toda la red y reúne pistas de revisión.
    esquema: "light" o "dark" emula el tema de Windows (prefers-color-scheme); la captura
    lleva entonces -dia o -noche en el nombre. movil usa una ventana de celular y añade -movil."""
    inicio = time.monotonic()
    resultado = {
        "ok": None, "errores_consola": [], "errores_js": [], "fallidas": [],
        "bloqueadas": 0, "bloqueadas_urls": [], "texto_visible": 0,
        "en_blanco": False, "captura": "", "segundos": 0, "error": "", "esquema": esquema or "",
    }
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        resultado["error"] = f"Playwright no está instalado; instala requirements.txt para revisar páginas ({e})."
        resultado["segundos"] = round(time.monotonic() - inicio, 2)
        return resultado

    errores_consola: list[str] = []
    errores_js: list[str] = []
    fallidas: list[str] = []
    bloqueadas_urls: list[str] = []
    bloqueadas = 0
    browser = None
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="msedge", headless=True)
                opciones = {"color_scheme": esquema} if esquema else {}
                viewport = {"width": 390, "height": 844} if movil else {"width": 1280, "height": 800}
                if movil:
                    opciones.update(is_mobile=True, has_touch=True)
                contexto = browser.new_context(
                    offline=True, viewport=viewport, java_script_enabled=True, **opciones)
                page = contexto.new_page()

                def enrutar(route):
                    nonlocal bloqueadas
                    url = route.request.url
                    if url.startswith(("file:", "data:")):
                        route.continue_()
                    else:
                        bloqueadas += 1
                        if len(bloqueadas_urls) < 5:
                            bloqueadas_urls.append(url[:300])
                        route.abort()

                page.route("**/*", enrutar)
                page.on("console", lambda mensaje: errores_consola.append(mensaje.text)
                        if mensaje.type == "error" and AVISO_DE_CARGA not in mensaje.text else None)
                page.on("pageerror", lambda error: errores_js.append(str(error)))
                page.on("requestfailed", lambda request: fallidas.append(request.url)
                        if request.url.startswith("file:") else None)
                page.goto(html.resolve().as_uri(), wait_until="load", timeout=tiempo_max_s * 1000)
                page.wait_for_timeout(1000)
                sufijo = f"-{NOMBRE_ESQUEMA.get(esquema, esquema)}" if esquema else ""
                sufijo += "-movil" if movil else ""
                captura = salida / f"{html.stem}{sufijo}.png"
                salida.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=captura)
                texto_visible = len(page.inner_text("body").strip())
                en_blanco = texto_visible < 20 and page.locator("img, canvas, svg, video").count() == 0
                resultado.update({
                    "ok": not errores_js and not errores_consola and not fallidas and not en_blanco,
                    "errores_consola": _recortar(errores_consola),
                    "errores_js": _recortar(errores_js),
                    "fallidas": _recortar(fallidas),
                    "bloqueadas": bloqueadas,
                    "bloqueadas_urls": bloqueadas_urls,
                    "texto_visible": texto_visible,
                    "en_blanco": en_blanco,
                    "captura": str(captura),
                })
            finally:
                if browser is not None:
                    try:
                        browser.close()
                    except Exception:
                        pass
    except Exception as e:
        resultado["ok"] = None
        resultado["error"] = f"No se pudo revisar la página con el Edge de Windows: {e}"
    resultado["segundos"] = round(time.monotonic() - inicio, 2)
    return resultado


def describir(captura: Path, pedido: str) -> str:
    """Pide al modelo visual local una descripción breve; cualquier fallo deja la pista vacía."""
    try:
        imagen = base64.b64encode(captura.read_bytes()).decode("ascii")
        prompt = ("Esta es la captura de una página hecha por una tarea. La tarea pedía: "
                  f"«{pedido[:600]}». En máximo 3 frases en español: qué se ve, si parece cumplir "
                  "lo pedido y si algo se ve roto o vacío. No inventes lo que no se ve.")
        return modelos.ollama_chat(
            prompt, modelo=CONFIG["ollama"].get("modelo_vision", "bonsai-2:4b"),
            imagenes=[imagen], pensar=False, tiempo_max=120)
    except Exception:
        return ""


def informe(nombre: str, r: dict, vista: str) -> str:
    """Resume la revisión sin presentar la descripción visual como un veredicto."""
    icono = "✅" if r.get("ok") is True else "⚠️" if r.get("ok") is False else "❔"
    lineas = [f"# Revisión automática de {nombre}", "", icono, ""]
    if r.get("error"):
        lineas += [f"**No se completó la revisión:** {r['error']}", ""]
    for titulo, clave in (("Errores de consola", "errores_consola"),
                          ("Errores de JavaScript", "errores_js"),
                          ("Archivos locales fallidos", "fallidas")):
        valores = r.get(clave, [])
        lineas.append(f"- {titulo}: {len(valores)}")
        lineas.extend(f"  - `{valor}`" for valor in valores)
    lineas.append(f"- Solicitudes bloqueadas: {r.get('bloqueadas', 0)}")
    lineas.extend(f"  - `{url}`" for url in r.get("bloqueadas_urls", []))
    blanco = "sí" if r.get("en_blanco") else "no" if r.get("ok") is not None else "sin determinar"
    lineas += [f"- Texto visible: {r.get('texto_visible', 0)} caracteres",
               f"- En blanco: {blanco}", f"- Segundos: {r.get('segundos', 0)}"]
    claro = r.get("claro")
    if claro:
        icono_claro = "✅" if claro.get("ok") is True else "⚠️" if claro.get("ok") is False else "❔"
        errores = len(claro.get("errores_consola", [])) + len(claro.get("errores_js", []))
        lineas += ["", f"## También en tema claro (día) {icono_claro}", "",
                   f"- Errores: {errores} · en blanco: {'sí' if claro.get('en_blanco') else 'no'}",
                   f"- Captura: `{Path(claro.get('captura') or '').name or 'sin captura'}`"]
        if claro.get("error"):
            lineas.append(f"- No se completó: {claro['error']}")
    if vista:
        lineas += ["", "## Lo que ve bonsai-2:4b (pista, no veredicto)", "", vista]
    return "\n".join(lineas) + "\n"


def _tiene_temas(html: Path) -> bool:
    """Si la página cambia con el tema de Windows (y está encendido revisar_temas)."""
    if not CONFIG.get("laboratorio", {}).get("revisar_temas", True):
        return False
    try:
        texto = html.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return any(s in texto for s in SENALES_DE_TEMA)


def revisar_temas(html: Path, salida: Path, tiempo_max_s: float = 30, movil: bool = False) -> dict:
    """La misma página en noche y en día (prefers-color-scheme), para revisar un diseño en los dos."""
    return {"noche": revisar(html, salida, tiempo_max_s, esquema="dark", movil=movil),
            "dia": revisar(html, salida, tiempo_max_s, esquema="light", movil=movil)}


def revisar_archivo(html: Path, temas: bool = False, movil: bool = False, describir: str = "") -> dict:
    """Revisa un HTML y guarda las capturas en datos\\revisiones\\<nombre>\\: la lógica común del
    script scripts\\revisar_pagina.py y de la herramienta MCP revisar_pagina. Con temas, en día y en
    noche; con describir, la pista de bonsai por cada captura."""
    salida = DATOS / "revisiones" / html.stem
    resultados = (revisar_temas(html, salida, movil=movil) if temas
                  else {"normal": revisar(html, salida, movil=movil)})
    for r in resultados.values():
        if describir and r.get("captura"):
            # «describir» es también el argumento (el pedido a bonsai); la función se busca en el módulo.
            r["vista"] = globals()["describir"](Path(r["captura"]), describir)
    return resultados


def revisar_tarea(tid: int, hechos: list[dict], con, pedido: str | None = None) -> list[dict]:
    """Revisa hasta tres HTML y guarda capturas e informes sin poder tumbar la tarea."""
    if not CONFIG.get("laboratorio", {}).get("revisar_paginas", True):
        return []
    try:
        t = registro.tarea(con, tid)
    except Exception:
        t = {}
    if pedido is None:
        pedido = str(t.get("especificacion") or "").split(MARCA_INTENTO)[0]
    contexto = f"{t.get('titulo', '')}\n{pedido}".strip()
    resultados = []
    paginas = [a for a in hechos if a.get("tipo") == "html"][:3]
    for a in paginas:
        nombre = str(a.get("nombre") or "pagina.html")
        vista = ""
        try:
            p = artefactos.resolver(t, a["ruta"], a["base"])
            salida = artefactos.CARPETA_NEUTRON / str(tid)
            salida.mkdir(parents=True, exist_ok=True)
            r = revisar(p, salida)
            if _tiene_temas(p):
                r["claro"] = revisar(p, salida, esquema="light")
        except Exception as e:
            r = {"ok": None, "error": f"No se pudo preparar la revisión: {e}"}
        captura = r.get("captura", "")
        claro = r.get("claro") or {}
        if claro.get("captura"):
            try:
                artefactos.registrar(tid, Path(claro["captura"]).name, "imagen", base="neutron",
                                     origen="neutron", con=con)
            except Exception:
                pass
        if captura:
            try:
                artefactos.registrar(tid, Path(captura).name, "imagen", base="neutron",
                                     origen="neutron", con=con)
            except Exception:
                pass
            if CONFIG.get("laboratorio", {}).get("describir_capturas", True):
                try:
                    vista = describir(Path(captura), contexto)
                except Exception:
                    vista = ""
        try:
            texto = informe(nombre, r, vista)
            artefactos.guardar_de_neutron(tid, f"revision-{nombre}.md", texto, "reporte", con)
        except Exception:
            pass
        errores = len(r.get("errores_consola", [])) + len(r.get("errores_js", []))
        blanco = "en blanco" if r.get("en_blanco") else "con contenido" if r.get("ok") is not None else "sin revisar"
        try:
            registro.evento(con, tid, f"🔎 página revisada: {nombre} · {errores} error(es) · "
                            f"{blanco} · bonsai: {vista[:120]}")
        except Exception:
            pass
        r["nombre"] = nombre
        r["vista"] = vista
        resultados.append(r)
    return resultados
