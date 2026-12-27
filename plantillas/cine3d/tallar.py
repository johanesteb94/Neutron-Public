"""Talla figuras y terrenos como mallas (SDF -> marching cubes): marcas de gubia, veta de madera y pintura gastada en
los filos, o superficie lisa (LISAS). Código propio y determinista. Las piezas de un video van en su `piezas.py`:

    from tallar import *
    def farol(P): return [(cono(P, (0, 0, 0), (0, .3, 0), .1, .08), OCRE)]      # [(distancia, color), ...]
    PIEZAS["farol"] = (farol, (-.2, 0, -.2), (.2, .4, .2), .003, .03)           # función, mín, máx, gubia, separación

Medidas en metros, Y hacia arriba, las figuras miran a +Z."""
import os, struct
import numpy as np
from pathlib import Path
from scipy.spatial import cKDTree
from scipy.ndimage import gaussian_filter, map_coordinates
from skimage.measure import marching_cubes

AQUI = Path(os.environ.get("CINE_CARPETA", ".")) / "mallas"
rng = np.random.default_rng(2024)
LAT = rng.random((64, 64, 64)).astype(np.float32)


def ruido(p, esc):
    """ruido de valor 3D, suave, 0..1"""
    q = (p * esc).reshape(-1, 3).T % 63
    return map_coordinates(LAT, q, order=1, mode="wrap").reshape(p.shape[:-1])


def fbm(p, esc, oct=4):
    s, a, t = 0, 1.0, 0
    for i in range(oct):
        s = s + a * ruido(p + 7.3 * i, esc * 2 ** i); t += a; a *= .5
    return s / t


V = lambda *a: np.array(a, np.float32)


def elip(P, c, r):
    q = (P - V(*c)) / V(*r)
    k = np.sqrt((q ** 2).sum(-1)); q2 = q / V(*r)
    return k * (k - 1) / np.maximum(np.sqrt((q2 ** 2).sum(-1)), 1e-6)


def cono(P, a, b, ra, rb, pl=0, n=0, fase=0, sx=1, sz=1):
    """cápsula de radio variable; pl/n: pliegues de tela que crecen hacia el extremo a; sx,sz: aplasta"""
    a, b = V(*a), V(*b); ab = b - a
    h = np.clip(((P - a) @ ab) / (ab @ ab), 0, 1)
    q = P - a - h[..., None] * ab
    r = ra + (rb - ra) * h
    if n:
        th = np.arctan2(q[..., 0], q[..., 2])
        onda = np.sin(th * n + fase + 1.7 * np.sin(th * 2 + fase)) * .65 + .35 * np.sin(th * (n * 2 - 1) + 3 * fase + 4 * h)
        r = r + pl * onda * (1 - h) ** .8
    return np.sqrt((q[..., 0] / sx) ** 2 + q[..., 1] ** 2 + (q[..., 2] / sz) ** 2) - r


def caja(P, c, h, r=.01):
    q = np.abs(P - V(*c)) - (V(*h) - r)
    return np.sqrt((np.maximum(q, 0) ** 2).sum(-1)) + np.minimum(q.max(-1), 0) - r


def su(a, b, k):
    h = np.clip(.5 + .5 * (b - a) / k, 0, 1)
    return b + (a - b) * h - k * h * (1 - h)


def resta(a, b, k=.02):
    return -su(-a, b, k)


# cada pieza devuelve lista de (sdf, tinte) y se unen suave; el tinte sale de la parte más cercana
MAD = (.40, .215, .095)        # olivo natural
AZUL = (.035, .10, .23); OCRE = (.30, .13, .035); CREMA = (.62, .50, .33); VINO = (.20, .035, .028)
PARDO = (.13, .065, .032); VERDE = (.055, .085, .05); GRIS = (.17, .15, .13)


def maria(P):
    falda = cono(P, (0, .10, -.10), (0, .72, .0), .36, .17, .030, 9, .4, sz=1.12)
    pies = elip(P, (0, .09, -.42), (.27, .13, .30))
    torso = cono(P, (0, .62, 0), (0, .95, .05), .175, .15)
    homb = elip(P, (0, .97, .05), (.215, .10, .13))
    tun = su(su(falda, pies, .10), su(torso, homb, .06), .07)
    for s in (-1, 1):
        tun = su(tun, cono(P, (s * .20, .95, .05), (s * .215, .72, .20), .068, .075), .035)
        tun = su(tun, cono(P, (s * .215, .72, .20), (s * .05, .86, .36), .072, .046, 0), .02)
    cab = elip(P, (0, 1.20, .135), (.086, .112, .098))
    cuello = cono(P, (0, 1.0, .06), (0, 1.15, .11), .05, .045)
    piel = su(cab, cuello, .03)
    manos = elip((P - V(0, .93, .385)), (0, 0, 0), (.032, .092, .046))
    manto = su(elip(P, (0, 1.215, .085), (.135, .145, .145)), cono(P, (0, .50, -.22), (0, 1.16, .02), .30, .14, .028, 8, 1.1, sz=.75), .06)
    manto = su(manto, elip(P, (0, 1.0, .02), (.25, .12, .15)), .06)
    hueco = elip(P, (0, 1.185, .24), (.094, .125, .14))
    hueco = np.minimum(hueco, elip(P, (0, .82, .30), (.17, .34, .22)))
    manto = resta(manto, hueco, .03)
    return [(tun, VINO), (piel, MAD), (manos, MAD), (manto, AZUL)]


def adulto(P, brazos, baston=None, barba=True, tun_c=OCRE, manto_c=PARDO, capucha=False, paso=0., semilla=.3, ancho=1.):
    falda = cono(P, (0, .10, 0), (0, 1.10, 0), .27 * ancho, .155, .030, 9, semilla, sz=.85)
    if paso:
        falda = su(falda, cono(P, (.08, .07, paso), (.05, .7, .02), .13, .13, .012, 6, semilla), .08)
        falda = su(falda, cono(P, (-.09, .07, -paso), (-.05, .7, 0), .13, .13, .012, 6, 2), .08)
    torso = cono(P, (0, 1.0, 0), (0, 1.36, .01), .165, .16, sz=.8)
    homb = elip(P, (0, 1.41, .0), (.245 * ancho, .095, .135))
    tun = su(su(falda, torso, .07), homb, .07)
    manos = None
    for s, (codo, mano) in zip((-1, 1), brazos):
        tun = su(tun, cono(P, (s * .215 * ancho, 1.38, 0), codo, .075, .078), .04)
        tun = su(tun, cono(P, codo, tuple(np.array(codo) + .82 * (np.array(mano) - np.array(codo))), .074, .066, 0), .025)
        c, q = np.array(codo), np.array(mano); w = c + .74 * (q - c)
        tun = su(tun, cono(P, tuple(c + [0, -.03, 0]), tuple(w + [0, -.085, -.01]), .070, .034), .05)
        m = elip(P, mano, (.034, .038, .050)); manos = m if manos is None else np.minimum(manos, m)
    cab = elip(P, (0, 1.655, .045), (.088, .118, .102))
    cuello = cono(P, (0, 1.42, .01), (0, 1.58, .03), .058, .052)
    piel = su(cab, cuello, .03)
    out = [(tun, tun_c), (manos, MAD), (piel, MAD)]
    if barba:
        out.append((cono(P, (0, 1.505, .105), (0, 1.60, .088), .030, .066, .006, 11), (.17, .085, .04)))
    # manto: cae de los hombros por la espalda
    cap = cono(P, (0, .34, -.07), (0, 1.38, -.02), .285 * ancho, .20, .034, 8, semilla + 1.2, sz=.80)
    cap = su(cap, elip(P, (0, 1.42, -.01), (.268 * ancho, .11, .155)), .06)
    frente = elip(P, (0, .74, .37), (.165 * ancho, .80, .32))
    cap = resta(cap, frente, .04)
    velo = elip(P, (0, 1.675, .01), (.124, .142, .135))
    velo = su(velo, cono(P, (0, 1.36, -.06), (0, 1.62, -.03), .19, .115, .012, 7, semilla), .05)
    velo = resta(velo, elip(P, (0, 1.63, .175), (.086 if not capucha else .080, .150, .145)), .025)
    out += [(cap, manto_c), (velo, manto_c if capucha else manto_c)]
    if baston:
        a, b = baston
        pal = cono(P, a, b, .019, .017) + .004 * np.sin(P[..., 1] * 23)
        out.append((pal, (.12, .06, .025)))
    return out


def jose(P):
    return adulto(P, [((-.25, 1.10, .10), (-.03, 1.20, .235)), ((.29, 1.12, .12), (.33, 1.24, .29))],
                  baston=((.345, 0, .33), (.325, 1.93, .27)), semilla=.3)


def portador(P):   # túnica clara y capucha, manos juntas que pueden sostener una luz (en [0, 1.20, .50])
    return adulto(P, [((-.27, 1.07, .10), (-.055, 1.12, .33)), ((.27, 1.07, .10), (.055, 1.12, .33))],
                  tun_c=(.50, .40, .27), manto_c=CREMA, capucha=True, paso=.07, semilla=1.9)


def hombre(P):
    return adulto(P, [((-.27, 1.08, .04), (-.08, 1.10, .22)), ((.27, 1.08, .04), (.08, 1.07, .22))], tun_c=GRIS, manto_c=PARDO, semilla=2.7, ancho=1.08)


def mujer(P):
    return adulto(P, [((-.24, 1.08, .06), (-.03, 1.18, .22)), ((.24, 1.08, .06), (.03, 1.14, .22))], barba=False, capucha=True,
                  tun_c=(.12, .06, .05), manto_c=VERDE, semilla=4.4, ancho=.95)


def nino(P):  # envuelto en pañales, acostado sobre X
    c = elip(P, (.03, .0, 0), (.21, .085, .10))
    t = P[..., 0] * 34 + P[..., 2] * 13 * np.sign(P[..., 1] + .02)
    c = c - .006 * np.abs(np.sin(t))
    cab = elip(P, (-.215, .035, 0), (.072, .070, .066))
    man = resta(elip(P, (-.20, .02, 0), (.10, .088, .088)), elip(P, (-.232, .085, 0), (.066, .075, .062)), .012)
    return [(su(c, man, .03), (.78, .68, .50)), (cab, (.55, .33, .18))]


def viga(P): return [(caja(P, (0, 0, 0), (.055, 1.25, .055), .02), (.15, .08, .04))]
def tabla(P): return [(caja(P, (0, 0, 0), (.075, .75, .013), .008), (.17, .095, .05))]
def mesa(P):
    d = caja(P, (0, .72, 0), (.80, .035, .42), .015)
    for x in (-.70, .70):
        for z in (-.33, .33): d = np.minimum(d, caja(P, (x, .35, z), (.045, .36, .045), .015))
    return [(d, (.17, .095, .05))]
def farol(P):   # la luz va adentro, en [0, .13, 0]
    d = np.minimum(caja(P, (0, .015, 0), (.085, .015, .085), .006), caja(P, (0, .265, 0), (.080, .012, .080), .006))
    d = np.minimum(d, np.maximum(cono(P, (0, .275, 0), (0, .335, 0), .070, .020), .262 - P[..., 1]))
    for x in (-.068, .068):
        for z in (-.068, .068): d = np.minimum(d, caja(P, (x, .14, z), (.008, .125, .008), .003))
    aro = np.sqrt((np.hypot(P[..., 0], P[..., 1] - .375) - .040) ** 2 + P[..., 2] ** 2) - .006
    return [(np.minimum(d, aro), (.10, .055, .03))]
def libro(P):
    tapa = resta(caja(P, (0, .035, 0), (.13, .035, .18), .008), caja(P, (.02, .035, 0), (.13, .026, .19), .004), .003)
    return [(tapa, VINO), (caja(P, (0, .035, 0), (.122, .026, .172), .004), CREMA)]
def celular(P):   # parado, pantalla hacia +Z; la imagen la pone pantalla() de lib.mjs
    q = np.abs(P[..., :2] - V(0, .16)) - V(.0775 - .020, .16 - .020)
    plano = np.sqrt((np.maximum(q, 0) ** 2).sum(-1)) + np.minimum(q.max(-1), 0) - .020
    w = np.stack([plano + .003, np.abs(P[..., 2]) - .0045 + .003], -1)
    return [(np.minimum(w.max(-1), 0) + np.sqrt((np.maximum(w, 0) ** 2).sum(-1)) - .003, (.018, .019, .022))]
def cruzv(P): return [(caja(P, (0, 1.75, 0), (.085, 1.85, .075), .02), (.16, .085, .042))]
def cruzh(P): return [(caja(P, (0, 0, 0), (.075, .98, .07), .02), (.16, .085, .042))]
def roca(P): return [(su(elip(P, (0, .02, 0), (.30, .17, .22)), elip(P, (.12, .05, .06), (.18, .17, .16)), .05), (.12, .095, .075))]


def casa(P):
    d = np.minimum(caja(P, (0, .8, 0), (.95, .82, .8), .05), caja(P, (.35, 1.95, -.1), (.52, .5, .5), .05))
    d = np.minimum(d, caja(P, (0, 1.64, 0), (1.0, .07, .85), .03))
    for c, h in (((-.45, .55, .8), (.21, .56, .10)), ((.45, .95, .8), (.15, .18, .10)), ((.35, 2.0, .4), (.12, .16, .10))):
        d = resta(d, caja(P, c, h, .02), .01)
    return [(d, (.20, .125, .075))]


def arbol(P):
    d = su(cono(P, (0, 0, 0), (.10, .7, .03), .17, .09, .04, 5), cono(P, (.10, .7, .03), (-.22, 1.35, .0), .085, .04), .05)
    d = su(d, cono(P, (.10, .65, .03), (.45, 1.3, .1), .075, .035), .05)
    r = np.random.default_rng(3); h = None
    for i in range(26):
        a = r.random() * 6.28; q = r.random() ** .5
        e = elip(P, (.08 + .72 * q * np.cos(a), 1.62 + .42 * (r.random() - .5) * (1.3 - q) + .1 * np.sin(a * 2), .55 * q * np.sin(a)), tuple(.16 + .12 * r.random(3) * [1, .7, 1]))
        h = e if h is None else np.minimum(h, e)
    return [(d, (.15, .085, .045)), (h, (.075, .095, .05))]


def oveja(P):  # echada, mira a +X
    cu = elip(P, (0, .20, 0), (.34, .19, .20))
    r = np.random.default_rng(5); n = 190
    d = r.normal(size=(n, 3)); d /= np.linalg.norm(d, axis=1)[:, None]
    c = d * np.array([.34, .19, .20]) + np.array([0, .20, 0])
    k = cKDTree(c).query(P.reshape(-1, 3), workers=2)[0].reshape(P.shape[:-1]).astype(np.float32) - .046
    lana = su(cu, k, .02)
    cab = su(elip(P, (.42, .36, .03), (.115, .075, .068)), elip(P, (.35, .35, .02), (.085, .10, .085)), .04)
    for s in (-1, 1):
        cab = su(cab, elip(P, (.34, .385, .02 + s * .115), (.03, .022, .062)), .02)
    pat = np.minimum(cono(P, (.18, .045, .17), (.36, .035, .19), .035, .028), cono(P, (.15, .045, -.17), (.34, .035, -.19), .035, .028))
    return [(lana, (.60, .50, .36)), (np.minimum(cab, pat), (.20, .105, .05))]


PIEZAS = {  # función, min, max, amplitud de gubia, separación
    "maria": (maria, (-.50, 0, -.80), (.50, 1.42, .52), .0050, .045),
    "jose": (jose, (-.45, 0, -.42), (.48, 1.98, .46), .0055, .048),
    "portador": (portador, (-.46, 0, -.46), (.46, 1.88, .48), .0050, .046),
    "hombre": (hombre, (-.48, 0, -.44), (.48, 1.88, .44), .0060, .052),
    "mujer": (mujer, (-.44, 0, -.42), (.44, 1.88, .42), .0055, .048),
    "nino": (nino, (-.32, -.12, -.13), (.27, .13, .13), .0015, .020),
    "viga": (viga, (-.08, -1.3, -.08), (.08, 1.3, .08), .006, .05),
    "tabla": (tabla, (-.1, -.8, -.03), (.1, .8, .03), .003, .045),
    "cruzv": (cruzv, (-.12, -.15, -.12), (.12, 3.65, .12), .010, .062),
    "cruzh": (cruzh, (-.12, -1.02, -.12), (.12, 1.02, .12), .010, .062),
    "mesa": (mesa, (-.85, 0, -.47), (.85, .80, .47), .004, .06),
    "farol": (farol, (-.10, 0, -.10), (.10, .43, .10), .0015, .02),
    "libro": (libro, (-.15, 0, -.20), (.15, .08, .20), .0010, .03),
    "celular": (celular, (-.085, -.005, -.012), (.085, .325, .012), 0, .05),
    "roca": (roca, (-.35, -.2, -.28), (.36, .28, .28), .012, .07),
    "casa": (casa, (-1.1, 0, -.95), (1.1, 2.6, .95), .012, .11),
    "arbol": (arbol, (-1.0, 0, -.85), (1.15, 2.25, .85), .016, .075),
    "oveja": (oveja, (-.42, 0, -.30), (.58, .50, .30), .0022, .026),
}
FINAS = {"nino": .5, "oveja": .5, "farol": .3, "libro": .35, "celular": .16}     # piezas pequeñas: paso más corto
LISAS = {"celular"}                                          # sin gubia, veta ni desgaste
SIN_SUELO = {"nino", "viga", "tabla", "cruzv", "cruzh", "roca", "celular"}   # las demás se cortan a ras en Y = 0
TERRENOS = ("suelo", "colinas", "monte")                    # colinas y monte traen su camino de oro: oro_<nombre>


def color(p, n, tintes, curv, pinta):
    """veta de olivo + pintura gastada donde el filo sobresale"""
    q = p * V(1, .22, 1)
    w = fbm(q, 3.0, 3) * .34
    an = np.sqrt((p[:, 0] + .13 + w) ** 2 + (p[:, 2] - .21 + w * .7) ** 2)
    veta = .5 + .5 * np.sin(an * 150 + 5 * fbm(q, 7, 2))
    veta = veta ** 2.2 * (.35 + .65 * fbm(p * V(1, .3, 1), 6, 2))
    poro = ruido(p * V(1, .06, 1), 210)
    mad = V(*MAD) * (1.22 - .85 * veta[:, None]) * (.86 + .28 * poro[:, None])
    gast = np.clip(curv * 1.0 + (fbm(p, 9, 4) - .66) * 2.4, 0, 1)
    es_mad = np.abs(tintes - V(*MAD)).sum(1) < 1e-4
    cub = np.where(es_mad, 0, pinta * (1 - .85 * gast))[:, None]
    pint = tintes * (.80 + .4 * fbm(p, 17, 3)[:, None]) * (1.05 - .22 * veta[:, None])
    c = mad * (1 - cub) + pint * cub
    hueco = np.clip(-curv, 0, 1)[:, None]     # suciedad en los huecos
    return np.clip(c * (1 - .55 * hueco), 0, 1)


def guardar(nombre, v, n, c, f):
    v, n, c = [np.ascontiguousarray(a, np.float32) for a in (v, n, c)]; f = np.ascontiguousarray(f, np.uint32)
    with open(AQUI / f"{nombre}.bin", "wb") as o:
        o.write(struct.pack("<II", len(v), len(f)))
        for a in (v, n, c, f): o.write(a.tobytes())
    print(nombre, len(v), "vértices", len(f), "caras", v.min(0).round(2), v.max(0).round(2), flush=True)


def tallar(nombre, paso=.0055):
    fn, lo, hi, amp, sep = PIEZAS[nombre]
    paso *= FINAS.get(nombre, 1)
    lo = np.array(lo) - 4 * paso; hi = np.array(hi) + 4 * paso
    ejes = [np.arange(a, b, paso, dtype=np.float32) for a, b in zip(lo, hi)]
    D = np.empty([len(e) for e in ejes], np.float32)
    r = np.random.default_rng(11)
    gu = lo + r.random((int(np.prod(hi - lo) / sep ** 3 * 1.3), 3)) * (hi - lo)
    arbol = cKDTree(gu * [1, .62, 1])      # golpes alargados en vertical
    for i in range(0, len(ejes[0]), 24):
        P = np.stack(np.meshgrid(ejes[0][i:i + 24], ejes[1], ejes[2], indexing="ij"), -1).astype(np.float32)
        d = None
        for s, _ in fn(P): d = s if d is None else su(d, s, .008)
        m = np.abs(d) < (.03 if nombre not in LISAS else -1)
        if m.any():
            q = arbol.query(P[m] * [1, .62, 1], workers=2)[0] / sep
            d[m] += amp * (1 - np.clip(q / .85, 0, 1) ** 2) + .0012 * (ruido(P[m], 60) - .5)
        d = np.maximum(d, -P[..., 1]) if nombre not in SIN_SUELO else d
        D[i:i + 24] = d
    v, f, _, _ = marching_cubes(D, 0, spacing=(paso,) * 3)
    pix = v / paso
    G = np.stack([map_coordinates(g, pix.T, order=1) for g in np.gradient(gaussian_filter(D, .6))], 1)
    n = G / np.maximum(np.linalg.norm(G, axis=1), 1e-6)[:, None]
    s = 2.6
    lap = map_coordinates(gaussian_filter(D, s), pix.T, order=1) - map_coordinates(D, pix.T, order=1)
    curv = np.clip(lap / (.0030), -1, 1)   # + = filo
    v = v + lo.astype(np.float32)
    dist = np.stack([s for s, _ in fn(v[:, None, :])], 0)[..., 0]
    tin = np.array([t for _, t in fn(v[:2, None, :])], np.float32)[dist.argmin(0)]
    # orientación de caras hacia fuera
    a, b, c_ = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    if ((np.cross(b - a, c_ - a) * n[f[:, 0]]).sum(1) > 0).mean() < .5: f = f[:, ::-1]
    guardar(nombre, v, n, tin if nombre in LISAS else color(v.astype(np.float32), n, tin, curv, .93), f)


def camino_x(z): return .55 * np.sin(z * .23 + .4) * np.clip((9 - z) / 9, 0, 1.6) + .25 * np.sin(z * .61)


def terreno(nombre):
    """suelo tallado a gubia; retícula densa cerca de la cámara (z grande) y abierta al fondo"""
    n = 1000
    if nombre == "suelo":       # casi plano, con lomas al fondo
        x = np.sinh(np.linspace(-3, 3, n)) * 1.2; z = np.linspace(0, 1, n) ** 2.2 * -34 + 7.5
        alt = lambda X, Z: .10 * np.sin(X * .5 + 1) * np.sin(Z * .4) * np.clip(np.hypot(X, Z) / 3 - .8, 0, 1) + np.clip((-Z - 9) / 12, 0, 1) ** 1.5 * (1.5 + 1.1 * np.sin(X * .28 + 2) + .5 * np.sin(X * .7))
    elif nombre == "colinas":   # valle con un camino que se pierde
        x = np.sinh(np.linspace(-3.4, 3.4, n)) * 2.0; z = np.linspace(0, 1, n) ** 2.4 * -95 + 9
        def alt(X, Z):
            d = X - camino_x(Z); v = np.clip(np.abs(d) / 7, 0, 1) ** 1.6
            return v * (1.5 + 1.0 * np.sin(Z * .27 + X * .13) + .7 * np.sin(X * .35 + 2)) + np.clip((-Z - 22) / 45, 0, 1) * (3.2 + 2.6 * np.sin(X * .09 + 1.1) + 1.3 * np.sin(X * .21 + Z * .1)) * np.clip(np.abs(X - 1) / 14 + .25, 0, 1) - .022 * np.exp(-(d / .30) ** 4)
    else:                       # monte: una loma sola
        x = np.sinh(np.linspace(-3.2, 3.2, n)) * 1.7; z = np.linspace(0, 1, n) ** 1.7 * -46 + 12
        def alt(X, Z):
            r = np.hypot(X * .82, (Z + 4) * .8); d = X - camino_x(Z)
            return 2.3 * np.exp(-(r / 4.4) ** 2) - np.clip((r - 6) / 30, 0, 1) * 2.2 + .12 * np.sin(X * 1.1) * np.sin(Z * .9) * np.clip(r / 3, 0, 1) - .022 * np.exp(-(d / .27) ** 4)
    X, Z = np.meshgrid(x, z); p = np.stack([X, 0 * X, Z], -1).reshape(-1, 3)
    r = np.random.default_rng(8)
    Y = alt(X, Z).ravel() + .05 * (fbm(p, 1.1, 5) - .5)
    for esc, a in ((.26, .030), (.11, .010)):     # gubiazos grandes y pequeños
        j = np.floor(p[:, [0, 2]] / esc); best = np.full(len(p), 9.)
        for dx in (-1, 0, 1):
            for dz in (-1, 0, 1):
                c = j + [dx, dz]; h = np.modf(np.sin(c @ np.array([[127.1, 269.5], [311.7, 183.3]])) * 43758.5453)[0] % 1
                best = np.minimum(best, np.hypot(*((c + h) * esc - p[:, [0, 2]]).T * np.array([[1.], [.6]])))
        Y = Y - a * (1 - np.clip(best / esc / .75, 0, 1) ** 2) * np.clip(1.25 - np.abs(p[:, 2]) / 60, .2, 1)
    Yg = Y.reshape(n, n)
    dz = np.gradient(Yg, z, axis=0); dx = np.gradient(Yg, x, axis=1)
    N = np.stack([-dx, np.ones_like(dx), -dz], -1).reshape(-1, 3); N /= np.linalg.norm(N, axis=1)[:, None]
    p[:, 1] = Y
    L = gaussian_filter(Yg, 2.5) - Yg; curv = np.clip(-L.ravel() / .010, -1, 1)
    t = fbm(p, .9, 4)[:, None]; g = fbm(p * V(1, 1, .25), 14, 3)[:, None]
    col = (V(.085, .052, .030) * (1 - t) + V(.17, .105, .060) * t) * (.6 + .8 * g) * (1 + .55 * np.clip(curv, -1, 1)[:, None])
    i = np.arange(n * n).reshape(n, n); a, b, c, d = i[:-1, :-1].ravel(), i[:-1, 1:].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel()
    guardar(nombre, p, N, np.clip(col, 0, 1), np.concatenate([np.stack([a, b, c], 1), np.stack([b, d, c], 1)]))
    if nombre == "suelo": return
    # camino: hilo de pan de oro, agrietado, sobre el surco
    m = 9000; zz = np.interp(np.linspace(0, 1, m), np.linspace(0, 1, n), z); k = 15; u = np.linspace(-1, 1, k)
    from scipy.interpolate import RegularGridInterpolator as RI
    f = RI((-z, x), Yg); an = .17 * (.82 + .30 * fbm(np.stack([zz * 0, zz * 0, zz], -1), 1.7, 3))
    ZZ = np.repeat(zz[:, None], k, 1); XX = camino_x(ZZ) + u * an[:, None] + .02 * (ruido(np.stack([u * 3 + ZZ * 0, 0 * ZZ, ZZ * 7], -1), 1) - .5) * np.abs(u)
    q = np.stack([XX, 0 * XX, ZZ], -1)
    YY = gaussian_filter(f(np.stack([np.clip(-ZZ, -z[0], -z[-1]), XX], -1)), (6, 2)) + .020 + .010 * fbm(q, 9, 3) - .012 * np.abs(u) ** 6
    q[..., 1] = YY; du = np.gradient(q, axis=1); dv = np.gradient(q, axis=0); NN = np.cross(du, dv); NN /= np.linalg.norm(NN, axis=-1)[..., None] + 1e-9; NN *= np.sign(NN[..., 1:2])
    cc = V(.95, .62, .24) * (.75 + .35 * fbm(q, 12, 3)[..., None])
    i = np.arange(m * k).reshape(m, k); a, b, c, d = i[:-1, :-1].ravel(), i[:-1, 1:].ravel(), i[1:, :-1].ravel(), i[1:, 1:].ravel()
    ff = np.concatenate([np.stack([a, b, c], 1), np.stack([b, d, c], 1)])
    ce = q.reshape(-1, 3)[ff].mean(1); ff = ff[fbm(ce, 6.5, 4) < .63]     # hojas de oro que se han caído
    guardar("oro_" + nombre, q.reshape(-1, 3), NN.reshape(-1, 3), cc.reshape(-1, 3), ff)

