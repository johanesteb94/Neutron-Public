"""Acabado de cada cuadro, en luz lineal: acumulación entre cuadros vecinos (quita el ruido sin emborronar), bruma,
estrellas, sol con rayos, resplandores, polvo, curva de película, grano y textos. Lo que lleva cada cuadro lo dice
`s.extra` de la escena; los textos y los cruces entre planos, pelicula.json."""
import json, math, os
os.environ.setdefault("NUMBA_NUM_THREADS", "2")
import numpy as np
from pathlib import Path
from numba import njit, prange
from scipy.ndimage import gaussian_filter, minimum_filter
from PIL import Image, ImageDraw, ImageFont
PELI = json.loads((Path(os.environ.get("CINE_CARPETA", ".")) / "pelicula.json").read_text(encoding="utf-8"))
FPS, W, H = PELI["fps"], PELI.get("ancho", 1080), PELI.get("alto", 1920)
FIN = max(p["hasta"] for p in PELI["planos"].values()); U = min(W, H) / 1080     # U: escala de lo pensado a 1080
lim = lambda x, a=0., b=1.: max(a, min(b, x)); prog = lambda t, a, b: lim((t - a) / (b - a)); suave = lambda x: x * x * x * (x * (x * 6 - 15) + 10)


def base(c):
    p, g = np.array(c["position"], float), np.array(c["target"], float)
    f = g - p; f /= np.linalg.norm(f); r = np.cross(f, [0, 1, 0]); r /= np.linalg.norm(r); u = np.cross(r, f)
    return p, np.stack([r, u, f]), math.tan(math.radians(c["fov"]) / 2)


def proy(c, X, w=W, h=H):
    p, R, k = base(c); q = (np.asarray(X, float) - p) @ R.T; z = np.maximum(q[..., 2], 1e-6)
    s = h / 2 / k
    return w / 2 + q[..., 0] / z * s, h / 2 - q[..., 1] / z * s, np.linalg.norm(q, axis=-1), q[..., 2] > .05


@njit(parallel=True, fastmath=True, cache=True)
def reproy(acc, wt, L, Z, pL, pZ, p0, R0, k0, p1, R1, k1, peso, lo, hi):
    h, w = L.shape[:2]; s0 = h / 2 / k0; s1 = h / 2 / k1
    for y in prange(h):
        for x in range(w):
            z = Z[y, x]; a = (x + .5 - w / 2) / s0; b = (h / 2 - y - .5) / s0; n = 1 / math.sqrt(a * a + b * b + 1)
            zz = min(z, 9e3) * n
            q0 = p0[0] + (R0[0, 0] * a + R0[1, 0] * b + R0[2, 0]) * zz - p1[0]
            q1 = p0[1] + (R0[0, 1] * a + R0[1, 1] * b + R0[2, 1]) * zz - p1[1]
            q2 = p0[2] + (R0[0, 2] * a + R0[1, 2] * b + R0[2, 2]) * zz - p1[2]
            u = R1[0, 0] * q0 + R1[0, 1] * q1 + R1[0, 2] * q2; v = R1[1, 0] * q0 + R1[1, 1] * q1 + R1[1, 2] * q2; d = R1[2, 0] * q0 + R1[2, 1] * q1 + R1[2, 2] * q2
            if d <= 0: continue
            fx = w / 2 + u / d * s1 - .5; fy = h / 2 - v / d * s1 - .5; ix = int(math.floor(fx)); iy = int(math.floor(fy))
            if ix < 0 or iy < 0 or ix >= w - 1 or iy >= h - 1: continue
            fx -= ix; fy -= iy; dist = math.sqrt(u * u + v * v + d * d)
            sw = 0.; c0 = 0.; c1 = 0.; c2 = 0.
            for j in range(2):
                for i in range(2):
                    g = (fx if i else 1 - fx) * (fy if j else 1 - fy); zp = pZ[iy + j, ix + i]
                    if abs(min(zp, 9e3) - dist) > .012 * dist + .01: continue
                    sw += g; c0 += g * pL[iy + j, ix + i, 0]; c1 += g * pL[iy + j, ix + i, 1]; c2 += g * pL[iy + j, ix + i, 2]
            if sw < .35: continue
            c0 /= sw; c1 /= sw; c2 /= sw
            c0 = min(max(c0, lo[y, x, 0]), hi[y, x, 0]); c1 = min(max(c1, lo[y, x, 1]), hi[y, x, 1]); c2 = min(max(c2, lo[y, x, 2]), hi[y, x, 2])
            acc[y, x, 0] += peso * c0; acc[y, x, 1] += peso * c1; acc[y, x, 2] += peso * c2; wt[y, x] += peso


@njit(parallel=True, fastmath=True, cache=True)
def rango(L, lo, hi, r):
    """media ± 1,6 desviaciones en ventana (2r+1)²: el margen que se le cree a los cuadros vecinos"""
    h, w = L.shape[:2]
    for y in prange(h):
        for x in range(w):
            for c in range(3):
                m = 0.; s = 0.; n = 0
                for j in range(max(0, y - r), min(h, y + r + 1), 1):
                    for i in range(max(0, x - r), min(w, x + r + 1), 1):
                        v = L[j, i, c]; m += v; s += v * v; n += 1
                m /= n; s = math.sqrt(max(s / n - m * m, 0)); e = 1.6 * s + .03 * m + 1e-4
                lo[y, x, c] = m - e; hi[y, x, c] = m + e


@njit(parallel=True, fastmath=True, cache=True)
def bordes(L, Z):
    """píxeles de borde: la profundidad media dice cuánto cubre el objeto de delante; se mezclan los colores limpios de cada lado"""
    h, w = Z.shape; o = L.copy(); zs = Z.max()
    for y in prange(2, h - 2):
        for x in range(2, w - 2):
            a = 1e9; b = 0.
            for j in range(-2, 3):
                for i in range(-2, 3):
                    v = Z[y + j, x + i]; a = min(a, v); b = max(b, v)
            if b < a * 1.016 or 90 < a or 90 < b < .9 * zs: continue
            z = Z[y, x]; k = (b - z) / (b - a)
            if k > .985 or k < .015: continue
            f0 = 0.; f1 = 0.; f2 = 0.; fw = 0.; g0 = 0.; g1 = 0.; g2 = 0.; gw = 0.
            for j in range(-2, 3):
                for i in range(-2, 3):
                    v = Z[y + j, x + i]; p = 1. / (i * i + j * j + .25)
                    if v < a + .3 * (b - a): f0 += p * L[y + j, x + i, 0]; f1 += p * L[y + j, x + i, 1]; f2 += p * L[y + j, x + i, 2]; fw += p
                    elif v > b - .3 * (b - a): g0 += p * L[y + j, x + i, 0]; g1 += p * L[y + j, x + i, 1]; g2 += p * L[y + j, x + i, 2]; gw += p
            if fw <= 0 or gw <= 0: continue
            o[y, x, 0] = k * f0 / fw + (1 - k) * g0 / gw; o[y, x, 1] = k * f1 / fw + (1 - k) * g1 / gw; o[y, x, 2] = k * f2 / fw + (1 - k) * g2 / gw
    return o


@njit(parallel=True, fastmath=True, cache=True)
def ampliar(a, w, h):
    ha, wa, ch = a.shape; o = np.empty((h, w, ch), np.float32)
    for y in prange(h):
        fy = min(max((y + .5) * ha / h - .5, 0), ha - 1.001); iy = int(fy); fy -= iy
        for x in range(w):
            fx = min(max((x + .5) * wa / w - .5, 0), wa - 1.001); ix = int(fx); gx = fx - ix
            for c in range(ch):
                o[y, x, c] = (a[iy, ix, c] * (1 - gx) + a[iy, ix + 1, c] * gx) * (1 - fy) + (a[iy + 1, ix, c] * (1 - gx) + a[iy + 1, ix + 1, c] * gx) * fy
    return o


@njit(parallel=True, fastmath=True, cache=True)
def rayos(m, cx, cy, n, largo):
    h, w = m.shape; o = np.zeros_like(m)
    for y in prange(h):
        for x in range(w):
            s = 0.; p = 1.; tot = 0.
            for i in range(n):
                k = largo * i / n; a = int(x + (cx - x) * k); b = int(y + (cy - y) * k)
                a = min(max(a, 0), w - 1); b = min(max(b, 0), h - 1)
                s += m[b, a] * p; tot += p; p *= .975
            o[y, x] = s / tot
    return o


def reducir(a, k): h, w = a.shape[0] // k, a.shape[1] // k; return a[:h * k, :w * k].reshape(h, k, w, k, -1).mean((1, 3)).astype(np.float32)


@njit(fastmath=True, cache=True)
def motas(L, Z, xs, ys, ds, rs, col):
    h, w = L.shape[:2]
    for n in range(len(xs)):
        r = rs[n]; R = int(r * 2.2 + 2); x0 = int(xs[n]); y0 = int(ys[n])
        for y in range(max(0, y0 - R), min(h, y0 + R + 1)):
            for x in range(max(0, x0 - R), min(w, x0 + R + 1)):
                if Z[y, x] < ds[n]: continue
                q = ((x - xs[n]) ** 2 + (y - ys[n]) ** 2) / (r * r); g = math.exp(-q * 1.6)
                for c in range(3): L[y, x, c] += col[n, c] * g


def halo(L, x, y, r, col, a):
    """resplandor redondo suave (caída tipo 1/d²)"""
    h, w = L.shape[:2]; yy, xx = np.ogrid[:h, :w]; d = ((xx - x) ** 2 + (yy - y) ** 2) / (r * r)
    L += ((1 / (1 + 6 * d) ** 1.6) * np.exp(-d * .35) * a).astype(np.float32)[..., None] * np.array(col, np.float32)


_r = np.random.default_rng(77)
ED = _r.normal(size=(5200, 3)); ED[:, 1] = np.abs(ED[:, 1]) * .9 + .01; ED[:, 2] = -np.abs(ED[:, 2]); ED /= np.linalg.norm(ED, axis=1)[:, None]
EM = (_r.pareto(1.55, 5200) + .25).clip(0, 16); EC = np.stack([1 - .25 * _r.random(5200), .9 + 0 * EM, 1 - .3 * _r.random(5200)], 1); EF = _r.random(5200) * 6.28
PP = _r.random((420, 3)); PF = _r.random((420, 4))
GRANO = [gaussian_filter(np.random.default_rng(i).normal(size=(H + 64, W + 64)), .55).astype(np.float32) * 1.9 for i in range(3)]


def leer(d, p, i):
    o = Path(d) / p / f"{i:04d}"; j = json.loads(o.with_suffix(".json").read_text())
    a = np.fromfile(f"{o}.hf", np.float16).reshape(-1, j["ancho"], 4).astype(np.float32)
    return a[..., :3].copy(), a[..., 3].copy(), j


def acumular(d, p, i, radio=5):
    L, Z, j = leer(d, p, i); b0 = base(j["cam"])
    lo = np.empty_like(L); hi = np.empty_like(L); rango(L, lo, hi, 3)
    acc = L.copy(); wt = np.ones(Z.shape, np.float32)
    for k in list(range(-radio, 0)) + list(range(1, radio + 1)):
        if not (Path(d) / p / f"{i + k:04d}.json").exists(): continue
        try: l2, z2, j2 = leer(d, p, i + k)
        except (ValueError, OSError): continue
        b1 = base(j2["cam"]); reproy(acc, wt, L, Z, l2, z2, b0[0], b0[1], b0[2], b1[0], b1[1], b1[2], 1 - abs(k) / (radio + 2), lo, hi)
    return bordes(acc / wt[..., None], Z), Z, j


def tono(x):   # curva de película: negros con cuerpo, altas luces que se rinden suave hacia el blanco cálido
    M = np.array([[.90, .075, .025], [.05, .90, .05], [.025, .095, .88]], np.float32); x = np.maximum(x @ M.T, 0)
    y = (x * (2.51 * x + .03)) / (x * (2.43 * x + .59) + .14)
    return np.clip(y, 0, 1) ** (1 / 2.2)


EXPO = {"nacimiento": 1.35, "mision": 1.05, "rechazo": 1.55, "cruz": 1.15}


def plano(d, p, i, acum=True, w0=1.):
    t = i / FPS; L, Z, j = acumular(d, p, i) if acum else leer(d, p, i); e = j["extra"]; c = j["cam"]
    h, w = Z.shape; s = min(w, h) / 1080; L = np.maximum(L, 0)
    ZS = max(float(Z.max()), 1e3); cielo = np.where(Z > 90, np.clip(Z / ZS, 0, 1), 0).astype(np.float32); Zo = minimum_filter(Z, 13)   # cielo = cuánto cielo hay en el píxel; Zo = distancia del objeto aunque su borde esté desenfocado
    if e.get("neblina"):                                        # [r, g, b, distancia]
        n = e["neblina"]; k = (1 - np.exp(-np.maximum(np.minimum(np.where(Z > 90, Zo, Z), 90) - 4, 0) / n[3]))[..., None] * (1 - cielo[..., None]); L = L * (1 - k) + k * np.array(n[:3], np.float32)
    if e.get("estrellas"):                                      # 0..1
        x, y, _, ok = proy(c, base(c)[0] + ED * 1e3, w, h); ok &= (x > 2) & (x < w - 2) & (y > 2) & (y < h - 2)
        tw = .75 + .25 * np.sin(t * (1.2 + EF * .5) + EF * 9)
        neb = np.clip(1.25 - L[np.clip(y, 0, h - 1).astype(int), np.clip(x, 0, w - 1).astype(int)].sum(1) * 9, .08, 1)
        motas(L, Z, x[ok], y[ok], np.full(ok.sum(), 5e3), (.75 + .22 * np.sqrt(EM[ok])) * s, (EC * (EM * tw * neb * .10 * e["estrellas"])[:, None])[ok])
    if e.get("astro"):                                          # {p, brillo, cruz}: una estrella grande con destello
        a = e["astro"]; x, y, _, _ = proy(c, a["p"], w, h); br = a.get("brillo", 1); cr = a.get("cruz", 1); pul = 1 + .05 * math.sin(t * 2.1) + .03 * math.sin(t * 5.3)
        if y > -900 * s:
            halo(L, x, y, 26 * s, (1, .93, .80), 5.0 * br * pul); halo(L, x, y, 190 * s, (.80, .78, .85), .16 * br * pul)
            yy, xx = np.ogrid[:h, :w]; dx, dy = np.abs(xx - x) / s, np.abs(yy - y) / s; ab = np.where(yy > y, 1.9, 1.); la = 85 * br + 1
            L += ((np.exp(-dx / 1.7) * np.exp(-dy / (la * ab)) + np.exp(-dy / 1.7) * np.exp(-dx / (la * .8)) + .35 * np.exp(-np.abs(dx - dy) / 2.2) * np.exp(-(dx + dy) / (la * .5))) * 1.1 * br * cr * pul).astype(np.float32)[..., None] * np.array([1, .92, .78], np.float32)
    if e.get("haz"):                                            # {de, a, fuerza}: haz de luz que baja y se abre
        a = e["haz"]; x, y, _, _ = proy(c, a["de"], w, h); nx, ny, nd, _ = proy(c, a["a"], w, h)
        yy, xx = np.mgrid[:h, :w].astype(np.float32); k = np.clip((yy - y) / max(ny - y, 1), 0, 1.0); cx = x + (nx - x) * k
        an = (16 + 150 * k) * s; hz = np.exp(-((xx - cx) / an) ** 2) * (yy > y) * (1 - .55 * k) * np.clip((Z - nd * .82) / (nd * .3), 0, 1) * (.8 + .2 * np.sin(xx / 37 / s + t * .3) * np.sin(xx / 13 / s - t * .2))
        L += (hz * .050 * a.get("fuerza", 1))[..., None] * np.array(a.get("color", [.85, .88, 1.0]), np.float32)
    if e.get("sol"):                                            # {p, fuerza}: disco, resplandor y rayos que tapan los objetos
        a = e["sol"]; x, y, _, _ = proy(c, a["p"], w, h); f = a.get("fuerza", 1); q = reducir(L, 4); zq = reducir(cielo[..., None], 4)[..., 0]; lum = q.mean(-1) * zq
        hh, ww = lum.shape; yy, xx = np.ogrid[:hh, :ww]; dd = np.hypot(xx - x / 4, yy - y / 4) / min(hh, ww)
        fue = np.minimum(lum * 1.2, 1.4) + zq * 5.0 * np.exp(-(dd / .07) ** 2)
        ra = gaussian_filter(rayos(fue.astype(np.float32), x / 4, y / 4, 90, .93), 2.0)
        L += (.45 + .55 * cielo[..., None]) * ampliar((ra * f * .22 * a.get("rayos", 1))[..., None].astype(np.float32), w, h) * np.array([1, .47, .165], np.float32)
        cop = L.copy(); halo(cop, x, y, 15 * s, (1, .80, .50), 4 * f); halo(cop, x, y, 60 * s, (1, .62, .27), .8 * f); halo(cop, x, y, 260 * s, (1, .42, .12), .22 * f)
        m = np.clip(cielo + .05, 0, 1)[..., None]; L = L * (1 - m) + cop * m
    for u in e.get("luces", []):                                # {p, a, nucleo, halo, fuga}: una luz pequeña que se ve; fuga = cuánto asoma detrás de un objeto
        x, y, dist, _ = proy(c, u["p"], w, h); a = u.get("a", 1); z = 6.5 / dist; m = np.clip((Z - dist) / .15 + 1, 0, 1)[..., None]
        if u.get("nucleo", 20): cop = L.copy(); halo(cop, x, y, u.get("nucleo", 20) * s * z, (1, .84, .56), 5.0 * a); L = L * (1 - m) + cop * m
        m = np.maximum(m, u.get("fuga", .10)); cop = L.copy(); halo(cop, x, y, u.get("halo", 210) * s * z, (1, .55, .20), .28 * a); L = L * (1 - m) + cop * m
    if e.get("polvo"):                                          # {centro, tam, base, color, sube}: polvo que solo se ve donde hay luz
        a = e["polvo"]; X = np.array(a["centro"]) + ((PP + np.stack([.006 * np.sin(t * .5 + PF[:, 0] * 6) + t * .002, t * (.004 + .009 * PF[:, 1]) * (1 if a.get("sube", True) else -1), .005 * np.cos(t * .4 + PF[:, 2] * 6)], 1)) % 1 - .5) * np.array(a["tam"])
        x, y, dist, ok = proy(c, X, w, h); br = np.full(len(X), a.get("base", .035)); esc = a.get("escala", 1)      # escala: 1 para figuras, ~.15 para objetos de mesa
        for u in e.get("luces", []): br = br + u.get("a", 1) / (.12 + 1.5 * ((X - np.array(u["p"])) ** 2).sum(1) / esc ** 2)
        foc = np.linalg.norm(np.array(c["position"]) - np.array(c["foco"]))
        rr = (1.0 + 1.2 * PF[:, 3] + 17 * esc * np.abs(1 / np.maximum(dist, .4 * esc) - 1 / foc)) * s; ok &= dist > .5 * esc
        motas(L, Z, x[ok], y[ok], dist[ok], rr[ok], (np.array(a.get("color", (1, .68, .36))) * (np.minimum(br, 3.2) * .55 / (rr / s) ** 1.45 * (.7 + .3 * np.sin(t * 1.4 + PF[:, 0] * 20)))[:, None])[ok])
    q = reducir(np.minimum(L, 12), 4); g = 0                     # resplandor de lente
    for sg, a in ((2, .10), (7, .07), (24, .055), (60, .035)):
        g = g + a * np.stack([gaussian_filter(q[..., k], sg * s) for k in range(3)], -1)
    L = L * .86 + ampliar(g.astype(np.float32), w, h)
    return tono(L * (PELI["planos"][p].get("exposicion", 1.3) * w0 ** 2.4))   # el fundido baja la luz, no la imagen: el sol se apaga en naranja y no en gris


# ── textos ──
FUENTES = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
# tipo: (fuentes en orden de preferencia, tamaño, separación entre letras); Perpetua y Garamond vienen con Office
TIPOS = {"titulo": (("PERTILI.TTF", "sitkaVF.ttf", "georgia.ttf"), 88, .115), "nombre": (("PERTIBD.TTF", "georgiab.ttf"), 204, .06), "frase": (("GARAIT.TTF", "georgiai.ttf"), 76, .012)}
TONOS = {"claro": ((.93, .90, .84), (.35, .42, .6)), "oro": ((1., .84, .55), (1., .58, .20)), "frio": ((.80, .84, .90), (.35, .42, .55))}
TX = PELI.get("textos", []); ALTO = int(600 * U)
_c = {}


def fuente(tipo, px):
    for f in TIPOS[tipo][0]:
        if (FUENTES / f).is_file(): return ImageFont.truetype(str(FUENTES / f), px)
    return ImageFont.load_default(px)


def letra(n):
    """la máscara del texto n, dibujada al doble y reducida; si una línea no cabe en el 84 % del ancho, baja de tamaño"""
    if n in _c: return _c[n]
    lin, tipo = TX[n]["lineas"], TX[n].get("tipo", "titulo"); _, tam, sep = TIPOS[tipo]; K = 2; tam *= U * TX[n].get("escala", 1)
    ancho = lambda f, q: max(sum(f.getlength(ch) for ch in s) + sep * q * K * (len(s) - 1) for s in lin)
    a = ancho(fuente(tipo, int(tam * K)), tam); tam = min(tam, tam * .84 * W * K / a); f = fuente(tipo, int(tam * K)); m = Image.new("L", (W * K, ALTO * K)); dr = ImageDraw.Draw(m); y = int(95 * U) * K
    for s in lin:
        an = [f.getlength(ch) for ch in s]; esp = sep * tam * K; x = W * K / 2 - (sum(an) + esp * (len(s) - 1)) / 2
        if tipo == "frase": dr.text((W * K / 2 - f.getlength(s) / 2, y), s, font=f, fill=255)
        else:
            for ch, w in zip(s, an): dr.text((x, y), ch, font=f, fill=255); x += w + esp
        y += int(tam * 1.22 * K)
    _c[n] = reducir(np.asarray(m, np.float32)[..., None] / 255, K)[..., 0]; return _c[n]


def textos(I, t):
    for n, q in enumerate(TX):
        a, b = q["desde"], q["hasta"]; kin = suave(prog(t, a, a + (1.9 if q.get("tipo") == "nombre" else 1.5))); k = kin * (1 - suave(prog(t, b - .9, b)) if b < FIN else 1)
        if k <= .001: continue
        m = letra(n); z = 1 + .022 * prog(t, a, min(b, FIN))     # crece apenas: respira
        hh = m.shape[0]; ys, xs = np.mgrid[:hh, :W].astype(np.float32); m = np.asarray(Image.fromarray(m).transform((W, hh), Image.Transform.AFFINE, (1 / z, 0, W / 2 * (1 - 1 / z), 0, 1 / z, hh / 2 * (1 - 1 / z)), Image.Resampling.BICUBIC))
        if kin < 1: m = gaussian_filter(m, (1 - kin) * 7 * U)
        ven = np.clip(np.minimum(np.arange(hh), hh - 1 - np.arange(hh)) / (40 * U), 0, 1)[:, None]; g1, g2 = gaussian_filter(m, 9 * U) * ven, gaussian_filter(m, 26 * U, mode="constant") * ven * ven * (3 - 2 * ven)
        gy = np.linspace(0, 1, hh)[:, None]; x0 = W * (-.3 + 1.6 * prog(t, a + .6, a + 3.6)); bri = np.exp(-((xs - x0 + (ys - hh / 2) * .35) / (90 * U)) ** 2)
        cl, som = (np.array(v, np.float32) for v in TONOS[q.get("tono", "claro")])
        y = max(0, int(q["y"] * H) - int(95 * U)); R = I[y:y + hh]; m, g1, g2, bri, gy = (v[:len(R)] for v in (m, g1, g2, bri, gy))      # y: 0..1 de la altura
        R *= (1 - .58 * k * np.clip(g2 * 2.6, 0, 1))[..., None]                               # sombra suave para leer
        R += (k * (.16 * g1 + .20 * g2))[..., None] * som
        c = cl * (1.0 + .06 * (.5 - gy))[..., None]; c = np.clip(c + (np.array([1, .965, .87], np.float32) - c) * (.75 * bri)[..., None], 0, 1); al = (k * np.clip(m, 0, 1))[..., None]; R[:] = R * (1 - al) + c * al
    return I


def pesos(t):
    """cuánto se ve cada plano en t: entra y sale con sus segundos de fundido (entra/sale; por omisión 1,2)"""
    o = {}
    for p, d in PELI["planos"].items():
        a, b = d["desde"], d["hasta"]
        if a <= t < b: o[p] = suave(prog(t, a, a + max(d.get("entra", 1.2), 1e-3))) * (1 - suave(prog(t, b - d.get("sale", 1.2), b)) if d.get("sale", 1.2) else 1)
    return o


_y, _x = np.mgrid[:H, :W].astype(np.float32); VIN = 1 - .50 * np.clip(np.hypot((_x / W - .5) * 1.25, (_y / H - .5) * 1.12) - .30, 0, 1) ** 1.5 * 2.1


def cuadro(d, i, acum=True, texto=True):
    t = i / FPS; I = np.zeros((H, W, 3), np.float32)
    for p, w in pesos(t).items():
        if w > .002: q = plano(d, p, i, acum, w); I += q if q.shape[:2] == (H, W) else ampliar(q, W, H)
    I *= VIN[..., None]
    lu = I.mean(-1); r = np.random.default_rng(i); a, b = r.integers(0, 64, 2)
    I += (GRANO[i % 3][a:a + H, b:b + W] * (.0075 + .011 * np.sqrt(np.clip(lu, 0, 1)) * (1 - lu)))[..., None]   # grano fino: también evita bandas
    if texto: textos(I, t)
    return Image.fromarray((np.clip(I, 0, 1) * 255 + r.random((H, W, 1)) - .0).clip(0, 255).astype(np.uint8))


