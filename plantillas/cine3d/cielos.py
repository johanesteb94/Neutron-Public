"""Cielos (equirectangulares, .pfm): noche, atardecer, gris (noche nublada) y alba. El fondo es -Z."""
import numpy as np
from tallar import fbm, AQUI
W, H = 2048, 1024
u, v = np.meshgrid((np.arange(W) + .5) / W, (np.arange(H) + .5) / H)
ph, th = (u - .5) * 2 * np.pi, v * np.pi
d = np.stack([np.sin(th) * np.cos(ph), np.cos(th), np.sin(th) * np.sin(ph)], -1).astype(np.float32)
el = np.clip(d[..., 1], 0, 1)[..., None]
q = d / (np.abs(d[..., 1:2]) + .22) + 9
w = fbm(q, 1.3, 4)[..., None]
nub = np.clip((fbm(q * [1, 1, 1.0] + w * .9, 2.2, 7)[..., None] - .47) * 4.2, 0, 1)
al = np.clip(-d[..., 2:3], 0, 1)      # hacia el fondo (-Z)
hz = np.exp(-el * 9)
def pfm(n, a):
    a = np.where(d[..., 1:2] < 0, a * np.exp(d[..., 1:2] * 6), a).astype("<f4")
    open(AQUI / f"{n}.pfm", "wb").write(f"PF\n{W} {H}\n-1.0\n".encode() + a[::-1].tobytes())
C = lambda *x: np.array(x, np.float32)
noche = C(.0035, .0065, .016) * (1 - hz) + C(.012, .024, .048) * hz
pfm("noche", noche * (1 - .35 * nub) + nub * C(.010, .017, .034) * (.4 + 1.2 * hz))
base = C(.004, .008, .022) * (1 - hz) + C(.05, .045, .06) * hz
sol = al ** 10 * np.exp(-el * 6)
pfm("atardecer", base + sol * C(.55, .22, .07) + al ** 60 * hz * C(1.2, .55, .17) + nub * (C(.006, .008, .016) + al ** 5 * np.exp(-el * 2.6) * C(.20, .070, .035)) - nub * base * .4)
pfm("gris", (C(.004, .006, .011) * (1 - hz) + C(.018, .024, .036) * hz) * (1 - .3 * nub) + nub * C(.012, .016, .024) * (.3 + hz))
base = C(.006, .011, .030) * (1 - hz) + C(.07, .055, .06) * hz
pfm("alba", base + al ** 7 * np.exp(-el * 4.2) * C(.75, .30, .09) + al ** 40 * np.exp(-el * 6) * C(2.6, 1.25, .42) + nub * al ** 3 * np.exp(-el * 1.7) * C(.42, .155, .06) - nub * base * .3)
