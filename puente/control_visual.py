"""Control visual: revisa una animación HTML (contrato de video-por-codigo) ANTES de renderizarla.

Lo que un modelo pequeño no ve al escribir el código y sí se ve en el video: textos fuera de la zona segura, que se
salen de su caja, que se pisan, con poco contraste, demasiadas palabras o niveles de texto, y animaciones que no son
deterministas (CSS @keyframes, transition, timers). Sin modelo: se mide en la página con Playwright, sin red, en
varios instantes de la línea de tiempo.

`revisar_fuente(texto)` lee el código; `evaluar(elementos, ancho, alto, t)` juzga lo medido en un instante (pura, se
prueba sin navegador); `revisar(html, ...)` abre la página, recorre los instantes y junta todo.
"""

import re
import time
from pathlib import Path

# El JS que mide los textos visibles en el instante actual. Un «texto» es el elemento más profundo que tiene texto
# propio (nodo de texto hijo no vacío). Devuelve caja, tamaño de letra, colores y si se desborda.
_MEDIR = r"""
() => {
  const vw = window.innerWidth, vh = window.innerHeight;
  const opacidad = el => { let o = 1; for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const s = getComputedStyle(e); if (s.display === 'none' || s.visibility === 'hidden') return 0;
      o *= parseFloat(s.opacity || '1'); } return o; };
  const fondo = el => { for (let e = el; e && e.nodeType === 1; e = e.parentElement) {
      const s = getComputedStyle(e);
      if (s.backgroundImage && s.backgroundImage !== 'none') return {imagen: true};
      const c = s.backgroundColor; if (c && !/rgba\([^)]*,\s*0\)$/.test(c) && c !== 'transparent') return {color: c}; }
      return {color: getComputedStyle(document.body).backgroundColor || 'rgb(255,255,255)'}; };
  // Puntos de los trazos SVG en pantalla (cada ~12 px de cada forma): para ver si una frase grande queda encima del
  // dibujo. Cada punto se confirma con elementsFromPoint: la forma tiene que estar ahí y sin un fondo que la tape.
  const FORMAS = 'path, rect, line, circle, ellipse, polyline, polygon';
  const tapa = e => { const s = getComputedStyle(e);
    return (s.backgroundImage && s.backgroundImage !== 'none') || !/rgba\([^)]*,\s*0\)$|transparent/.test(s.backgroundColor); };
  let puntos = null;
  const trazos = () => { if (puntos) return puntos; puntos = [];
    for (const f of document.querySelectorAll(FORMAS)) {
      if (!(f instanceof SVGGeometryElement) || f.closest('text, defs, clipPath, mask, pattern')) continue;
      if (opacidad(f) < 0.3) continue;
      let largo = 0; try { largo = f.getTotalLength(); } catch (e) { continue; }
      const m = f.getScreenCTM(); if (!m || !largo) continue;
      const pasos = Math.min(400, Math.ceil(largo * Math.max(Math.abs(m.a), 0.05) / 12));
      for (let k = 0; k <= pasos; k++) { const q = f.getPointAtLength(largo * k / pasos);
        puntos.push({x: m.a * q.x + m.c * q.y + m.e, y: m.b * q.x + m.d * q.y + m.f, forma: f}); } }
    return puntos; };
  const sobreDibujo = (el, r) => { let n = 0;
    for (const q of trazos()) {
      if (q.x < r.left || q.x > r.right || q.y < r.top || q.y > r.bottom || q.x >= vw || q.y >= vh) continue;
      for (const e of document.elementsFromPoint(q.x, q.y)) {
        if (e === q.forma) { n++; break; }
        if (!(e instanceof SVGElement) && !el.contains(e) && !e.contains(el) && tapa(e)) break; } }
    return n; };
  const salida = [];
  for (const el of document.body.querySelectorAll('*')) {
    if (['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(el.tagName)) continue;
    const nodos = Array.from(el.childNodes).filter(n => n.nodeType === 3 && n.textContent.trim());
    const propio = nodos.map(n => n.textContent).join(' ').trim();
    if (!propio) continue;
    // La caja de la TINTA (lo que ocupan las letras), no la del elemento: un bloque de ancho completo no es un texto
    // que se sale, y el texto de un hijo no cuenta como del padre.
    let r = null;
    for (const n of nodos) { const rg = document.createRange(); rg.selectNodeContents(n);
      for (const q of rg.getClientRects()) { if (q.width < 1 || q.height < 1) continue;
        r = r ? {left: Math.min(r.left, q.left), top: Math.min(r.top, q.top), right: Math.max(r.right, q.right),
                 bottom: Math.max(r.bottom, q.bottom)} : {left: q.left, top: q.top, right: q.right, bottom: q.bottom}; } }
    if (!r) continue;
    r.width = r.right - r.left; r.height = r.bottom - r.top;
    const o = opacidad(el); if (o < 0.15) continue;
    if (r.right < 0 || r.bottom < 0 || r.left > vw || r.top > vh) continue;
    const s = getComputedStyle(el);
    salida.push({
      texto: propio.slice(0, 80), palabras: propio.split(/\s+/).filter(Boolean).length,
      x: r.left, y: r.top, ancho: r.width, alto: r.height,
      letra: parseFloat(s.fontSize), color: s.color, fondo: fondo(el), opacidad: o,
      // Se corta solo si su caja lo esconde (overflow hidden/clip); si no, la tinta que se sale ya la ven las otras
      // reglas (fuera de cuadro, se pisan). En SVG clientWidth no mide el texto.
      desborda: !(el instanceof SVGElement) && /hidden|clip/.test(s.overflowX + s.overflowY)
                && el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 2,
      subtitulo: !!el.closest('[data-nv="subtitulo"], .subtitulos, .subtitulo'),
      sobreDibujo: parseFloat(s.fontSize) >= 48 ? sobreDibujo(el, r) : 0,
    });
  }
  return salida;
}
"""

# Lo que rompe el contrato determinista o sale a la red.
_PROHIBIDO = (
    (r"@keyframes", "usa @keyframes: el video captura cuadro a cuadro y CSS no se detiene en t; anima en neutronSeek"),
    (r"(?<![-\w])transition\s*:", "usa transition de CSS: se ve distinto en cada render; anima en neutronSeek"),
    (r"\bsetTimeout\s*\(|\bsetInterval\s*\(", "usa timers: dependen del reloj real; todo debe salir de t"),
    (r"\brequestAnimationFrame\s*\(", "usa requestAnimationFrame: el video no corre en tiempo real"),
    (r"fonts\.googleapis|fonts\.gstatic|<link[^>]+https?://|<script[^>]+src=[\"']https?://",
     "carga algo de internet: la página corre sin red (fuentes del sistema y todo en el archivo)"),
    (r"Math\.random\s*\(", "usa Math.random sin semilla: cada cuadro saldría distinto; usa un generador con semilla"),
)


def avisos_fuente(texto: str) -> list[str]:
    """Señales de «diapositiva» en el código: escenas hechas como láminas que se prenden y se apagan."""
    avisos = []
    secciones = len(re.findall(r"<section\b", texto, flags=re.IGNORECASE))
    if secciones >= 3:
        avisos.append(f"{secciones} <section>: si cada escena es una lámina que se apaga y otra se prende, parece "
                      "PowerPoint; el mundo se mueve (cámara, objeto que cruza), no las láminas")
    return avisos


def revisar_fuente(texto: str) -> list[str]:
    """Errores que se ven en el código sin abrirlo: lo que rompe el contrato de video-por-codigo."""
    errores = []
    # requestAnimationFrame vale SOLO en la vista previa que se enciende con ?play (la skill video-por-codigo lo
    # permite): el render nunca pasa ?play y llama a neutronSeek(t) directo.
    vista_previa = re.search(r"location\.search[^\n]{0,40}play|play[^\n]{0,40}location\.search", texto) is not None
    for patron, motivo in _PROHIBIDO:
        if vista_previa and "requestAnimationFrame" in patron:
            continue
        if re.search(patron, texto, flags=re.IGNORECASE):
            errores.append(motivo)
    if "neutronSeek" not in texto or "neutronDuracion" not in texto:
        errores.append("no cumple el contrato: faltan window.neutronDuracion y window.neutronSeek(t)")
    return errores


def zona_segura(ancho: int, alto: int) -> dict:
    """Márgenes seguros en píxeles. Vertical (9:16): lados 6 %, arriba 12 %, abajo 18 % (ahí van subtítulos y la
    interfaz de las redes). Horizontal o cuadrado: 5 % en todos los lados."""
    if alto > ancho:
        return {"izq": round(ancho * 0.06), "der": round(ancho * 0.06),
                "arriba": round(alto * 0.12), "abajo": round(alto * 0.18)}
    m = round(min(ancho, alto) * 0.05)
    return {"izq": m, "der": m, "arriba": m, "abajo": m}


def _rgb(css: str):
    m = re.match(r"rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)(?:[ ,/]+([\d.]+%?))?", css or "")
    if not m:
        return None
    a = m.group(4)
    alfa = 1.0 if a is None else (float(a[:-1]) / 100 if a.endswith("%") else float(a))
    return (float(m.group(1)), float(m.group(2)), float(m.group(3)), alfa)


def _luminancia(r, g, b) -> float:
    def canal(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * canal(r) + 0.7152 * canal(g) + 0.0722 * canal(b)


def contraste(color: str, fondo: str):
    """Razón de contraste WCAG entre dos colores CSS rgb()/rgba(); None si no se puede leer. El alfa del texto se
    mezcla sobre el fondo."""
    c, f = _rgb(color), _rgb(fondo)
    if not c or not f:
        return None
    a = c[3]
    mezcla = tuple(c[i] * a + f[i] * (1 - a) for i in range(3))
    l1, l2 = _luminancia(*mezcla), _luminancia(*f[:3])
    alto, bajo = max(l1, l2), min(l1, l2)
    return round((alto + 0.05) / (bajo + 0.05), 2)


def _cruce(a: dict, b: dict) -> float:
    """Área en común entre dos cajas de texto, como fracción de la más chica.

    La caja de una línea incluye el aire de arriba y de abajo de la fuente: dos renglones de un titular con interlineado
    0,9 se «tocan» sin que las letras se toquen. Se compara el 64 % del centro de cada caja (donde está la tinta)."""
    def nucleo(c):
        return c["y"] + c["alto"] * 0.18, c["alto"] * 0.64
    ay, ah = nucleo(a)
    by, bh = nucleo(b)
    ix = max(0.0, min(a["x"] + a["ancho"], b["x"] + b["ancho"]) - max(a["x"], b["x"]))
    iy = max(0.0, min(ay + ah, by + bh) - max(ay, by))
    menor = min(a["ancho"] * ah, b["ancho"] * bh) or 1
    return ix * iy / menor


def evaluar(elementos: list[dict], ancho: int, alto: int, t: float = 0.0) -> list[dict]:
    """Juzga los textos medidos en un instante. Devuelve hallazgos {tipo, nivel (error|aviso), t, texto, detalle}."""
    z = zona_segura(ancho, alto)
    hallazgos = []

    def hallar(tipo, nivel, el, detalle):
        hallazgos.append({"tipo": tipo, "nivel": nivel, "t": round(t, 2),
                          "texto": (el or {}).get("texto", ""), "detalle": detalle})

    principales = [e for e in elementos if not e.get("subtitulo")]
    for e in elementos:
        der, abajo = e["x"] + e["ancho"], e["y"] + e["alto"]
        if e["x"] < -1 or e["y"] < -1 or der > ancho + 1 or abajo > alto + 1:
            hallar("fuera_de_cuadro", "error", e, "el texto se sale de la pantalla")
        elif e.get("desborda"):
            hallar("desborde", "error", e, "el texto no cabe en su caja y se corta")
        if not e.get("subtitulo"):
            fuera = []
            if e["x"] < z["izq"]:
                fuera.append("izquierda")
            if der > ancho - z["der"]:
                fuera.append("derecha")
            if e["y"] < z["arriba"]:
                fuera.append("arriba")
            if abajo > alto - z["abajo"]:
                fuera.append("abajo (franja de subtítulos)")
            if fuera and e.get("opacidad", 1) >= 0.5:
                hallar("zona_segura", "aviso", e, "fuera de la zona segura por " + ", ".join(fuera))
        fondo = e.get("fondo") or {}
        if fondo.get("color") and e.get("opacidad", 1) >= 0.9:
            r = contraste(e.get("color", ""), fondo["color"])
            grande = e.get("letra", 0) >= 24
            minimo = 3.0 if grande else 4.5
            if r is not None and r < minimo:
                hallar("contraste", "error", e, f"contraste {r}:1 (mínimo {minimo}:1)")
        if not e.get("subtitulo") and e.get("sobreDibujo", 0) >= 2 and e.get("opacidad", 1) >= 0.5:
            hallar("sobre_dibujo", "aviso", e, f"la frase queda encima de trazos del dibujo ({e['sobreDibujo']} puntos "
                   "de trazo): moverla, mover la cámara o darle su zona (un velo o una franja)")
        if not e.get("subtitulo") and re.fullmatch(r"\d{1,2}|\d{1,2}\s*[/—–-].*", e.get("texto", "").strip()):
            hallar("rotulo_ppt", "aviso", e, "rótulo numerado de diapositiva (01, 02…): sobra en un video")
        if not e.get("subtitulo") and e.get("letra", 0) >= 48 and e.get("palabras", 0) > 6:
            hallar("palabras", "aviso", e, f"{e['palabras']} palabras en una frase grande (máximo 5–6 por plano)")

    for i, a in enumerate(principales):
        for b in principales[i + 1:]:
            if _cruce(a, b) > 0.15 and min(a.get("opacidad", 1), b.get("opacidad", 1)) >= 0.5:
                hallar("se_pisan", "error", a, f"se pisa con «{b.get('texto', '')[:40]}»")

    visibles = [e for e in principales if e.get("opacidad", 1) >= 0.5]
    niveles = sorted({round(e["letra"] / 4) * 4 for e in visibles if e.get("letra")})
    if len(niveles) > 3:
        hallazgos.append({"tipo": "niveles", "nivel": "aviso", "t": round(t, 2), "texto": "",
                          "detalle": f"{len(niveles)} tamaños de letra a la vez ({', '.join(map(str, niveles))} px); "
                                     "como mucho dos niveles: frase grande + etiqueta"})
    palabras = sum(e.get("palabras", 0) for e in visibles)
    if palabras > 14:
        hallazgos.append({"tipo": "mucho_texto", "nivel": "aviso", "t": round(t, 2), "texto": "",
                          "detalle": f"{palabras} palabras en pantalla: la voz explica, la pantalla afirma"})
    return hallazgos


def agrupar(hallazgos: list[dict]) -> list[dict]:
    """Une el mismo problema del mismo texto en varios instantes: primer t, último t y cuántas veces."""
    grupos: dict = {}
    for h in hallazgos:
        clave = (h["tipo"], h["texto"], h["detalle"] if h["tipo"] in ("niveles", "mucho_texto") else "")
        g = grupos.get(clave)
        if g is None:
            grupos[clave] = {**h, "desde": h["t"], "hasta": h["t"], "veces": 1}
        else:
            g["hasta"] = h["t"]
            g["veces"] += 1
    orden = {"error": 0, "aviso": 1}
    return sorted(grupos.values(), key=lambda g: (orden.get(g["nivel"], 2), g["desde"]))


def instantes(duracion: float, paso: float = 0.25, tope: int = 400) -> list[float]:
    """Los instantes que se revisan: cada `paso` segundos (más ralo si la pieza es larga) y el último cuadro."""
    if duracion <= 0:
        return [0.0]
    paso = max(paso, duracion / tope)
    n = int(duracion / paso)
    ts = [round(i * paso, 3) for i in range(n + 1) if i * paso < duracion]
    ultimo = round(max(0.0, duracion - 1 / 30), 3)
    if not ts or ts[-1] < ultimo:
        ts.append(ultimo)
    return ts


def revisar(html, ancho: int = 1080, alto: int = 1920, paso: float = 0.25, lanzar=None,
            tiempo_max_s: float = 120) -> dict:
    """Abre la página sin red, la lleva a cada instante con neutronSeek y mide. Devuelve
    {ok, errores, avisos, hallazgos (agrupados), instantes, duracion, segundos}. ok = sin errores."""
    from .html_a_video import _bloquear_red, _lanzar_por_defecto, abrir_navegador

    html = Path(html)
    if not html.is_file() or html.suffix.lower() not in (".html", ".htm"):
        raise ValueError(f"no es una página .html que exista: {html}")
    inicio = time.monotonic()
    fuente = html.read_text(encoding="utf-8", errors="replace")
    errores_fuente = revisar_fuente(fuente)
    avisos_codigo = avisos_fuente(fuente)

    hallazgos: list[dict] = []
    duracion = 0.0
    ts: list[float] = []
    p = (lanzar or _lanzar_por_defecto)()
    try:
        navegador = abrir_navegador(p)
        try:
            pagina = navegador.new_context(viewport={"width": ancho, "height": alto},
                                           device_scale_factor=1).new_page()
            pagina.route("**/*", _bloquear_red)
            pagina.goto(html.resolve().as_uri(), wait_until="load")
            tiene = pagina.evaluate("() => typeof window.neutronSeek === 'function' && "
                                    "typeof window.neutronDuracion === 'number'")
            if tiene:
                duracion = float(pagina.evaluate("window.neutronDuracion"))
                ts = instantes(duracion, paso)
            else:
                ts = [0.0]
            for t in ts:
                if time.monotonic() - inicio > tiempo_max_s:
                    hallazgos.append({"tipo": "tiempo", "nivel": "aviso", "t": t, "texto": "",
                                      "detalle": f"se revisó hasta t={t} s: se acabó el tiempo"})
                    break
                if tiene:
                    pagina.evaluate("t => window.neutronSeek(t)", t)
                hallazgos += evaluar(pagina.evaluate(_MEDIR), ancho, alto, t)
        finally:
            navegador.close()
    finally:
        p.stop()

    grupos = agrupar(hallazgos)
    errores = errores_fuente + [g for g in grupos if g["nivel"] == "error"]
    avisos = avisos_codigo + [g for g in grupos if g["nivel"] != "error"]
    return {"ok": not errores, "errores": errores, "avisos": avisos, "instantes": len(ts),
            "duracion": duracion, "segundos": round(time.monotonic() - inicio, 2)}


def texto(r: dict) -> str:
    """El informe para una persona o para el ejecutor que tiene que corregir."""
    def linea(g):
        if isinstance(g, str):
            return f"- {g}"
        cuando = f"t={g['desde']}" + (f"–{g['hasta']} s" if g["hasta"] != g["desde"] else " s")
        quien = f"«{g['texto'][:50]}» " if g["texto"] else ""
        return f"- {quien}{g['detalle']} ({cuando})"

    cab = (f"{'BIEN' if r['ok'] else 'CORREGIR'}: {len(r['errores'])} errores y {len(r['avisos'])} avisos en "
           f"{r['instantes']} instantes de {r['duracion']} s ({r['segundos']} s).")
    partes = [cab]
    if r["errores"]:
        partes += ["Errores (corregir antes de renderizar):"] + [linea(g) for g in r["errores"][:25]]
    if r["avisos"]:
        partes += ["Avisos (revisar con criterio):"] + [linea(g) for g in r["avisos"][:25]]
    return "\n".join(partes)
