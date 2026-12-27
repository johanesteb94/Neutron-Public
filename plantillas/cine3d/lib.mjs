// Lo común de las escenas: carga el motor preparado, las mallas talladas y los atajos de luz y materiales.
import fs from 'node:fs'; import path from 'node:path'; import { pathToFileURL } from 'node:url';
export const CARPETA = path.resolve(process.env.CINE_CARPETA || '.');
export const PELICULA = JSON.parse(fs.readFileSync(path.join(CARPETA, 'pelicula.json'), 'utf8'));
const imp = (f) => import(pathToFileURL(path.join(CARPETA, 'motor', 'src', f)).href);
export const { Scene } = await imp('scene.mjs'); export const G = await imp('geom.mjs'); export const { PathTracer } = await imp('host.mjs');
// — tiempo y números (todo es función pura de t: nada de Math.random ni relojes) —
export const azar = (s) => () => { s |= 0; s = (s + 0x6D2B79F5) | 0; let r = Math.imul(s ^ (s >>> 15), 1 | s); r = (r + Math.imul(r ^ (r >>> 7), 61 | r)) ^ r; return ((r ^ (r >>> 14)) >>> 0) / 4294967296; };
export const lim = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x));
export const prog = (t, a, b) => lim((t - a) / (b - a));
export const suave = (x) => x * x * x * (x * (x * 6 - 15) + 10);
export const mez = (a, b, k) => Array.isArray(a) ? a.map((v, i) => v + (b[i] - v) * k) : a + (b - a) * k;
export const llama = (t) => 1 + .035 * Math.sin(t * 7.1) + .025 * Math.sin(t * 11.7 + 1) + .02 * Math.sin(t * 3.3 + 2);
export const VELA = [1, .60, .27], LUNA = [.42, .60, 1];
// — mallas —
const memo = new Map();
export function malla(nombre) {
  const f = path.join(CARPETA, 'mallas', nombre + '.bin');
  if (memo.has(nombre)) return memo.get(nombre);
  const b = fs.readFileSync(f), ab = b.buffer.slice(b.byteOffset, b.byteOffset + b.byteLength);
  const [nv, nf] = new Uint32Array(ab, 0, 2); let o = 8; const tira = (n) => { const a = new Float32Array(ab, o, n); o += 4 * n; return a; };
  const g = { positions: tira(nv * 3), normals: tira(nv * 3), colors: tira(nv * 3), indices: new Uint32Array(ab, o, nf * 3), uvs: new Float32Array(0), key: `${nombre}-${fs.statSync(f).mtimeMs}` };
  memo.set(nombre, g); return g;
}
/** puntos centrales de un camino de oro (oro_colinas, oro_monte); en(eje, z) da el punto a esa profundidad */
export const eje = (n) => { const m = malla(n).positions, L = []; for (let i = 7; i < m.length / 3; i += 15) L.push([m[i * 3], m[i * 3 + 1], m[i * 3 + 2]]); return L; };
export const en = (L, z) => { let a = 0, b = L.length - 1; while (b - a > 1) { const c = (a + b) >> 1; if (L[c][2] > z) a = c; else b = c; } return L[a]; };
// — escena —
const MATERIALES = {
  madera: { baseColor: [1, 1, 1], vertexColor: true, roughness: .52, specular: .45, bump: .12, bumpScale: 90 },
  tierra: { baseColor: [1, 1, 1], vertexColor: true, roughness: .78, specular: .3 },
  oro: { baseColor: [1, 1, 1], vertexColor: true, metallic: 1, roughness: .33, bump: .5, bumpScale: 40 },
  paja: { baseColor: [1, 1, 1], vertexColor: true, roughness: .6, diffuseTransmission: .25 },
  vidrio: { baseColor: [1, 1, 1], vertexColor: true, roughness: .18, specular: .6, clearcoat: 1, clearcoatRoughness: .05 },
};
/** cielo: 'noche' | 'atardecer' | 'gris' | 'alba' | [r, g, b]. Devuelve la escena con .pon(pieza, {position…}, material) */
export function escena(cielo, { intensidad = 1, ...render } = {}) {
  const s = new Scene({ width: PELICULA.ancho || 1080, height: PELICULA.alto || 1920, maxBounces: 4, rrStart: 2, clampIndirect: 5, regularize: .2, post: { iterations: 4, sigmaL: 3 }, ...render });
  s.env(Array.isArray(cielo) ? { type: 'color', color: cielo, intensity: intensidad } : { type: 'hdr', file: path.join(CARPETA, 'mallas', cielo + '.pfm'), intensity: intensidad });
  const mats = {}, refs = {};
  s.mat = (n) => typeof n === 'number' ? n : (mats[n] ??= s.material(MATERIALES[n]));
  s.ref = (n, m = 'madera') => refs[n + '|' + m] ??= s.mesh(malla(n), { materials: [s.mat(m)] });
  s.pon = (n, d = {}, m = 'madera') => s.instance(s.ref(n, m), d);
  s.extra = {};
  return s;
}
/** cámara con desenfoque real: foco = punto nítido; ap = apertura en metros (.02 de una figura, .004 de un objeto) */
export function camara(s, position, target, fov, foco, ap = .02) { s.camera({ position, target, fov, apertureRadius: ap, focusTarget: foco }); s.cam = { position, target, fov, foco }; }
export const esfera = (s, position, radius, intensity, color = VELA) => intensity > 0 && s.light({ type: 'sphere', position, radius, intensity, color, visible: false });
export const foco = (s, position, target, size, intensity, color) => intensity > 0 && s.light({ type: 'rect', position, target, size, intensity, color, visible: false });
export const sol = (s, direction, irradiance, color, angle = 1.5) => irradiance > 0 && s.light({ type: 'sun', direction, angle, irradiance, color });
/** una pieza alargada (viga, tabla) de a hasta b */
export function palo(s, pieza, a, b, largo, e = 1, giro = 0) {
  const d = b.map((v, i) => v - a[i]), l = Math.hypot(...d), u = d.map((v) => v / l), c = [u[2], 0, -u[0]], sn = Math.hypot(...c);
  const q = sn < 1e-5 ? [0, 0, 0, 1] : G.quatAxisAngle(c, Math.atan2(sn, u[1]) * 180 / Math.PI);
  s.instance(s.ref(pieza), { position: mez(a, b, .5), rotation: giro ? G.quatMul(q, G.quatAxisAngle([0, 1, 0], giro)) : q, scale: [Array.isArray(e) ? e[0] : e, l / largo, Array.isArray(e) ? e[1] : e] });
}
/** pantalla encendida con una imagen (captura de una app) para la pieza «celular»; brillo 1 = visible sin cegar */
export function pantalla(s, imagen, { position = [0, 0, 0], rotation = [0, 0, 0], brillo = 1, ancho = .143, alto = .3035, radio = .017 } = {}) {
  const P = [0, .16, .0049], N = [0, 0, 1], T = [.5, .5], I = [], n = 48;      // abanico con las esquinas redondas
  for (let k = 0; k < n; k++) {
    const a = (k + .5) / n * 2 * Math.PI, c = Math.cos(a), q = Math.sin(a), x = Math.sign(c) * (ancho / 2 - radio) + c * radio, y = Math.sign(q) * (alto / 2 - radio) + q * radio;
    P.push(x, .16 + y, .0049); N.push(0, 0, 1); T.push(x / ancho + .5, .5 - y / alto); I.push(0, k + 1, (k + 1) % n + 1);
  }
  const g = { positions: new Float32Array(P), normals: new Float32Array(N), uvs: new Float32Array(T), indices: new Uint32Array(I), key: `pantalla-${ancho}-${alto}-${radio}` };
  const m = s.material({ baseColor: [.01, .01, .01], roughness: .12, specular: .5, emission: [1, 1, 1], emissionStrength: brillo * .36, emissionTex: s.texture(path.resolve(CARPETA, imagen)) });
  s.instance(s.mesh(g, { materials: [m] }), { position, rotation });
}
