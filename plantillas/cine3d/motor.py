"""Prepara el motor del kit: copia el HVE que ya está instalado (MIT, Higgsfield AI) y le aplica unos arreglos de
velocidad. El HVE original no se toca. Medido (RTX 3050, 3,5 M de triángulos): lo que no es GPU baja de ~5 s a ~1,5 s
por cuadro, porque las mallas que no cambian se quedan en la tarjeta y el resultado sale en un solo archivo .hf."""
import os
import shutil
from pathlib import Path

RUTA = Path("skills") / "code-based-films" / "engine"
ARREGLOS = [
    ("src/pack.mjs", "  const trisBuf = new Float32Array(triTotal * 12), shadeBuf = new Float32Array(triTotal * 16);\n  for (const b of unique) { trisBuf.set(b.p.tris, b.tri * 12); shadeBuf.set(b.p.shade, b.tri * 16); }",
     "  const firma = [...byKey.keys()].join('|');\n  if (cache.firma !== firma) {\n    const T = new Float32Array(triTotal * 12), S = new Float32Array(triTotal * 16);\n"
     "    for (const b of unique) { T.set(b.p.tris, b.tri * 12); S.set(b.p.shade, b.tri * 16); }\n    cache.firma = firma; cache.T = T; cache.S = S;\n  }\n  const trisBuf = cache.T, shadeBuf = cache.S;"),
    ("src/pack.mjs", "  for (const b of unique) nodeBuf.set(", "  const fN = [...byKey.keys()].join('|');\n  if (cache.fN === fN) nodeBuf.set(cache.N, 0);\n  else { for (const b of unique) nodeBuf.set("),
    ("src/pack.mjs", "b.node * 64);\n  nodeBuf.set(new Uint8Array(relocateBVH(tlasNodes", "b.node * 64); cache.fN = fN; cache.N = nodeBuf.slice(0, nodeTotal * 64); }\n  nodeBuf.set(new Uint8Array(relocateBVH(tlasNodes"),
    ("src/host.mjs", "const hash = k === 'params' ? id : crypto.createHash('sha1').update(new Uint8Array(b)).digest('hex');",
     "this.hh ??= new WeakMap(); let hash = k === 'params' ? id : this.hh.get(b);\n      if (!hash) { hash = crypto.createHash('sha1').update(new Uint8Array(b)).digest('hex'); this.hh.set(b, hash); }"),
    ("src/host.mjs", "    const manifest = {\n", "    const cola = this.cache.N ? this.cache.N.byteLength : 0;\n    if (cola) buffers.nodes = { url: `/frame/${id}/buf/nodes`, hash: this.cache.fN, bytes: pk.blobs.nodes.byteLength, cola, urlCola: `/frame/${id}/cola/nodes` };\n    const manifest = {\n"),
    ("src/host.mjs", "      if (parts[2] === 'buf') {", "      if (parts[2] === 'cola') { res.writeHead(200, { 'Content-Type': 'application/octet-stream' }); return res.end(Buffer.from(fr.blobs.nodes, fr.manifest.buffers.nodes.cola)); }\n      if (parts[2] === 'buf') {"),
    ("src/host.mjs", "for (const k of ['rgb16', ...(opts", "for (const k of [...(opts.out ? ['rgb16'] : []), ...(opts"),
    ("src/host.mjs", "depth: px * 16 }[kind]", "depth: px * 16, hf: px * 8 }[kind]"),
    ("src/host.mjs", "linear: !!opts.linear, depth: !!depthOut,", "linear: !!opts.linear || !!opts.hf, depth: !!depthOut || !!opts.hf, hf: !!opts.hf,"),
    ("src/host.mjs", "    let pngBytes = 0;\n", "    let pngBytes = 0;\n    if (opts.hf) { fs.writeFileSync(opts.hf, this.results.get(`${id}/hf`)); this.results.delete(`${id}/hf`); }\n"),
    ("web/renderer.js", "    if (this.bufKeys[name] === desc.hash && this.bufs[name]) return false;",
     "    if (desc.cola && this.bufKeys[name] === desc.hash && this.nodosBytes === desc.bytes) { this.device.queue.writeBuffer(this.bufs[name], desc.cola, await (await fetch(desc.urlCola)).arrayBuffer()); return false; }\n"
     "    if (desc.cola) this.nodosBytes = desc.bytes; else\n    if (this.bufKeys[name] === desc.hash && this.bufs[name]) return false;"),
    ("web/renderer.js", "    await post(`/result/${id}/rgb16`, out16);\n",
     "    if (man.hf) {\n      const L = new Float32Array(lin), Z = new Float32Array(dep), o = new Float16Array(L.length);\n      for (let i = 3; i < L.length; i += 4) L[i] = Z[i];\n"
     "      o.set(L); await post(`/result/${id}/hf`, o.buffer); lin = dep = null;\n    } else await post(`/result/${id}/rgb16`, out16);\n"),
]


def buscar_hve() -> Path:
    """NEUTRON_HVE manda; si no, el HVE junto a Neutron o dentro de él (las mismas carpetas de puente/video_local.py)."""
    raiz = Path(__file__).resolve().parents[2]
    for c in (os.environ.get("NEUTRON_HVE"), raiz / "herramientas" / "hve", raiz.parent / "herramientas" / "hve"):
        if c and (Path(c) / RUTA / "node_modules" / "puppeteer-core").is_dir():
            return Path(c)
    raise SystemExit("No encontré HVE con sus node_modules. Dilo con NEUTRON_HVE=<carpeta de hve> (video_local «estado» la muestra).")


def arreglar(carpeta: Path) -> None:
    """Cada arreglo tiene que encajar exactamente una vez: si HVE cambió de versión, se detiene en vez de adivinar."""
    for archivo, antes, despues in ARREGLOS:
        f = Path(carpeta) / archivo
        t = f.read_text(encoding="utf-8")
        if t.count(antes) != 1:
            raise SystemExit(f"HVE cambió: el arreglo de {archivo} ya no encaja ({t.count(antes)} veces): {antes[:70]!r}")
        f.write_text(t.replace(antes, despues), encoding="utf-8", newline="\n")


def preparar(destino: Path) -> Path:
    """Deja <destino>/motor listo (si no estaba) y devuelve la carpeta de node_modules que usa."""
    origen = buscar_hve() / RUTA
    destino = Path(destino) / "motor"
    if not (destino / "listo.txt").is_file():
        for sub in ("src", "web"):
            shutil.copytree(origen / sub, destino / sub, dirs_exist_ok=True)
        shutil.copy2(origen / "package.json", destino / "package.json")
        licencia = buscar_hve() / "LICENSE"
        if licencia.is_file():
            shutil.copy2(licencia, destino / "LICENSE")
        arreglar(destino)
        (destino / "listo.txt").write_text(str(origen), encoding="utf-8")
    return origen / "node_modules"
