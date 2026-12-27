// Convierte la ficha de un plano (datos de pelicula.json, sin código) en la escena del instante t.
import fs from 'node:fs'; import path from 'node:path';
import { CARPETA, PELICULA, G, escena, camara, pantalla, palo, eje, en, lim, suave, mez, llama, VELA, LUNA } from './lib.mjs';
const DECORADOS = JSON.parse(fs.readFileSync(new URL('./decorados.json', import.meta.url), 'utf8'));
const COLOR = { vela: VELA, luna: LUNA, blanco: [1, .95, .88] };
/** resuelve los valores que cambian: {"de": x, "a": y, "entre": [0, 1], "curva": "suave"|"lineal"}; u = 0..1 del plano */
const valor = (v, u) => {
  if (Array.isArray(v)) return v.map((x) => valor(x, u));
  if (!v || typeof v !== 'object') return v;
  if ('de' in v && 'a' in v) { const [a, b] = v.entre || [0, 1], k = lim((u - a) / Math.max(b - a, 1e-6)); return mez(v.de, v.a, v.curva === 'lineal' ? k : suave(k)); }
  return Object.fromEntries(Object.entries(v).map(([k, x]) => [k, valor(x, u)]));
};
function juntar(e) {
  const d = e.decorado ? DECORADOS[e.decorado] : {}, quitar = new Set(e.quitar || []);
  return { ...d, ...e, piezas: [...(d.piezas || []).filter((p) => !quitar.has(p.pieza)), ...(e.piezas || [])], luces: [...(d.luces || []), ...(e.luces || [])], camara: { ...d.camara, ...e.camara }, acabado: { ...d.acabado, ...e.acabado } };
}
const suma = (a, b, k = 1) => a.map((v, i) => v + b[i] * k);
function construir(ficha, t, u) {
  const f = valor(ficha, u), s = escena(f.cielo || 'noche', { intensidad: f.intensidad_cielo ?? 1, maxBounces: 5 }), brillan = [];
  const luz = (p, l) => { const i = l.fuerza * (l.llama ? llama(t) : 1); if (i > 0) { s.light({ type: 'sphere', position: p, radius: l.radio ?? .03, intensity: i, color: COLOR[l.color] || l.color || VELA, visible: false }); brillan.push({ p, a: l.brillo ?? 1, nucleo: l.nucleo ?? 20, halo: l.halo ?? 200, fuga: l.fuga ?? .1 }); } };
  for (const p of f.piezas) {
    let pos = p.en || [0, 0, 0], giro = p.giro || [0, 0, 0];
    if (p.camino) { const L = eje(p.camino), a = en(L, p.z), b = en(L, p.z - .5), paso = (p.z ?? 0) * 2.1 * Math.PI; pos = [a[0], a[1] - .015 + .022 * Math.abs(Math.sin(paso)), a[2]]; giro = [2.5, Math.atan2(b[0] - a[0], b[2] - a[2]) * 180 / Math.PI, 1.5 * Math.sin(paso)]; }
    for (let i = 0; i < (p.veces || 1); i++) s.pon(p.pieza, { position: suma(pos, p.paso || [0, 0, 0], i), rotation: suma(giro, p.giro_paso || [0, 0, 0], i), scale: p.escala ?? 1 }, p.material || (p.pieza === 'celular' ? 'vidrio' : 'madera'));
    if (p.luz) luz(suma(pos, G.qrot(G.quatFromEuler([0, giro[1], 0]), p.luz.en || [0, 0, 0])), p.luz);
    if (p.imagen) pantalla(s, p.imagen, { position: pos, rotation: giro, brillo: p.brillo ?? 1 });
  }
  for (const p of f.palos || []) palo(s, p.pieza, p.desde, p.hasta, p.pieza === 'viga' ? 2.5 : 1.5, p.grosor ?? 1);
  const c = f.camara; camara(s, c.en, c.mira, c.fov ?? 38, c.foco || c.mira, c.apertura ?? .01);
  s.extra = { ...f.acabado };
  for (const l of f.luces) {
    if (l.tipo === 'punto') luz(l.en, l);
    else if (l.tipo === 'ventana') l.fuerza > 0 && s.light({ type: 'rect', position: l.en, target: l.hacia, size: l.tam || [1, 1], intensity: l.fuerza, color: COLOR[l.color] || l.color || LUNA, visible: false });
    else { const d = l.detras_de ? suma(l.detras_de, c.en, -1) : l.direccion; if (l.fuerza > 0) s.light({ type: 'sun', direction: d, angle: l.angulo ?? 1.5, irradiance: l.fuerza, color: COLOR[l.color] || l.color || VELA }); if (l.visible > 0) { const n = Math.hypot(...d); s.extra.sol = { p: suma(c.en, d.map((v) => v / n), 80), fuerza: l.visible }; } }
  }
  s.extra.luces = [...brillan, ...(s.extra.luces || [])];
  return s;
}
export const ESCENAS = Object.fromEntries(Object.entries(PELICULA.planos).map(([n, p]) => { const j = juntar(p.escena || {}); return [n, (t) => construir(j, t, (t - p.desde) / (p.hasta - p.desde))]; }));
