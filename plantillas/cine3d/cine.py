# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["numpy>=2,<3", "scipy", "scikit-image", "numba", "pillow"]
# ///
"""Cine 3D de Neutron: figuras talladas, luz calculada y acabado de película, en local.

    uv run cine.py nuevo    <carpeta> [codigo]   copia el ejemplo para empezar, por ficha o con código (nunca pisa nada)
    uv run cine.py validar  <carpeta>            revisa pelicula.json sin renderizar
    uv run cine.py tallar   <carpeta>            talla las mallas y cielos que use la película
    uv run cine.py probar   <carpeta> 1,2.5,4    unos instantes terminados, en una lámina: pruebas/lamina.png
    uv run cine.py todo     <carpeta>            render + acabado + revisión + videos (reanudable)
    uv run cine.py acabar | revisar | entregar <carpeta>     un solo paso (acabar rehace textos, color y brillo)

Dos formas de escribir los planos: por FICHA (solo datos en pelicula.json; la puede llenar cualquier IA) o con CÓDIGO
(escenas.mjs y piezas.py, que corren fuera de la jaula: si los escribió otra IA, se leen antes). CINE_SEGURO=1 solo acepta fichas."""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from multiprocessing import Pool
from pathlib import Path

AQUI = Path(__file__).resolve().parent
CIELOS = ("noche", "atardecer", "gris", "alba")
VERSIONES = {   # siempre desde los cuadros PNG, una sola compresión cada una (las mismas ideas de puente/video_local.py)
    "original": ["-crf", "10"], "redes": ["-crf", "15", "-maxrate", "20M", "-bufsize", "40M"], "ligera": ["-crf", "20", "-maxrate", "3M", "-bufsize", "6M"]}


def _ficha():
    s = importlib.util.spec_from_file_location("cine3d_ficha", AQUI / "ficha.py"); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m


def validar(peli: dict, carpeta=None) -> list[str]:
    """Los errores de pelicula.json, en palabras. Lista vacía = se puede renderizar."""
    e = []
    if not isinstance(peli.get("fps"), int) or not 12 <= peli["fps"] <= 60: e.append("fps: un entero de 12 a 60 (24 es cine)")
    planos = peli.get("planos") or {}
    if not planos: return e + ["planos: hace falta al menos uno"]
    fin = max(p.get("hasta", 0) for p in planos.values()); ordenados = sorted(planos.items(), key=lambda x: x[1].get("desde", 0)); hasta = 0
    for n, p in ordenados:
        if not re.fullmatch(r"[a-z0-9_-]+", n): e.append(f"plano «{n}»: solo minúsculas, números y guiones")
        if not 0 <= p.get("desde", -1) < p.get("hasta", 0): e.append(f"plano «{n}»: «desde» tiene que ser menor que «hasta»")
        if p.get("desde", 0) > hasta + 1e-6: e.append(f"entre {hasta} y {p['desde']} s no hay ningún plano: quedaría negro")
        if p.get("entra", 1.2) + p.get("sale", 1.2) > p.get("hasta", 0) - p.get("desde", 0): e.append(f"plano «{n}»: los fundidos duran más que el plano; alarga el plano o baja «entra» y «sale»")
        hasta = max(hasta, p.get("hasta", 0))
    if fin > 180: e.append("más de 180 s: pártelo en varias películas")
    for x in ("ancho", "alto"):
        if peli.get(x, 1080) % 2: e.append(f"{x}: tiene que ser par")
    for q in peli.get("textos", []):
        n = " ".join(q.get("lineas", [])) or "(vacío)"
        if not q.get("lineas"): e.append("hay un texto sin «lineas»")
        if q.get("tipo", "titulo") not in ("titulo", "nombre", "frase"): e.append(f"texto «{n}»: tipo titulo, nombre o frase")
        if q.get("tono", "claro") not in ("claro", "oro", "frio"): e.append(f"texto «{n}»: tono claro, oro o frio")
        if not 0 <= q.get("y", -1) <= .88: e.append(f"texto «{n}»: «y» va de 0 (arriba) a 0.88")
        if q.get("hasta", 0) - q.get("desde", 0) < 1.5 + .28 * len(n.split()): e.append(f"texto «{n}»: no da tiempo de leerlo; dura {q.get('hasta', 0) - q.get('desde', 0):.1f} s y necesita {1.5 + .28 * len(n.split()):.1f} o más: baja «desde» o sube «hasta»")
        if q.get("hasta", 0) > fin + 1e-6: e.append(f"texto «{n}»: termina después de la película, que acaba en {fin:g} s")
    if any(isinstance(p, dict) and "escena" in p for p in planos.values()): e += _ficha().revisar(peli, carpeta)
    return e


def usadas(texto: str, piezas, terrenos) -> tuple[list, list, list]:
    """(piezas, terrenos, cielos) que nombra escenas.mjs entre comillas."""
    nombres = set(re.findall(r"['\"`]([a-z0-9_]+)['\"`]", texto))
    return [p for p in piezas if p in nombres], [t for t in terrenos if t in nombres or "oro_" + t in nombres], [c for c in CIELOS if c in nombres]


def _piezas(c: Path):
    sys.path.insert(0, str(AQUI)); import tallar
    if (c / "piezas.py").is_file() and not os.environ.get("CINE_SEGURO"): sys.path.insert(0, str(c)); import piezas  # noqa: F401  (agrega las suyas a PIEZAS)
    return tallar


def _texto(c: Path) -> str:
    """donde se nombran las piezas: la ficha (con sus decorados) o escenas.mjs"""
    planos = json.loads((c / "pelicula.json").read_text(encoding="utf-8"))["planos"]
    if not all("escena" in p for p in planos.values()): return (c / "escenas.mjs").read_text(encoding="utf-8")
    ficha = _ficha()
    return json.dumps([planos, [ficha.DECORADOS.get(p["escena"].get("decorado")) for p in planos.values()], [p["escena"].get("cielo", "noche") for p in planos.values() if "decorado" not in p["escena"]]])


def al_dia(c: Path, peli: dict):
    """Por ficha: si un plano cambió, sus cuadros viejos no sirven y se rehacen; si cambió cualquier cosa, el acabado también."""
    if not all("escena" in p for p in peli["planos"].values()): return
    def huella(x): return hashlib.sha256(json.dumps(x, sort_keys=True).encode()).hexdigest()
    def medio(n): return hashlib.sha256((c / n).read_bytes()).hexdigest()
    comun = [peli["fps"], peli.get("ancho", 1080), peli.get("alto", 1920)]; dec = _ficha().DECORADOS
    ahora = {n: huella([comun, p["desde"], p["hasta"], p.get("spp", 8), p["escena"], dec.get(p["escena"].get("decorado")), [medio(q["imagen"]) for q in p["escena"].get("piezas", []) if q.get("imagen")]]) for n, p in peli["planos"].items()}
    f = c / "huellas.json"; antes = json.loads(f.read_text()) if f.is_file() else {}
    for d in (c / "crudo").glob("*"):
        if d.is_dir() and antes.get(d.name) != ahora.get(d.name): print("cambió el plano", d.name, "· se rehace", flush=True); shutil.rmtree(d)
    todo = huella([ahora, peli["planos"], peli.get("textos")])
    if antes.get("*") != todo: shutil.rmtree(c / "cuadros", ignore_errors=True)
    f.write_text(json.dumps({**ahora, "*": todo}))


def _tallar_una(a):
    c, clase, n, paso = a; t = _piezas(Path(c)); t.terreno(n) if clase == "terreno" else t.tallar(n, paso)


def tallar(c: Path):
    t = _piezas(c); (c / "mallas").mkdir(exist_ok=True); pz, te, ci = usadas(_texto(c), t.PIEZAS, t.TERRENOS)
    fecha = max([(AQUI / "tallar.py").stat().st_mtime] + [f.stat().st_mtime for f in [c / "piezas.py"] if f.is_file()])
    nueva = lambda n, x="bin": not (c / "mallas" / f"{n}.{x}").is_file() or (c / "mallas" / f"{n}.{x}").stat().st_mtime < fecha
    falta = [(str(c), "terreno", n, 0) for n in te if nueva(n)] + [(str(c), "pieza", n, .014 if n in ("casa", "arbol") else .006) for n in pz if nueva(n)]
    print("tallar:", ", ".join(f[2] for f in falta) or "nada nuevo", flush=True)
    if falta:
        with Pool(min(2, len(falta))) as p: p.map(_tallar_una, falta, 1)
    if any(nueva(n, "pfm") for n in ci): import cielos  # noqa: F401


def render(c: Path, *extra):
    import motor
    node = shutil.which("node") or sys.exit("Falta Node (22 o más nuevo).")
    r = subprocess.run([node, str(AQUI / "render.mjs"), *extra], env={**os.environ, "CINE_CARPETA": str(c), "NODE_PATH": str(motor.preparar(c))})
    if r.returncode: sys.exit(f"El render se detuvo (código {r.returncode}). Vuelve a pedirlo: sigue donde iba.")


def _acabar_uno(a):
    crudo, salida, i = a; f = Path(salida) / f"f_{i:04d}.png"
    if not f.exists():
        from acabado import cuadro
        cuadro(crudo, i).save(str(f) + ".tmp", "PNG", compress_level=1); os.replace(str(f) + ".tmp", f)
    return i


def acabar(c: Path, cuadros, crudo="crudo", salida="cuadros"):
    (c / salida).mkdir(parents=True, exist_ok=True); cuadros = list(cuadros)
    with Pool(max(1, min(4, (os.cpu_count() or 4) // 3))) as p:
        for k, _ in enumerate(p.imap_unordered(_acabar_uno, [(str(c / crudo), str(c / salida), i) for i in cuadros]), 1):
            if k % 48 == 0 or k == len(cuadros): print(f"acabado {k}/{len(cuadros)}", flush=True)


def _mini(f):
    import numpy as np
    from PIL import Image
    return np.asarray(Image.open(f).convert("L").reduce(8), np.float32)


def revisar(c: Path, n: int) -> bool:
    import numpy as np
    fs = [c / "cuadros" / f"f_{i:04d}.png" for i in range(n)]; falta = [f.name for f in fs if not f.exists()]
    if falta: print("faltan", len(falta), "cuadros:", falta[:5]); return False
    with Pool(3) as p: V = np.stack(p.map(_mini, fs, 16))
    m = V.mean((1, 2)); salto = np.abs(np.diff(V, axis=0)).mean((1, 2)); par = np.abs(V[2:] - 2 * V[1:-1] + V[:-2]).mean((1, 2))
    raros = [int(k) + 1 for k in np.where(par > 4 * np.median(par) + 2)[0]]
    print(f"luz media {m.min():.0f}-{m.max():.0f} de 255 · cambio máximo {salto.max():.1f} · parpadeo mediano {np.median(par):.2f}, máximo {par.max():.2f}")
    if m.max() < 25: print("AVISO: todo es muy oscuro; en un celular al sol no se verá. Sube «exposicion».")
    if raros: print("AVISO: posible parpadeo en los cuadros", raros[:10])
    return True


def argv_entregar(ffmpeg: str, c: Path, peli: dict, version: str) -> list[str]:
    fps, w, h = peli["fps"], peli.get("ancho", 1080), peli.get("alto", 1920); dura = max(p["hasta"] for p in peli["planos"].values())
    au = ["-i", str(c / peli["audio"])] if peli.get("audio") else []; tam = f"{w * 2 // 3 // 2 * 2}:{h * 2 // 3 // 2 * 2}:" if version == "ligera" else ""
    return [ffmpeg, "-y", "-v", "error", "-framerate", str(fps), "-i", str(c / "cuadros" / "f_%04d.png"), *au, "-map", "0:v", *(["-map", "1:a", "-c:a", "aac", "-b:a", "256k"] if au else []), "-t", str(dura),
            "-vf", f"scale={tam}out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd,format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
            "-c:v", "libx264", "-preset", "slow", *VERSIONES[version], "-profile:v", "high", "-x264-params", "aq-mode=3", "-g", str(fps * 2), "-movflags", "+faststart",
            str(c / "videos" / {"original": "video-original.mp4", "redes": "video.mp4", "ligera": "video-ligera.mp4"}[version])]


def entregar(c: Path, peli: dict):
    ff = shutil.which("ffmpeg") or os.environ.get("NEUTRON_FFMPEG") or sys.exit("Falta FFmpeg."); (c / "videos").mkdir(exist_ok=True)
    ps = [(v, subprocess.Popen(argv_entregar(ff, c, peli, v))) for v in VERSIONES]
    if any(p.wait() for _, p in ps): sys.exit("FFmpeg falló.")
    for f in sorted((c / "videos").glob("*.mp4")): print(f"{f} · {f.stat().st_size / 1e6:.1f} MB")


def lamina(c: Path, cuadros):
    from PIL import Image
    n = len(cuadros); col = min(n, 5); im = [Image.open(c / "pruebas" / "cuadros" / f"f_{i:04d}.png").convert("RGB") for i in cuadros]; w = 2000 // col; h = w * im[0].height // im[0].width
    o = Image.new("RGB", (w * col, -(-n // col) * h))
    for k, x in enumerate(im): o.paste(x.resize((w, h), Image.LANCZOS), (k % col * w, k // col * h))
    import numpy as np
    for i, x in zip(cuadros, im):   # en palabras, para quien no puede ver imágenes
        g = np.asarray(x.convert("L").reduce(4), np.float32); y, z = np.unravel_index(np.argmax(g), g.shape); m = g.mean()
        print(f"cuadro {i}: luz media {m:.0f} de 255 ({'muy oscuro' if m < 10 else 'demasiado claro' if m > 130 else 'bien'}), quemado {(g > 250).mean() * 100:.1f} %, lo más claro {('arriba', 'al centro', 'abajo')[int(y * 3 // g.shape[0])]} {('a la izquierda', 'en medio', 'a la derecha')[int(z * 3 // g.shape[1])]}")
    o.save(c / "pruebas" / "lamina.png"); print("mira", c / "pruebas" / "lamina.png")


def _en_grupo(proceso=None) -> bool:
    """¿Está dentro de un grupo de Windows (job), que al cerrarse mata a todos los suyos?"""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32"); k.GetCurrentProcess.restype = wintypes.HANDLE; si = wintypes.BOOL()
    k.IsProcessInJob.argtypes = [wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL)]
    return bool(k.IsProcessInJob(int(proceso._handle) if proceso else k.GetCurrentProcess(), None, ctypes.byref(si)) and si.value)


def _por_windows(orden, c: Path) -> int | None:
    """Le pide a Windows (WMI) que lo arranque él: nace fuera de cualquier grupo. No hereda el entorno: va en un archivo."""
    (c / "entorno.json").write_text(json.dumps({k: os.environ[k] for k in ("PATH", "CINE_SEGURO", "NEUTRON_FFMPEG", "NEUTRON_HVE", "PYTHONIOENCODING") if k in os.environ}), encoding="utf-8")
    ps = ("$i = New-CimInstance -ClassName Win32_ProcessStartup -ClientOnly -Property @{ShowWindow=[uint16]0}; "
          "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=$env:CINE_ORDEN; CurrentDirectory=$env:CINE_DIR; ProcessStartupInformation=$i}; $r.ProcessId")
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60,
                       creationflags=subprocess.CREATE_NO_WINDOW, env={**os.environ, "CINE_ORDEN": subprocess.list2cmdline(orden), "CINE_DIR": str(c)})
    return int(r.stdout) if r.stdout.strip().isdigit() else None


def soltar(a):
    """Se relanza como proceso suelto y termina: así el render sigue aunque se cierre quien lo pidió (medido el 2026-12-23:
    OpenCode mata su árbol de procesos y los clientes MCP de Python, su grupo entero). Deja su número en pid.txt."""
    c = Path(a[1]).resolve(); orden = [sys.executable, str(AQUI / "cine.py")]; pid = None
    (c / "registro.txt").write_text("", encoding="utf-8")
    kw = dict(cwd=str(c), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); f = 0
    if os.name == "nt":
        f = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        if _en_grupo():
            try: pid = _por_windows([*orden, "suelto", *a], c)
            except (OSError, ValueError, subprocess.SubprocessError): pid = None
    if not pid:
        try: pid = subprocess.Popen([*orden, "suelto", *a], creationflags=f | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0), **kw).pid
        except OSError: pid = subprocess.Popen([*orden, "suelto", *a], creationflags=f, **kw).pid
    (c / "pid.txt").write_text(str(pid))


def suelto(a):
    """Lo que corre ya desprendido: recupera el entorno y escribe en registro.txt (también lo que digan sus hijos)."""
    c = Path(a[1]).resolve(); e = c / "entorno.json"
    if e.is_file(): os.environ.update(json.loads(e.read_text(encoding="utf-8"))); e.unlink()
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    r = os.open(c / "registro.txt", os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    os.dup2(r, 1); os.dup2(r, 2); sys.stdout = open(1, "w", encoding="utf-8", buffering=1, closefd=False); sys.stderr = open(2, "w", encoding="utf-8", buffering=1, closefd=False)
    main(a)


def main(a):
    if a[:1] == ["soltar"]: soltar(a[1:]); return
    if a[:1] == ["suelto"]: suelto(a[1:]); return
    if len(a) < 2: sys.exit(__doc__)
    orden, c = a[0], Path(a[1]).resolve(); os.environ["CINE_CARPETA"] = str(c); sys.path.insert(0, str(AQUI)); sys.stdout.reconfigure(encoding="utf-8")
    if orden == "nuevo":
        if c.exists() and any(c.iterdir()): sys.exit(f"{c} ya tiene archivos; elige una carpeta nueva.")
        shutil.copytree(AQUI / ("ejemplo" if "codigo" in a[2:] else "ejemplo-ficha"), c, dirs_exist_ok=True); print("Listo. Edita pelicula.json en", c); return
    peli = json.loads((c / "pelicula.json").read_text(encoding="utf-8")); mal = validar(peli, c)
    if os.environ.get("CINE_SEGURO") and not all("escena" in p for p in peli.get("planos", {}).values()): mal.append("modo seguro: todos los planos van por ficha («escena»), sin código")
    if mal: sys.exit("pelicula.json:\n- " + "\n- ".join(mal))
    total = round(max(p["hasta"] for p in peli["planos"].values()) * peli["fps"])
    if orden == "validar": print(f"bien: {total} cuadros")
    elif orden == "tallar": tallar(c)
    elif orden == "probar":
        ts = a[2] if len(a) > 2 else sys.exit("di qué instantes: 1,2.5,4"); i = sorted({min(total - 1, round(float(t) * peli["fps"])) for t in ts.split(",")})
        shutil.rmtree(c / "pruebas", ignore_errors=True); tallar(c); render(c, "--t", ts, "--salida", "pruebas/crudo"); acabar(c, i, "pruebas/crudo", "pruebas/cuadros"); lamina(c, i)
    elif orden == "todo":
        al_dia(c, peli); tallar(c); render(c); acabar(c, range(total)); revisar(c, total) and entregar(c, peli)
    elif orden == "acabar": shutil.rmtree(c / "cuadros", ignore_errors=True); acabar(c, range(total)); revisar(c, total) and entregar(c, peli)
    elif orden == "revisar": revisar(c, total)
    elif orden == "entregar": entregar(c, peli)
    else: sys.exit(__doc__)


if __name__ == "__main__": main(sys.argv[1:])
