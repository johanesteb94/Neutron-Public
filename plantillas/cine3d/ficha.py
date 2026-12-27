"""Revisa la ficha de una película (solo datos) antes de gastar tarjeta de video. Sin dependencias: lo usan cine.py y
puente/cine3d.py. Una ficha no puede traer código, ni rutas fuera de su carpeta, ni escenas que tumben el equipo."""
import json
import re
from pathlib import Path

AQUI = Path(__file__).resolve().parent
DECORADOS = json.loads((AQUI / "decorados.json").read_text(encoding="utf-8"))
TERRENOS = ("suelo", "colinas", "monte", "oro_colinas", "oro_monte")
PIEZAS = tuple(re.findall(r'^    "(\w+)": \(\w+,', (AQUI / "tallar.py").read_text(encoding="utf-8"), re.M)) + TERRENOS
CIELOS, MATERIALES = ("noche", "atardecer", "gris", "alba"), ("madera", "tierra", "oro", "vidrio")
COLORES = ("vela", "luna", "blanco")
IMAGEN = re.compile(r"[A-Za-z0-9_-]{1,60}\.(png|jpg|jpeg)")
CAMPOS = {
    "escena": {"decorado", "quitar", "cielo", "intensidad_cielo", "piezas", "palos", "luces", "camara", "acabado", "para"},
    "pieza": {"pieza", "en", "giro", "escala", "material", "veces", "paso", "giro_paso", "camino", "z", "luz", "imagen", "brillo"},
    "luz": {"tipo", "en", "hacia", "tam", "radio", "fuerza", "color", "llama", "brillo", "nucleo", "halo", "fuga", "direccion", "detras_de", "angulo", "visible"},
    "camara": {"en", "mira", "fov", "foco", "apertura"}, "palo": {"pieza", "desde", "hasta", "grosor"},
    "acabado": {"neblina", "estrellas", "astro", "haz", "polvo", "luces"}}


def _num(v): return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e4


def _valor(v, n, donde, e, minimo=None, maximo=None):
    """un número (n=0) o una lista de n números; quieto o {"de", "a", "entre"}"""
    if isinstance(v, dict):
        if not {"de", "a"} <= set(v) <= {"de", "a", "entre", "curva"}: e.append(f"{donde}: un valor que cambia es {{\"de\": x, \"a\": y, \"entre\": [0, 1]}}"); return
        en = v.get("entre", [0, 1])
        if not (isinstance(en, list) and len(en) == 2 and all(_num(x) for x in en) and 0 <= en[0] < en[1] <= 1): e.append(f"{donde}: «entre» son dos fracciones del plano, como [0.2, 0.7]")
        _valor(v["de"], n, donde, e, minimo, maximo); _valor(v["a"], n, donde, e, minimo, maximo); return
    if n and not (isinstance(v, list) and len(v) == n and all(_num(x) for x in v)): e.append(f"{donde}: tienen que ser {n} números"); return
    if not n and not _num(v): e.append(f"{donde}: tiene que ser un número"); return
    if not n and ((minimo is not None and v < minimo) or (maximo is not None and v > maximo)): e.append(f"{donde}: tiene que estar entre {minimo} y {maximo}")


def _campos(d, clase, donde, e):
    if not isinstance(d, dict): e.append(f"{donde}: tiene que ser un objeto"); return False
    sobra = set(d) - CAMPOS[clase]
    if sobra: e.append(f"{donde}: no conozco {', '.join(sorted(map(str, sobra)))}; vale {', '.join(sorted(CAMPOS[clase]))}")
    return True


def _luz(l, donde, e, pegada=False):
    if not _campos(l, "luz", donde, e): return
    tipo = "punto" if pegada else l.get("tipo")
    if tipo not in ("punto", "ventana", "sol"): e.append(f"{donde}: tipo punto, ventana o sol"); return
    _valor(l.get("fuerza"), 0, f"{donde}.fuerza", e, 0, {"punto": 1200, "ventana": 60, "sol": 5}[tipo])
    if isinstance(l.get("color"), list): _valor(l["color"], 3, f"{donde}.color", e)
    elif l.get("color", "vela") not in COLORES: e.append(f"{donde}.color: {', '.join(COLORES)} o [r, g, b] de 0 a 1")
    for c, n in {"punto": (("en", 3),), "ventana": (("en", 3), ("hacia", 3)), "sol": ((("detras_de" if "detras_de" in l else "direccion"), 3),)}[tipo]:
        if c in l or not pegada: _valor(l.get(c), n, f"{donde}.{c}", e)
    for c in ("radio", "brillo", "nucleo", "halo", "fuga", "angulo", "visible"):
        if c in l: _valor(l[c], 0, f"{donde}.{c}", e, 0, 600)
    if "tam" in l: _valor(l["tam"], 2, f"{donde}.tam", e)


def revisar_escena(x, donde, carpeta=None) -> list[str]:
    e = []
    if not _campos(x, "escena", donde, e): return e
    if "decorado" in x and x["decorado"] not in DECORADOS: e.append(f"{donde}.decorado: vale {', '.join(DECORADOS)}")
    base = DECORADOS.get(x.get("decorado")) or {}
    if isinstance(x.get("cielo"), list): _valor(x["cielo"], 3, f"{donde}.cielo", e)
    elif x.get("cielo", "noche") not in CIELOS: e.append(f"{donde}.cielo: {', '.join(CIELOS)} o [r, g, b]")
    if "intensidad_cielo" in x: _valor(x["intensidad_cielo"], 0, f"{donde}.intensidad_cielo", e, 0, 5)
    for c in ("piezas", "luces", "palos", "quitar"):
        if not isinstance(x.get(c, []), list): e.append(f"{donde}.{c}: tiene que ser una lista"); return e
    total = 0
    for i, p in enumerate(x.get("piezas", [])):
        d = f"{donde}.piezas[{i}]"
        if not _campos(p, "pieza", d, e): continue
        if p.get("pieza") not in PIEZAS: e.append(f"{d}: no existe la pieza «{p.get('pieza')}»; hay {', '.join(PIEZAS)}")
        if p.get("material", "madera") not in MATERIALES: e.append(f"{d}.material: {', '.join(MATERIALES)}")
        for c in ("en", "giro", "paso", "giro_paso"):
            if c in p: _valor(p[c], 3, f"{d}.{c}", e)
        if "escala" in p: _valor(p["escala"], 3 if isinstance(p["escala"], list) else 0, f"{d}.escala", e, .02, 20)
        v = p.get("veces", 1); total += v if isinstance(v, int) and v > 0 else 1
        if not isinstance(v, int) or not 1 <= v <= 60: e.append(f"{d}.veces: de 1 a 60")
        if "camino" in p:
            if p["camino"] not in ("oro_colinas", "oro_monte"): e.append(f"{d}.camino: oro_colinas u oro_monte")
            _valor(p.get("z"), 0, f"{d}.z", e, -60, 9)
        if "luz" in p: _luz(p["luz"], f"{d}.luz", e, pegada=True)
        if "brillo" in p: _valor(p["brillo"], 0, f"{d}.brillo", e, 0, 4)
        if "imagen" in p:
            if p.get("pieza") != "celular": e.append(f"{d}.imagen: solo la pieza celular tiene pantalla")
            if not isinstance(p["imagen"], str) or not IMAGEN.fullmatch(p["imagen"]): e.append(f"{d}.imagen: un nombre sencillo .png o .jpg, sin carpetas")
            elif carpeta and not (Path(carpeta) / p["imagen"]).is_file(): e.append(f"{d}.imagen: falta el archivo {p['imagen']} en la carpeta de la película")
    if total > 150: e.append(f"{donde}: {total} piezas; el tope es 150")
    if not x.get("piezas") and not base.get("piezas"): e.append(f"{donde}: no hay ninguna pieza ni decorado")
    for i, p in enumerate(x.get("palos", [])):
        d = f"{donde}.palos[{i}]"
        if not _campos(p, "palo", d, e): continue
        if p.get("pieza") not in ("viga", "tabla"): e.append(f"{d}: pieza viga o tabla")
        _valor(p.get("desde"), 3, f"{d}.desde", e); _valor(p.get("hasta"), 3, f"{d}.hasta", e)
        if "grosor" in p: _valor(p["grosor"], 0, f"{d}.grosor", e, .1, 6)
    for i, l in enumerate(x.get("luces", [])): _luz(l, f"{donde}.luces[{i}]", e)
    if len(x.get("luces", [])) > 12: e.append(f"{donde}: más de 12 luces")
    if not any("luz" in p for p in x.get("piezas", []) if isinstance(p, dict)) and not x.get("luces") and not base: e.append(f"{donde}: no hay ninguna luz; se vería negro")
    c = {**base.get("camara", {}), **(x.get("camara") if isinstance(x.get("camara"), dict) else {})}
    if _campos(x.get("camara", {}), "camara", f"{donde}.camara", e):
        for k in ("en", "mira"): _valor(c.get(k), 3, f"{donde}.camara.{k}", e)
        if "foco" in c: _valor(c["foco"], 3, f"{donde}.camara.foco", e)
        _valor(c.get("fov", 38), 0, f"{donde}.camara.fov", e, 10, 80); _valor(c.get("apertura", .01), 0, f"{donde}.camara.apertura", e, 0, .1)
    a = x.get("acabado", {})
    if _campos(a, "acabado", f"{donde}.acabado", e):
        for k, t in (("neblina", list), ("astro", dict), ("haz", dict), ("polvo", dict), ("luces", list)):
            if k in a and not isinstance(a[k], t): e.append(f"{donde}.acabado.{k}: formato equivocado")
        if isinstance(a.get("neblina"), list): _valor(a["neblina"], 4, f"{donde}.acabado.neblina", e)
        if "estrellas" in a: _valor(a["estrellas"], 0, f"{donde}.acabado.estrellas", e, 0, 2)
        for k, pide in (("astro", {"p": 3}), ("haz", {"de": 3, "a": 3}), ("polvo", {"centro": 3, "tam": 3})):
            if isinstance(a.get(k), dict):
                for c2, n in pide.items(): _valor(a[k].get(c2), n, f"{donde}.acabado.{k}.{c2}", e)
    return e


def revisar(peli: dict, carpeta=None) -> list[str]:
    """Todos los planos por ficha. Cada plano necesita «escena»."""
    e = []
    for n, p in (peli.get("planos") or {}).items():
        if not isinstance(p, dict) or "escena" not in p: e.append(f"plano «{n}»: falta «escena»"); continue
        e += revisar_escena(p["escena"], n, carpeta)
    if peli.get("audio") and (not isinstance(peli["audio"], str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,60}\.(wav|mp3|m4a)", peli["audio"])): e.append("audio: un nombre sencillo .wav, .mp3 o .m4a, dentro de la carpeta de la película")
    return e


# ---------- puesta en escena: fichas bien escritas que se verían mal (medido el 2026-12-23 con un modelo pequeño) ----------
GENTE = ("maria", "jose", "portador", "hombre", "mujer", "nino")


def _extremos(v, u):
    """el valor al empezar (u=0) o al acabar (u=1) el plano"""
    return v["de" if u == 0 else "a"] if isinstance(v, dict) else v


def avisos(peli: dict) -> list[str]:
    """Lo que arruina un plano aunque la ficha valga. Llamar solo con una ficha sin errores."""
    a, planos = [], sorted(peli["planos"].items(), key=lambda x: x[1]["desde"])
    for (n1, p1), (n2, p2) in zip(planos, planos[1:]):
        if p1["hasta"] - p2["desde"] < .8: a.append(f"entre «{n1}» y «{n2}» quedaría un hueco negro: empieza «{n2}» en {max(0, p1['hasta'] - 1.3):.1f} s")
        if p1["escena"].get("decorado") == p2["escena"].get("decorado") and p1["escena"].get("camara") == p2["escena"].get("camara") and p1["escena"].get("decorado"): a.append(f"«{n1}» y «{n2}» se verían casi iguales: cambia el decorado de uno, o júntalos en un solo plano más largo")
    for n, p in planos:
        x = p["escena"]; base = DECORADOS.get(x.get("decorado")) or {}; quitar = x.get("quitar", [])
        traidas = {q["pieza"] for q in base.get("piezas", []) if q["pieza"] not in quitar}
        for q in x.get("piezas", []):
            if q["pieza"] in traidas & {"portador", "farol", "mesa", *TERRENOS}: a.append(f"{n}: el decorado «{x['decorado']}» ya trae «{q['pieza']}»; no la repitas (o ponla en «quitar»)")
        cam = {**base.get("camara", {}), **x.get("camara", {})}
        gente = [q for q in [*(b for b in base.get("piezas", []) if b["pieza"] not in quitar), *x.get("piezas", [])] if q["pieza"] in GENTE]
        for q in gente:
            if "camino" in q: continue
            d = min(sum((c - g) ** 2 for c, g in zip(_extremos(cam["en"], u)[::2], _extremos(q.get("en", [0, 0, 0]), u)[::2])) ** .5 for u in (0, 1))
            if d < 2.2: a.append(f"{n}: la cámara queda a {d:.1f} m de «{q['pieza']}» y no cabría en el cuadro; aléjala a 4 m o más, o quita «camara» para usar la del decorado"); break
        lugar = [tuple(_extremos(q.get("en", [0, 0, 0]), 1)) for q in gente if "camino" not in q]
        if any(sum((i - j) ** 2 for i, j in zip(g[::2], h[::2])) ** .5 < .55 for k, g in enumerate(lugar) for h in lugar[:k]): a.append(f"{n}: hay dos figuras en el mismo sitio; sepáralas al menos 0.7 m")
    ts = sorted(peli.get("textos", []), key=lambda q: q["desde"])
    for k, q in enumerate(ts):
        for r in ts[k + 1:]:
            if r["desde"] < q["hasta"] and abs(r["y"] - q["y"]) < .07: a.append(f"los textos «{' '.join(q['lineas'])}» y «{' '.join(r['lineas'])}» se encimarían")
        if q.get("tipo") == "nombre" and len(" ".join(q["lineas"]).split()) > 2: a.append(f"«{' '.join(q['lineas'])}» es largo para tipo nombre (1 o 2 palabras): usa titulo")
    return a


def arreglar(peli: dict) -> list[str]:
    """Corrige EN SU SITIO lo mecánico de una ficha que llenó un modelo (cuentas de segundos, piezas repetidas, cámara encima
    de la gente) y dice qué tocó. La historia no se toca. Aguanta cualquier basura: lo que no entienda lo dejará para revisar()."""
    hecho = []
    try:
        for k, v in (("fps", 24), ("ancho", 1080), ("alto", 1920)): peli.setdefault(k, v)
        planos = sorted(peli["planos"].items(), key=lambda x: x[1]["desde"]); antes = None
        for n, p in planos:
            if antes and antes["hasta"] - p["desde"] < .8: p["desde"] = round(max(antes["desde"] + 1, antes["hasta"] - 1.3), 2); hecho.append(f"«{n}» empieza antes para cruzarse con el anterior")
            dura = p["hasta"] - p["desde"]
            if p.get("entra", 1.2) + p.get("sale", 1.2) > dura * .8: p["entra"] = p["sale"] = round(min(1.2, dura * .35), 2); hecho.append(f"fundidos de «{n}» más cortos")
            x = p["escena"]; base = DECORADOS.get(x.get("decorado")) or {}; quitar = x.get("quitar", [])
            traidas = {q["pieza"] for q in base.get("piezas", []) if q["pieza"] not in quitar} & {"portador", "farol", "mesa", *TERRENOS}
            queda = [q for q in x.get("piezas", []) if q.get("pieza") not in traidas]
            if len(queda) < len(x.get("piezas", [])): x["piezas"] = queda; hecho.append(f"«{n}»: quité piezas que el decorado ya traía")
            if base and "camara" in x and x["decorado"] != "taller": del x["camara"]; hecho.append(f"«{n}»: usa la cámara del decorado")
            if base:
                for k in ("luces", "camara", "acabado"):
                    if k in x and revisar_escena({"decorado": x["decorado"], k: x[k]}, n): del x[k]; hecho.append(f"«{n}»: «{k}» venía mal; usa lo del decorado")
            antes = p
        fin = max(p["hasta"] for _, p in planos); ts = sorted(peli.get("textos", []), key=lambda q: q["desde"])
        for k, q in enumerate(ts):
            n = " ".join(q["lineas"]); pide = round(1.55 + .28 * len(n.split()), 2)
            if q.get("tipo") == "nombre" and len(n.split()) > 2: q["tipo"] = "titulo"; hecho.append(f"«{n}» pasa a título")
            if q["hasta"] > fin: q["hasta"] = fin; hecho.append(f"«{n}» acaba con la película")
            if q["hasta"] - q["desde"] < pide: q["hasta"] = round(min(fin, q["desde"] + pide), 2); q["desde"] = round(max(0, min(q["desde"], q["hasta"] - pide)), 2); hecho.append(f"«{n}» dura más, para que se alcance a leer")
            if not 0 <= q.get("y", -1) <= .88: q["y"] = .14; hecho.append(f"«{n}» arriba")
            for r in ts[:k]:
                if q["desde"] < r["hasta"] and abs(q["y"] - r["y"]) < .07: q["y"] = round(r["y"] + .11, 3); hecho.append(f"«{n}» baja para no encimarse")
    except (KeyError, TypeError, ValueError, AttributeError): pass
    return hecho
