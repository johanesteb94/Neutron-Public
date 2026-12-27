// node render.mjs [--t 1,2.5] [--spp 8] [--escala .5] [--salida crudo]   Reanudable: salta los cuadros ya hechos.
import fs from 'node:fs'; import path from 'node:path'; import { pathToFileURL } from 'node:url';
import { PathTracer, CARPETA, PELICULA } from './lib.mjs';
process.env.CINE_LIB = new URL('./lib.mjs', import.meta.url).href;
// por ficha (solo datos) si pelicula.json trae «escena» en sus planos; si no, el código de escenas.mjs
const porFicha = Object.values(PELICULA.planos).every((p) => p.escena);
if (!porFicha && process.env.CINE_SEGURO) throw new Error('modo seguro: esta película no es una ficha');
const { ESCENAS } = await import(porFicha ? new URL('./ficha.mjs', import.meta.url).href : pathToFileURL(path.join(CARPETA, 'escenas.mjs')).href);
const r = process.argv.slice(2), op = (n, d) => { const i = r.indexOf(n); return i < 0 ? d : r[i + 1]; };
const e = +op('--escala', 1), FPS = PELICULA.fps, W = Math.round((PELICULA.ancho || 1080) * e), H = Math.round((PELICULA.alto || 1920) * e), salida = path.join(CARPETA, op('--salida', 'crudo'));
const lista = []; const ts = op('--t');
for (const [p, d] of Object.entries(PELICULA.planos)) {
  if (!ESCENAS[p]) throw new Error(`escenas.mjs no trae el plano «${p}» de pelicula.json`);
  const a = Math.round(d.desde * FPS), b = Math.round(d.hasta * FPS);
  // --t: cada instante con sus vecinos (±2), para que el acabado limpie el ruido como en el video de verdad
  const fr = ts ? [...new Set(ts.split(',').flatMap((t) => [-2, -1, 0, 1, 2].map((k) => Math.round(+t * FPS) + k)))].filter((i) => i >= a && i < b) : Array.from({ length: b - a }, (_, k) => a + k);
  for (const i of fr) lista.push([p, i, +op('--spp', d.spp || 8)]);
}
const falta = lista.filter(([p, i]) => !fs.existsSync(path.join(salida, p, String(i).padStart(4, '0') + '.json')));
console.log(`cuadros: ${lista.length}, faltan ${falta.length}`);
if (falta.length) {
  const pt = await PathTracer.launch({ log: () => {} }); const t0 = Date.now(); let n = 0;
  try {
    for (const [p, i, spp] of falta) {
      fs.mkdirSync(path.join(salida, p), { recursive: true });
      const o = path.join(salida, p, String(i).padStart(4, '0')), s = ESCENAS[p](i / FPS); s.render.seed = i * 7 + 1;
      await pt.render(s, { spp, width: W, height: H, hf: o + '.hf' });
      fs.writeFileSync(o + '.json', JSON.stringify({ t: i / FPS, ancho: W, cam: s.cam, extra: s.extra })); n++;
      if (n < 3 || n % 24 === 0 || n === falta.length) { const m = (Date.now() - t0) / 1000 / n; console.log(`${p} ${i} · ${n}/${falta.length} · ${m.toFixed(1)} s por cuadro · faltan ${((falta.length - n) * m / 60).toFixed(0)} min`); }
    }
  } finally { await pt.close(); }
}
