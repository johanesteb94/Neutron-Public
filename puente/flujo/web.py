"""Nivel 1: las manos web (Playwright con Edge, sin red) y la revisión de bocetos HTML y videos.

Todo corre en este equipo. El navegador solo habla con 127.0.0.1/localhost: cualquier otra petición se corta (y se
cuenta), así una app o un boceto no pueden mandar nada afuera durante la prueba. La app de una tarea corre sobre una
COPIA desechable en la jaula (como la prueba de seguridad), porque llenar formularios escribe datos.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import secrets
import shutil
import subprocess
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .. import jaula, procesos, sala
from . import _norm

LOCALES = {"127.0.0.1", "localhost", "::1"}
ESCRITORIO = (1280, 800)
CELULAR = (390, 844)
VIDEOS = {".mp4", ".webm", ".mov", ".m4v", ".mkv", ".ogv"}
# Scripts que los antivirus inyectan en cada página (medido aquí: Kaspersky). Se cortan igual, sin contarlos.
INYECTADOS = ("kaspersky-labs.com", "avast.com", "avg.com", "eset.com", "bitdefender.net", "norton.com")
HTMLS = {".html", ".htm"}

_OBSERVAR = r"""
() => {
  document.querySelectorAll('[data-nx]').forEach(e => e.removeAttribute('data-nx'));
  const sel = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=link],' +
              '[role=checkbox],[role=radio],[role=switch],[role=tab],[role=menuitem],[role=option],[contenteditable=true]';
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const limpio = t => (t || '').replace(/\s+/g, ' ').trim();
  const nombre = e => {
    if (e.getAttribute('aria-label')) return e.getAttribute('aria-label');
    const ids = e.getAttribute('aria-labelledby');
    if (ids) { const t = ids.split(' ').map(i => document.getElementById(i)?.innerText || '').join(' '); if (limpio(t)) return t; }
    // El texto de la etiqueta SIN el del propio control (una lista dentro de su etiqueta traía sus opciones).
    const sinMi = l => { const c = l.cloneNode(true); c.querySelectorAll('select,input,textarea,button').forEach(x => x.remove());
                         return c.textContent; };
    if (e.labels && e.labels.length) { const t = [...e.labels].map(sinMi).join(' '); if (limpio(t)) return t; }
    const padre = e.closest('label'); if (padre && limpio(sinMi(padre))) return sinMi(padre);
    if (e.placeholder) return e.placeholder;
    if (e.title) return e.title;
    if (e.alt) return e.alt;
    if (['submit','button','reset'].includes(e.type) && e.value) return e.value;
    if (limpio(e.innerText)) return e.innerText;
    return e.name || e.id || '';
  };
  const rol = e => {
    const r = e.getAttribute('role'); if (r) return r;
    const t = e.tagName.toLowerCase();
    if (t === 'a') return 'link'; if (t === 'button' || t === 'summary') return 'button';
    if (t === 'select') return 'combobox'; if (t === 'textarea') return 'textbox';
    if (e.isContentEditable) return 'textbox';
    const ty = (e.type || 'text').toLowerCase();
    if (['submit','button','reset','image'].includes(ty)) return 'button';
    if (ty === 'checkbox' || ty === 'radio') return ty;
    if (ty === 'search') return 'searchbox'; if (ty === 'number') return 'spinbutton';
    return 'textbox';
  };
  const out = []; let i = 0;
  for (const e of document.querySelectorAll(sel)) {
    if (!vis(e) || out.length >= 80) continue;
    const ref = 'e' + (++i); e.setAttribute('data-nx', ref);
    const item = { ref, rol: rol(e), nombre: limpio(nombre(e)).slice(0, 80), habilitado: !e.disabled };
    if (e.tagName === 'SELECT') item.opciones = [...e.options].map(o => limpio(o.text)).slice(0, 15);
    if ('value' in e && !['submit','button','reset'].includes(e.type) && e.tagName !== 'SELECT' && e.type !== 'checkbox')
      item.valor = String(e.value || '').slice(0, 60);
    if (e.type === 'checkbox' || e.type === 'radio') item.valor = e.checked ? 'marcado' : 'sin marcar';
    out.push(item);
  }
  return { elementos: out, texto: limpio(document.body ? document.body.innerText : '').slice(0, 4000),
           titulo: document.title || '' };
}
"""


def _local(url: str) -> bool:
    u = urlsplit(url)
    return u.scheme in ("data", "blob", "about") or (u.scheme in ("http", "https", "ws", "wss")
                                                     and (u.hostname or "") in LOCALES)


class ManosWeb:
    """Un navegador (Edge, o el Chromium de Playwright si no hay Edge) que solo ve este equipo."""

    def __init__(self, url: str, ancho: int = ESCRITORIO[0], alto: int = ESCRITORIO[1], movil: bool = False):
        if not _local(url):
            raise ValueError(f"Solo se prueba lo que corre en este equipo, y esta dirección no lo es: {url}")
        self.url, self.ancho, self.alto, self.movil = url, ancho, alto, movil
        self.errores: list[str] = []
        self.cortadas: list[str] = []
        self.fallidas: list[str] = []
        self._p = self._nav = self._pagina = None

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._p = sync_playwright().start()
        try:
            self._nav = self._p.chromium.launch(channel="msedge", headless=True)
        except Exception:  # noqa: BLE001 — sin Edge, el Chromium de Playwright (sin H.264)
            self._nav = self._p.chromium.launch(headless=True)
        contexto = self._nav.new_context(viewport={"width": self.ancho, "height": self.alto}, is_mobile=self.movil,
                                         has_touch=self.movil, service_workers="block")
        contexto.route("**/*", self._enrutar)
        self._pagina = contexto.new_page()
        self._pagina.on("console", lambda m: m.type == "error" and self._error(m.text))
        self._pagina.on("pageerror", lambda e: self._error(f"Excepción sin atrapar: {e}"))
        self._pagina.on("requestfailed", lambda q: _local(q.url) and self.fallidas.append(q.url))
        self._pagina.on("response", lambda r: r.status >= 400 and _local(r.url) and "favicon" not in r.url
                        and self.fallidas.append(f"{r.status} {r.url}"))
        self._pagina.goto(self.url, wait_until="load", timeout=20_000)
        self._quieto()
        return self

    def __exit__(self, *exc):
        with contextlib.suppress(Exception):
            self._nav.close()
        with contextlib.suppress(Exception):
            self._p.stop()

    def _enrutar(self, route):
        url = route.request.url
        if _local(url) or url.startswith("file:"):
            return route.continue_()
        if (urlsplit(url).hostname or "").endswith(INYECTADOS):
            return route.abort()  # lo mete el antivirus del equipo en toda página: se corta, pero no es de la app
        self.cortadas.append(url)
        return route.abort()

    def _error(self, texto: str) -> None:
        if "favicon" in texto or "net::ERR_FAILED" in texto:  # lo que cortamos nosotros no es un error de la app
            return
        if texto not in self.errores:
            self.errores.append(texto)

    def _quieto(self) -> None:
        with contextlib.suppress(Exception):
            self._pagina.wait_for_load_state("networkidle", timeout=3000)

    @property
    def pagina(self):
        return self._pagina

    def observar(self) -> dict:
        obs = self._pagina.evaluate(_OBSERVAR)
        obs["url"] = self._pagina.url
        return obs

    def hacer(self, paso: dict) -> dict:
        p, accion = self._pagina, paso["accion"]
        try:
            if accion == "tecla":
                p.keyboard.press(paso["texto"])
            elif accion == "esperar":
                p.get_by_text(paso["texto"], exact=False).first.wait_for(state="visible", timeout=6000)
            else:
                el = p.locator(f'[data-nx="{paso["ref"]}"]')
                if accion == "clic":
                    el.click(timeout=6000)
                elif accion == "escribir":
                    el.fill(str(paso["texto"]), timeout=6000)
                elif accion == "marcar":
                    el.check(timeout=6000)
                elif accion == "elegir":
                    try:
                        el.select_option(label=str(paso["texto"]), timeout=6000)
                    except Exception:  # noqa: BLE001 — por valor si no hay etiqueta igual
                        el.select_option(str(paso["texto"]), timeout=6000)
            self._quieto()
            return {"ok": True}
        except Exception as e:  # noqa: BLE001 — se le cuenta al modelo y al informe en palabras
            return {"ok": False, "detalle": str(e).splitlines()[0][:160]}

    def captura(self, archivo: Path) -> None:
        self._pagina.screenshot(path=str(archivo))

    def comprobar(self, c: dict) -> tuple[bool, str]:
        valor, tipo = str(c.get("valor") or ""), c["tipo"]
        try:
            texto = _norm(self._pagina.inner_text("body", timeout=4000))
        except Exception:  # noqa: BLE001
            texto = ""
        if tipo == "texto":
            return (_norm(valor) in texto, "aparece en la pantalla" if _norm(valor) in texto else "no aparece")
        if tipo == "no_texto":
            return (_norm(valor) not in texto, "no aparece" if _norm(valor) not in texto else "sí aparece")
        if tipo == "url":
            return (valor in self._pagina.url, f"la dirección es {urlsplit(self._pagina.url).path or '/'}")
        if tipo == "elemento":
            nombres = [_norm(e["nombre"]) for e in self.observar()["elementos"]]
            ok = any(_norm(valor) in n for n in nombres) or _norm(valor) in texto
            return ok, "está en la pantalla" if ok else "no está en la pantalla"
        if tipo == "sin_errores":
            return (not self.errores, "consola limpia" if not self.errores else f"{len(self.errores)} error(es)")
        return False, f"criterio desconocido: {tipo}"


# ---- Servir una carpeta (bocetos y videos) ------------------------------------------------------------------

@contextlib.contextmanager
def servir(carpeta: Path):
    """Un servidor estático SOLO de esa carpeta, en un puerto libre de 127.0.0.1, mientras dure el bloque."""
    servidor = ThreadingHTTPServer(("127.0.0.1", 0),
                                   lambda *a, **k: sala._Manejador(*a, directory=str(carpeta), **k))
    hilo = threading.Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        yield f"http://127.0.0.1:{servidor.server_address[1]}"
    finally:
        servidor.shutdown()
        servidor.server_close()


@contextlib.contextmanager
def app_en_copia(carpeta, perfil: dict | None):
    """La app de la tarea encendida sobre una copia desechable (en la jaula, sin red). Devuelve la sala."""
    from .. import ataque
    salud = ((perfil or {}).get("salud") or "").strip()
    if salud and urlsplit(salud).hostname not in LOCALES:
        raise ValueError(f"La dirección del proyecto ({salud}) no es de este equipo.")
    if salud and ataque._ocupado(salud):
        raise ValueError(f"Ya hay algo respondiendo en {salud}: puede ser tu app de verdad, con tus datos. Ciérrala "
                         "y vuelve a intentarlo.")
    base = jaula.carpeta(f"flujo-{secrets.token_hex(4)}")
    sid = None
    try:
        ataque._copiar(Path(carpeta).resolve(), base / "app")
        s = sala.levantar(base / "app", perfil=perfil)
        sid = s.get("id")
        if not (s.get("url") and s.get("estado") == "corriendo"):
            raise ValueError(s.get("motivo") or "La app no quedó encendida: revisa «probar» y «salud» del proyecto.")
        yield s
    finally:
        if sid:
            sala.detener(sid)
        ataque._borrar(base)


# ---- Bocetos HTML -------------------------------------------------------------------------------------------

_REVISAR_HTML = r"""
() => {
  // El ancho de diseño, no innerWidth: en el celular el navegador aleja el zoom para que quepa lo ancho y
  // innerWidth crece con él (medido: 390 → 908), así el desborde se escondía.
  const ancho = document.documentElement.clientWidth, salen = [];
  for (const e of document.body ? document.body.querySelectorAll('*') : []) {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (r.width === 0 || s.position === 'fixed' || s.visibility === 'hidden') continue;
    if (r.right > ancho + 2 && r.left < ancho) {
      const nombre = e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') +
        (e.classList.length ? '.' + [...e.classList].slice(0, 2).join('.') : '');
      if (!salen.includes(nombre)) salen.push(nombre);
    }
    if (salen.length >= 6) break;
  }
  const rotas = [...document.images].filter(i => i.complete && i.naturalWidth === 0 && i.getAttribute('src'))
                 .map(i => i.getAttribute('src')).slice(0, 10);
  const enlaces = [...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href'))
                 .filter(h => h && !/^(https?:|mailto:|tel:|#|javascript:|data:)/i.test(h)).slice(0, 60);
  const texto = (document.body ? document.body.innerText : '').trim().length;
  const visuales = document.querySelectorAll('img,canvas,svg,video').length;
  return { desborde: document.documentElement.scrollWidth - ancho, salen, rotas, enlaces, texto, visuales,
           viewport: !!document.querySelector('meta[name=viewport]') };
}
"""


def _huella_png(pagina) -> str:
    return hashlib.sha256(pagina.screenshot()).hexdigest()


def revisar_html(archivo, carpeta_informe: Path | None = None, animada: bool = False) -> dict:
    """Un boceto o una página HTML, como la vería una persona en escritorio y en celular. Lo juzga el código:
    errores de la consola, recursos que no cargan, imágenes rotas, enlaces locales rotos, página vacía y lo que se
    sale de la pantalla en el celular. Con `animada`, comprueba además que algo se mueva."""
    archivo = Path(archivo).resolve()
    if archivo.suffix.lower() not in HTMLS or not archivo.is_file():
        raise ValueError(f"No es un archivo HTML: {archivo}")
    raiz = archivo.parent
    hallazgos, vistas = [], {}
    if carpeta_informe:
        carpeta_informe.mkdir(parents=True, exist_ok=True)
    with servir(raiz) as base:
        for nombre, (ancho, alto), movil in (("escritorio", ESCRITORIO, False), ("celular", CELULAR, True)):
            with ManosWeb(f"{base}/{archivo.name}", ancho, alto, movil) as m:
                d = m.pagina.evaluate(_REVISAR_HTML)
                if carpeta_informe:
                    m.captura(carpeta_informe / f"{nombre}.png")
                if animada and nombre == "escritorio":
                    huellas = []
                    for _ in range(3):
                        huellas.append(_huella_png(m.pagina))
                        m.pagina.wait_for_timeout(700)
                    d["se_mueve"] = len(set(huellas)) > 1
                d.update(errores=list(m.errores), fallidas=list(m.fallidas), cortadas=len(m.cortadas))
                vistas[nombre] = d
    esc, cel = vistas["escritorio"], vistas["celular"]

    def falla(grave, texto):
        hallazgos.append({"nivel": "falla" if grave else "aviso", "texto": texto})

    for e in dict.fromkeys(esc["errores"] + cel["errores"]):
        falla(True, f"Error en la consola: {e[:160]}")
    for f in dict.fromkeys(esc["fallidas"] + cel["fallidas"]):
        falla(True, f"No carga: {f[:160]}")
    for img in esc["rotas"]:
        falla(True, f"Imagen rota: {img}")
    for href in esc["enlaces"]:
        destino = (raiz / unquote(href.split("#")[0].split("?")[0])).resolve()
        if href.split("#")[0] and not destino.exists():
            falla(True, f"Enlace a un archivo que no existe: {href}")
    if esc["texto"] < 5 and not esc["visuales"]:
        falla(True, "La página sale vacía")
    if cel["desborde"] > 2:
        falla(True, f"En el celular la página se sale {cel['desborde']} px a la derecha (hay que desplazarse de lado). "
                    f"Se salen: {', '.join(cel['salen']) or 'no se sabe qué'}")
    if esc["desborde"] > 2:
        falla(False, f"En escritorio la página se sale {esc['desborde']} px a la derecha")
    if not esc["viewport"]:
        falla(False, 'No tiene <meta name="viewport">: en el celular se arma a 980 px y todo se ve diminuto')
    if esc["cortadas"]:
        falla(False, f"Pide {esc['cortadas']} cosa(s) de internet (fuentes, librerías…): en la prueba se cortaron. "
                     "Si el boceto las necesita, se verá distinto sin conexión")
    if animada and not esc.get("se_mueve"):
        falla(True, "Debía estar animada y no se mueve en 2 segundos")
    grave = any(h["nivel"] == "falla" for h in hallazgos)
    return {"tipo": "html", "archivo": archivo.name, "veredicto": "falló" if grave else "pasó",
            "hallazgos": hallazgos, "capturas": ["escritorio.png", "celular.png"] if carpeta_informe else []}


# ---- Videos -------------------------------------------------------------------------------------------------

def _ffprobe() -> str | None:
    from .. import ffmpeg
    if shutil.which("ffprobe"):
        return shutil.which("ffprobe")
    ruta = ffmpeg.ruta()
    if not ruta:
        return None
    junto = Path(ruta).with_name("ffprobe.exe" if Path(ruta).suffix.lower() == ".exe" else "ffprobe")
    return str(junto) if junto.is_file() else None


def ficha_video(archivo: Path) -> dict | None:
    """Lo que dice el archivo (ffprobe): duración, tamaño, códec, cuadros por segundo, audio y color."""
    exe = _ffprobe()
    if not exe:
        return None
    r = procesos.correr([exe, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(archivo)],
                        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        return None
    video = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = [s for s in d.get("streams", []) if s.get("codec_type") == "audio"]
    if not video:
        return {"video": False}
    num, _, den = str(video.get("avg_frame_rate") or "0/1").partition("/")
    return {"video": True, "codec": video.get("codec_name"), "ancho": video.get("width"), "alto": video.get("height"),
            "fps": round(float(num) / float(den or 1), 2) if float(den or 1) else 0,
            "duracion": round(float(d.get("format", {}).get("duration") or video.get("duration") or 0), 2),
            "audio": bool(audio), "pixeles": video.get("pix_fmt"),
            "color": video.get("color_primaries") or video.get("color_space") or video.get("color_transfer")
            or "sin anotar"}


def _cuadro(archivo: Path, t: float, captura: Path | None) -> dict | None:
    """Un cuadro en el segundo t, medido con FFmpeg (exacto y repetible: el navegador sin ventana no siempre repinta
    el video al saltar de tiempo). Brillo y contraste en gris 64×36, y una captura si se pide."""
    from .. import ffmpeg
    if not ffmpeg.ruta():
        return None
    sin_ventana = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    r = procesos.correr([ffmpeg.exe(), "-v", "error", "-ss", str(t), "-i", str(archivo), "-frames:v", "1",
                         "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"],
                        capture_output=True, timeout=60, creationflags=sin_ventana)
    datos = r.stdout or b""
    if len(datos) < 64 * 36:
        return None
    n = len(datos)
    media = sum(datos) / n
    variacion = (sum((b - media) ** 2 for b in datos) / n) ** 0.5
    cuadro = {"t": t, "media": round(media), "variacion": round(variacion),
              "huella": hashlib.sha256(bytes(b >> 3 for b in datos)).hexdigest()[:12]}
    if captura:
        procesos.correr([ffmpeg.exe(), "-v", "error", "-ss", str(t), "-i", str(archivo), "-frames:v", "1",
                         "-vf", "scale=480:-2", "-y", str(captura)], capture_output=True, timeout=60,
                        creationflags=sin_ventana)
        if captura.is_file():
            cuadro["captura"] = captura.name
    return cuadro


_REPRODUCIR = """() => new Promise(ok => { const v = document.querySelector('video');
  const fin = (extra) => ok(Object.assign({ duracion: v.duration, ancho: v.videoWidth, alto: v.videoHeight,
                                            error: v.error ? v.error.code : 0, avanza: v.currentTime }, extra || {}));
  const jugar = () => { v.play().then(() => setTimeout(() => { v.pause(); fin(); }, 1200))
                         .catch(e => fin({ no_reproduce: String(e) })); };
  if (v.readyState >= 1) jugar(); else { v.onloadedmetadata = jugar; }
  v.onerror = () => fin(); setTimeout(() => fin({ sin_respuesta: true }), 12000); })"""


def revisar_video(archivo, carpeta_informe: Path | None = None, muestras: int = 8,
                  ancho: int = 0, alto: int = 0) -> dict:
    """¿El video se reproduce en un navegador y se ve algo? El código lo juzga: que cargue, su duración y tamaño
    (ffprobe si está), cuadros negros o vacíos y si se queda congelado. Deja cuadros de muestra como evidencia."""
    archivo = Path(archivo).resolve()
    if archivo.suffix.lower() not in VIDEOS or not archivo.is_file():
        raise ValueError(f"No es un archivo de video: {archivo}")
    hallazgos, ficha = [], ficha_video(archivo)

    def falla(grave, texto):
        hallazgos.append({"nivel": "falla" if grave else "aviso", "texto": texto})

    if ficha is not None and not ficha.get("video"):
        falla(True, "El archivo no trae una pista de video")
    if carpeta_informe:
        carpeta_informe.mkdir(parents=True, exist_ok=True)
    cuadros, info = [], {}
    # 1) ¿Se reproduce en un navegador? (Edge: lee H.264; el Chromium de Playwright no.)
    with servir(archivo.parent) as base:
        with ManosWeb(f"{base}/") as m:
            m.pagina.set_content(f"<!doctype html><body style='margin:0;background:#000'><video muted preload='auto' "
                                 f"style='width:100%' src='{base}/{archivo.name}'></video></body>")
            info = m.pagina.evaluate(_REPRODUCIR)
    dur = float(info.get("duracion") or 0)
    if info.get("error") or not dur or dur != dur:
        falla(True, "El navegador no pudo reproducirlo" + (f" (error {info['error']}: formato o códec que los "
                    "navegadores no leen)" if info.get("error") else ""))
    elif info.get("no_reproduce") or float(info.get("avanza") or 0) <= 0:
        falla(True, "Carga, pero al darle reproducir no avanza")
    # 2) ¿Se ve algo? Cuadros repartidos en todo el video, medidos con FFmpeg.
    duracion = dur if dur and dur == dur else float((ficha or {}).get("duracion") or 0)
    for i in range(muestras if duracion else 0):
        t = round(duracion * (i + 0.5) / muestras, 2)
        cuadro = _cuadro(archivo, t, carpeta_informe / f"cuadro-{i + 1:02d}.png" if carpeta_informe else None)
        if cuadro:
            cuadros.append(cuadro)
    if cuadros:
        negros = [c for c in cuadros if c["media"] < 14 and c["variacion"] < 8]
        vacios = [c for c in cuadros if c["variacion"] < 3 and c not in negros]
        if len(negros) == len(cuadros):
            falla(True, "Todos los cuadros de muestra salen negros")
        elif len(negros) > len(cuadros) // 2:
            falla(False, f"{len(negros)} de {len(cuadros)} cuadros salen negros")
        elif [c for c in negros if c is not cuadros[0] and c is not cuadros[-1]]:
            falla(False, "Hay cuadros negros en la mitad del video (no al principio ni al final)")
        if len(vacios) == len(cuadros):
            falla(True, "Todos los cuadros son de un solo color: no se ve nada")
        if len({c["huella"] for c in cuadros}) == 1 and len(cuadros) > 1:
            falla(True, "El video se queda congelado: todos los cuadros de muestra son iguales")
    real_ancho = (ficha or {}).get("ancho") or info.get("ancho")
    real_alto = (ficha or {}).get("alto") or info.get("alto")
    if ancho and alto and (real_ancho, real_alto) != (ancho, alto):
        falla(True, f"Mide {real_ancho}×{real_alto}, se esperaba {ancho}×{alto}")
    if ficha and ficha.get("video") and ficha.get("color") == "sin anotar":
        falla(False, "El color no está anotado (BT.709): algunas redes lo muestran desteñido")
    grave = any(h["nivel"] == "falla" for h in hallazgos)
    return {"tipo": "video", "archivo": archivo.name, "veredicto": "falló" if grave else "pasó",
            "hallazgos": hallazgos, "ficha": ficha, "navegador": info, "cuadros": cuadros}


def informe_revision(r: dict, titulo: str) -> str:
    cabeza = "Se ve bien: nada de lo que se comprueba falló." if r["veredicto"] == "pasó" else \
        "Hay problemas que se ven."
    t = [f"# Revisión de {'boceto' if r['tipo'] == 'html' else 'video'}: {titulo}", "", f"**{cabeza}**", ""]
    if r.get("ficha"):
        f = r["ficha"]
        if f.get("video"):
            t += [f"{f['ancho']}×{f['alto']} · {f['duracion']} s · {f['fps']} cuadros/s · {f['codec']} · "
                  f"{'con audio' if f['audio'] else 'sin audio'} · color {f['color']}", ""]
    for nivel, nombre in (("falla", "Problemas"), ("aviso", "Avisos")):
        lista = [h["texto"] for h in r["hallazgos"] if h["nivel"] == nivel]
        if lista:
            t += [f"## {nombre}", ""] + [f"- {x}" for x in lista] + [""]
    if r["tipo"] == "video" and r.get("cuadros"):
        t += ["## Cuadros de muestra", ""] + [f"- {c['t']} s: brillo {c['media']}, contraste {c['variacion']}"
                                              for c in r["cuadros"]]
    return "\n".join(t)
