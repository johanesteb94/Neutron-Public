"""Cine 3D sin Claude: una IA cualquiera llena una FICHA (datos, no código) y Neutron la revisa y la renderiza.

El kit es plantillas/cine3d (motor HVE en la tarjeta de video). Aquí solo se aceptan fichas: `CINE_SEGURO=1` hace que el
kit rechace escenas.mjs y piezas.py, que son código y correrían fuera de la jaula. El modelo nunca elige ejecutables,
rutas ni argumentos: el comando es fijo, la película se nombra (no se da una carpeta) y vive en datos/cine3d/<nombre>.
El proceso hijo no recibe llaves ni contraseñas. Un solo render a la vez: la tarjeta no da para dos."""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

import psutil

from . import ffmpeg, modelos, procesos
from .config import CONFIG, RAIZ

KIT = RAIZ / "plantillas" / "cine3d"
MB_POR_CUADRO = 19          # medido a 1080×1920: 16,6 MB en crudo + 2,7 MB en PNG
SEG_POR_CUADRO = 4.6        # medido en la RTX 3050, con el acabado
MEDIOS = {".png": b"\x89PNG", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".wav": b"RIFF", ".mp3": None, ".m4a": None}
_CANDADO = threading.Lock()


def _kit(nombre: str):
    spec = importlib.util.spec_from_file_location("cine3d_kit_" + nombre, KIT / f"{nombre}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def base() -> Path:
    return RAIZ / "datos" / "cine3d"


def carpeta(nombre: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,49}", nombre or ""):
        raise ValueError("nombre: minúsculas, números y guiones, como «farol-taller»")
    return base() / nombre


def errores(peli, c: Path | None = None) -> list[str]:
    """Todo lo que impide renderizar esta ficha, en palabras. Viene de una IA: nada se da por bueno."""
    if not isinstance(peli, dict):
        return ["la ficha tiene que ser un objeto JSON"]
    e = []
    sobra = set(peli) - {"fps", "ancho", "alto", "audio", "planos", "textos", "titulo"}
    if sobra:
        e.append(f"no conozco {', '.join(sorted(sobra))}")
    for x in ("ancho", "alto"):
        v = peli.get(x, 1080)
        if isinstance(v, bool) or not isinstance(v, int) or not 240 <= v <= 1920:
            e.append(f"{x}: un entero de 240 a 1920")
    planos = peli.get("planos")
    if not isinstance(planos, dict) or not 1 <= len(planos) <= 12:
        return e + ["planos: un objeto con 1 a 12 planos"]
    for n, p in planos.items():
        if not isinstance(p, dict) or not isinstance(p.get("escena"), dict):
            e.append(f"plano «{n}»: le falta «escena»")
            continue
        s = p.get("spp", 8)
        if isinstance(s, bool) or not isinstance(s, int) or not 1 <= s <= 32:
            e.append(f"plano «{n}»: spp es un entero de 1 a 32 (8 basta)")
        x = p.get("exposicion", 1.3)
        if isinstance(x, bool) or not isinstance(x, (int, float)) or not .2 <= x <= 4:
            e.append(f"plano «{n}»: exposicion va de 0.2 a 4")
    textos = peli.get("textos", [])
    if not isinstance(textos, list) or len(textos) > 40 or not all(
            isinstance(q, dict) and isinstance(q.get("lineas"), list) and len(q["lineas"]) <= 4
            and all(isinstance(x, str) and len(x) <= 60 for x in q["lineas"]) for q in textos):
        e.append("textos: una lista; cada uno con «lineas» (máximo 4, de 60 letras)")
    if e:
        return e
    try:
        return _kit("cine").validar(peli, c)
    except (TypeError, ValueError, AttributeError, KeyError) as err:
        return [f"hay un valor del tipo equivocado ({err})"]


def total_cuadros(peli: dict) -> int:
    return round(max(p["hasta"] for p in peli["planos"].values()) * peli["fps"])


def _cuenta(peli: dict) -> tuple[float, float]:
    """(minutos, GB) aproximados."""
    escala = peli.get("ancho", 1080) * peli.get("alto", 1920) / (1080 * 1920)
    n = sum((p["hasta"] - p["desde"]) * peli["fps"] * escala for p in peli["planos"].values())
    return n * SEG_POR_CUADRO / 60, n * MB_POR_CUADRO / 1000


def leer(nombre: str) -> dict:
    f = carpeta(nombre) / "pelicula.json"
    if not f.is_file():
        raise ValueError(f"no hay ninguna película «{nombre}»; hay: {', '.join(listar()) or 'ninguna'}")
    return json.loads(f.read_text(encoding="utf-8"))


def listar() -> list[str]:
    return sorted(f.parent.name for f in base().glob("*/pelicula.json")) if base().is_dir() else []


def guardar(nombre: str, peli, exigente: bool = False) -> dict:
    """Guarda la ficha si está bien. La anterior queda en pelicula.anterior.json. `exigente` (cuando la llena un modelo)
    también rechaza lo que se vería mal: la cámara encima de una figura, un hueco negro, dos textos encimados."""
    c = carpeta(nombre)
    if isinstance(peli, str):
        peli = _json(peli)
    mal = errores(peli, c)
    avisos = [] if mal else _kit("ficha").avisos(peli)
    if mal or (exigente and avisos):
        return {"ok": False, "errores": mal or avisos}
    if (corre := en_curso()) and corre["nombre"] == nombre:
        return {"ok": False, "errores": ["se está renderizando ahora; espera o detenla antes de cambiarla"]}
    c.mkdir(parents=True, exist_ok=True)
    f = c / "pelicula.json"
    if f.is_file():
        shutil.copyfile(f, c / "pelicula.anterior.json")
    f.write_text(json.dumps(peli, ensure_ascii=False, indent=1), encoding="utf-8")
    minutos, gb = _cuenta(peli)
    return {"ok": True, "carpeta": str(c), "cuadros": total_cuadros(peli), "minutos": round(minutos), "gb": round(gb, 1),
            "avisos": avisos}


def agregar_medio(nombre: str, archivo) -> str:
    """Copia una captura o un audio a la carpeta de la película y devuelve el nombre para la ficha."""
    a = Path(archivo)
    ext = a.suffix.lower()
    if ext not in MEDIOS or not a.is_file():
        raise ValueError("el archivo tiene que existir y ser .png, .jpg, .wav, .mp3 o .m4a")
    if a.stat().st_size > 200_000_000:
        raise ValueError("el archivo pesa más de 200 MB")
    with a.open("rb") as f:
        cabeza = f.read(12)
    vale = (cabeza[:3] == b"ID3" or cabeza[:1] == b"\xff") if ext == ".mp3" else cabeza[4:8] == b"ftyp" if ext == ".m4a" \
        else cabeza.startswith(MEDIOS[ext])
    if not vale:
        raise ValueError(f"por dentro no es un {ext}")
    c = carpeta(nombre)
    c.mkdir(parents=True, exist_ok=True)
    limpio = re.sub(r"[^A-Za-z0-9_-]+", "-", a.stem).strip("-")[:60] or "medio"
    if a.resolve() != (c / (limpio + ext)).resolve():
        shutil.copyfile(a, c / (limpio + ext))
    return limpio + ext


# ---------- que un modelo llene la ficha ----------

CON_GENTE = {"desde": 7, "hasta": 15, "entra": 1.3, "sale": 1.2, "exposicion": 1.45, "escena": {"decorado": "pueblo", "piezas": [
    {"pieza": "mujer", "en": [-1.0, 0, -0.9], "giro": [0, 55, 0]}, {"pieza": "hombre", "en": [1.05, 0, -1.1], "giro": [0, -50, 0]},
    {"pieza": "nino", "en": [0.75, 0, 0.3], "giro": [0, -120, 0]}]}}


def guia() -> str:
    """Lo que necesita saber cualquier IA para llenar una ficha, armado desde el kit (no se desactualiza)."""
    f = _kit("ficha")
    ejemplo = json.loads((KIT / "ejemplo-ficha" / "pelicula.json").read_text(encoding="utf-8"))
    decorados = "\n".join(f"- {n}: {d['para']}. Ya trae: {', '.join(dict.fromkeys(p['pieza'] for p in d['piezas']))}."
                          for n, d in f.DECORADOS.items())
    return f"""Una película es UN objeto JSON: solo datos, sin código ni comentarios.
Campos: "fps": 24, "ancho": 1080, "alto": 1920, "planos": {{nombre: plano}}, "textos": [...], y "audio" solo si existe el archivo.
plano = {{"desde", "hasta" (segundos), "entra", "sale" (fundidos, 1 a 1.6), "exposicion" (1.3 a 1.8), "escena"}}. Cada plano empieza ~1.2 s
ANTES de que acabe el anterior, sin huecos. Lo normal: 2 a 4 planos de 5 a 10 s.
texto = {{"lineas": ["MÁXIMO", "DOS LÍNEAS CORTAS"], "tipo": "titulo"|"nombre"|"frase", "tono": "claro"|"oro"|"frio", "y": 0.10 a 0.25, "desde", "hasta"}}.
Cada texto dura al menos 3 s y dos textos a la vez no comparten "y". Cada texto es una frase con sentido completo;
el último dice el mensaje entero. No uses el mismo decorado en dos planos seguidos. "nombre" es enorme: una o dos palabras, una sola vez.
escena = {{"decorado", "piezas": [...], "luces": [...], "camara": {{...}}, "quitar": [piezas del decorado que sobran], "cielo", "acabado"}}.
La luz va DENTRO de una pieza o en "luces"; no es una pieza. Lo que pongas se SUMA al decorado. NO pongas "camara" ni "luces":
el decorado ya las trae bien puestas (solo en «taller» conviene mover la cámara). No repitas piezas que el decorado ya trae.
Decorados:
{decorados}
pieza = {{"pieza", "en": [x, y, z], "giro": [grados x, y, z], "escala", "material": {'|'.join(f.MATERIALES)}, "luz", "imagen"}}.
Piezas: {', '.join(f.PIEZAS)}.
Metros; Y es arriba; la cámara mira hacia -Z; las figuras miden 1.8 y miran a +Z (hacia la cámara). "celular" admite "imagen": "app.png".
Un valor que cambia durante el plano se escribe {{"de": x, "a": y, "entre": [0, 1]}} ("entre" es la fracción del plano).
Cielos: {', '.join(f.CIELOS)}. Colores de luz: {', '.join(f.COLORES)}.
Estilo: casi oscuro, UNA luz cálida protagonista, movimientos lentos, pocas piezas, el protagonista al centro y aire arriba para el texto.
Ejemplo de un plano con gente (observa que no toca la cámara):
{json.dumps(CON_GENTE, ensure_ascii=False, separators=(',', ':'))}
Ejemplo completo, con objetos sobre una mesa:
{json.dumps(ejemplo, ensure_ascii=False, separators=(',', ':'))}"""


def _json(texto: str):
    """El primer objeto JSON de una respuesta, aunque venga con explicación o entre ```."""
    i = texto.find("{")
    if i < 0:
        raise ValueError("la respuesta no trae un objeto JSON")
    try:
        return json.JSONDecoder().raw_decode(texto[i:])[0]
    except json.JSONDecodeError as e:
        raise ValueError(f"el JSON está mal escrito: {e}") from None


def planear(nombre: str, idea: str, motor: str = "nvidia", modelo: str = "", intentos: int = 4, preguntar=None,
            partida: dict | None = None) -> dict:
    """Un modelo por API (nvidia) o local (ollama) llena la ficha; si se equivoca, se le devuelven los errores.
    Con `partida` (la ficha de ahora), `idea` es lo que hay que cambiarle."""
    c = carpeta(nombre)
    if motor not in ("nvidia", "ollama"):
        raise ValueError("motor: nvidia (por API) u ollama (en este equipo)")
    if not (idea or "").strip():
        raise ValueError("falta la idea del video")
    if preguntar is None:
        def preguntar(p):
            return (modelos.nvidia_chat(p, modelo, pensar=False) if motor == "nvidia"
                    else modelos.ollama_chat(p, modelo, formato_json=True, tiempo_max=900))
    medios = sorted(f.name for f in c.glob("*") if f.suffix.lower() in MEDIOS) if c.is_dir() else []
    pedido = (f"{guia()}\n\nArchivos disponibles en la película: {', '.join(medios) or 'ninguno (no uses imagen ni audio)'}.\n"
              f"Haz la película de esta idea, con sus propios planos y textos en español (no copies los del ejemplo):\n{idea.strip()}\n"
              "Responde SOLO el objeto JSON.")
    if partida:
        pedido = (f"{guia()}\n\nArchivos disponibles en la película: {', '.join(medios) or 'ninguno (no uses imagen ni audio)'}.\n"
                  f"Esta es la película de ahora:\n{json.dumps(partida, ensure_ascii=False)}\n\nCámbiale SOLO esto y deja lo demás "
                  f"igual:\n{idea.strip()}\nResponde SOLO el objeto JSON completo.")
    p, mal = pedido, []
    for k in range(1, intentos + 1):
        texto = preguntar(p)
        try:
            peli = _json(texto)
            if isinstance(peli, dict):
                peli.setdefault("titulo", (partida or {}).get("titulo") or idea.strip()[:80])
            arreglos = _kit("ficha").arreglar(peli)
            r = guardar(nombre, peli, exigente=True)
        except ValueError as e:
            r = {"ok": False, "errores": [str(e)]}
        if r["ok"]:
            return {**r, "intentos": k, "arreglos": arreglos}
        mal = r["errores"]
        p = (f"{pedido}\n\nTu respuesta anterior fue:\n{texto[:9000]}\n\nNo sirve por esto:\n- " + "\n- ".join(mal[:15])
             + "\nCorrige eso y responde otra vez el objeto JSON COMPLETO.")
    return {"ok": False, "errores": mal, "intentos": intentos}


# ---------- renderizar ----------

def en_curso() -> dict | None:
    """El render que está corriendo ahora, lo haya lanzado este proceso u otro de Neutron."""
    try:
        d = json.loads((base() / "en-curso.json").read_text(encoding="utf-8"))
        p = psutil.Process(d["pid"])
        if abs(p.create_time() - d["creado"]) < 1 and p.status() != psutil.STATUS_ZOMBIE:
            return d
    except (OSError, ValueError, KeyError, TypeError, psutil.Error):
        pass
    return None


def _entorno() -> dict:
    """El entorno del hijo, sin llaves ni contraseñas: el render no las necesita."""
    secreto = re.compile(r"KEY|TOKEN|SECRET|PASS|CLAVE|CREDENTIAL|DATABASE_URL", re.I)
    e = {k: v for k, v in os.environ.items() if not secreto.search(k)}
    e.update(CINE_SEGURO="1", PYTHONIOENCODING="utf-8")
    ff = ffmpeg.ruta()
    if ff:
        e["NEUTRON_FFMPEG"] = str(ff)
    return e


def lanzar(nombre: str, orden: str, instantes: str = "", lanzador=procesos.correr) -> dict:
    """Arranca «probar» o «todo» en segundo plano. Se sigue con estado()."""
    c, peli = carpeta(nombre), leer(nombre)
    if orden not in ("probar", "todo"):
        raise ValueError("orden: probar o todo")
    mal = errores(peli, c)
    if mal:
        raise ValueError("la ficha tiene errores: " + "; ".join(mal[:8]))
    fin = total_cuadros(peli) / peli["fps"]
    if orden == "probar":
        ts = [t.strip() for t in instantes.split(",") if t.strip()] or \
             [str(round((p["desde"] + p["hasta"]) / 2, 1)) for p in peli["planos"].values()][:6]
        if len(ts) > 8 or not all(re.fullmatch(r"\d{1,3}(\.\d{1,2})?", t) and float(t) <= fin for t in ts):
            raise ValueError(f"instantes: hasta 8 números entre 0 y {fin:g}, como 1,3.5,6")
    uv = shutil.which("uv")
    if not uv:
        raise ValueError("falta uv en este equipo (lo instala la música o la voz local)")
    minutos, gb = _cuenta(peli)
    libre = shutil.disk_usage(c).free / 1e9
    if orden == "todo" and libre < gb + 5:
        raise ValueError(f"hacen falta {gb + 5:.0f} GB libres y hay {libre:.0f}; limpia otra película o acorta esta")
    argv = [uv, "run", str(KIT / "cine.py"), "soltar", orden, str(c)] + ([",".join(ts)] if orden == "probar" else [])
    with _CANDADO:
        if corre := en_curso():
            raise ValueError(f"ya se está haciendo «{corre['nombre']}»; la tarjeta no da para dos a la vez")
        (c / "pid.txt").unlink(missing_ok=True)
        # «soltar» se relanza huérfano y acaba enseguida (la primera vez, uv descarga antes sus librerías)
        r = lanzador(argv, cwd=str(c), env=_entorno(), stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
        try:
            pid = int((c / "pid.txt").read_text())
            creado = psutil.Process(pid).create_time()
        except (OSError, ValueError, psutil.Error):
            detalle = (r.stderr or b"").decode("utf-8", "replace")[-400:]
            raise ValueError(f"no arrancó: {detalle or 'mira registro.txt en ' + str(c)}") from None
        (base() / "en-curso.json").write_text(json.dumps(
            {"nombre": nombre, "orden": orden, "pid": pid, "creado": creado}), encoding="utf-8")
    return {"nombre": nombre, "orden": orden, "minutos": round(minutos) if orden == "todo" else len(ts) + 1}


def detener() -> str | None:
    """Detiene el render en curso (solo el que lanzó Neutron). Lo hecho queda: al volver a pedirlo sigue."""
    d = en_curso()
    if not d:
        return None
    try:
        p = psutil.Process(d["pid"])
        for x in [*p.children(recursive=True), p]:
            try:
                x.kill()
            except psutil.Error:
                pass
    except psutil.Error:
        pass
    (base() / "en-curso.json").unlink(missing_ok=True)
    return d["nombre"]


def estado(nombre: str, espera: float = 0) -> dict:
    """Cómo va. Con `espera`, aguarda hasta esos segundos a que termine lo que corre (para que nadie pregunte sin parar)."""
    c, peli = carpeta(nombre), leer(nombre)
    tope = time.monotonic() + espera
    while time.monotonic() < tope and (x := en_curso()) and x["nombre"] == nombre:
        time.sleep(1)
    corre = en_curso()
    corre = corre if corre and corre["nombre"] == nombre else None
    reg = c / "registro.txt"
    lineas = reg.read_text(encoding="utf-8", errors="replace").strip().splitlines() if reg.is_file() else []
    minutos, gb = _cuenta(peli)
    lamina = c / "pruebas" / "lamina.png"
    vale = _fecha(lamina) >= _fecha(c / "pelicula.json") > 0     # la prueba de una ficha anterior engaña: no se muestra
    return {"corriendo": corre["orden"] if corre else "", "cuadros": total_cuadros(peli), "minutos": round(minutos), "gb": round(gb, 1),
            "hechos": len(list((c / "crudo").glob("*/*.json"))),
            "render_total": sum(round(p["hasta"] * peli["fps"]) - round(p["desde"] * peli["fps"]) for p in peli["planos"].values()),
            "lamina_fecha": _fecha(lamina) if vale else 0,
            "ocupa_gb": round(sum(f.stat().st_size for x in ("crudo", "cuadros") for f in (c / x).rglob("*") if f.is_file()) / 1e9, 1), "ultimas": lineas[-10:], "carpeta": str(c),
            "lamina": str(lamina) if vale else "",
            "videos": [str(v) for v in sorted((c / "videos").glob("*.mp4"))]}


def _fecha(f: Path) -> int:
    return int(f.stat().st_mtime) if f.is_file() else 0


def al_dia(nombre: str) -> bool:
    """¿El video terminado es de la ficha de ahora? (Si se cambió después, hay que volver a hacerlo.)"""
    c = carpeta(nombre)
    corre = en_curso()
    return _fecha(c / "videos" / "video.mp4") > _fecha(c / "pelicula.json") and not (corre and corre["nombre"] == nombre)


def faltantes() -> list[str]:
    """Qué le falta a este equipo para hacer cine 3D, en palabras. No ejecuta nada."""
    from . import video_local
    m = video_local.motor()
    return [x for x, hay in (("el motor de video HVE", m["instalado"]), ("Node", m["node"]), ("FFmpeg", m["ffmpeg"]),
                             ("uv", shutil.which("uv"))) if not hay]


def al_estudio(nombre: str) -> str:
    """Copia el video terminado al Estudio del panel (con su ficha) y dice dónde quedó. Nunca pisa otro distinto."""
    v = carpeta(nombre) / "videos" / "video.mp4"
    if not v.is_file() or ((corre := en_curso()) and corre["nombre"] == nombre):
        raise ValueError("todavía no hay un video terminado")
    d = RAIZ / "datos" / "estudio"
    d.mkdir(parents=True, exist_ok=True)
    destino = d / f"cine3d-{nombre}-{time.strftime('%Y%m%d-%H%M%S', time.localtime(v.stat().st_mtime))}.mp4"
    if not destino.exists():
        shutil.copyfile(v, destino)
        destino.with_name(destino.name + ".json").write_text(json.dumps(
            {"titulo": str(leer(nombre).get("titulo") or nombre)[:120], "descripcion": "Video en 3D hecho en este equipo",
             "creado": time.strftime("%Y-%m-%d"), "herramienta": "cine_3d"}, ensure_ascii=False), encoding="utf-8")
    return str(destino)


def limpiar(nombre: str) -> float:
    """Borra los cuadros intermedios de una película YA terminada; deja la ficha, los medios y los videos. Devuelve GB."""
    c = carpeta(nombre)
    if not (c / "videos" / "video-original.mp4").is_file():
        raise ValueError("esa película no tiene el video terminado: no borro nada")
    if (corre := en_curso()) and corre["nombre"] == nombre:
        raise ValueError("se está renderizando ahora")
    antes = 0
    for x in ("crudo", "cuadros", "pruebas"):
        antes += sum(f.stat().st_size for f in (c / x).rglob("*") if f.is_file())
        shutil.rmtree(c / x, ignore_errors=True)
    return round(antes / 1e9, 1)


def motor_para(privacidad_ok: bool) -> str:
    """NVIDIA si el proyecto deja salir a la nube y hay llave; si no, Ollama en este equipo."""
    return "nvidia" if privacidad_ok and os.environ.get("NVIDIA_API_KEY") and CONFIG.get("nvidia") else "ollama"
