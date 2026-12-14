"""Skills a demanda para las tareas de OpenCode (el dueño, 2026-11-23: «skills que se activen según la necesidad»).

A OpenCode se le apagan las skills de Claude (OPENCODE_DISABLE_CLAUDE_CODE_SKILLS): cargarlas todas en cada turno era
caro (una obra gastó 5,5 M tokens). Aquí se eligen SOLO las que pide la tarea, sin modelo grande:
- si el encargo nombra una skill («video-por-codigo», «skill diseno»), entra;
- si no, se compara el encargo con la descripción de cada skill con los embeddings locales (embeddinggemma, el mismo
  de semantica.py) y entran como mucho `maximo`, con un umbral RELATIVO (DeepSeek, 2026-11-23: un umbral fijo sobre
  descripciones cortas falla con encargos ambiguos): por encima del mínimo y claramente por encima del promedio.
Las elegidas se copian a <copia de trabajo>/.neutron/skills/<nombre>/ (git lo ignora) y el encargo lleva solo un índice
corto: el ejecutor lee la skill completa únicamente si la necesita. Si Ollama no responde, solo entran las nombradas.

PAQUETES (2026-12-03, el dueño: «un video: video, video por código y diseño, nada más; programar: código y código
seguro»): según el TIPO de trabajo viaja un paquete completo, sin contar en `maximo` (un router sin sus especializadas
no sirve). El paquete se pide en el encargo («PAQUETE DE SKILLS: video», o el parámetro `paquete` de encolar_tarea y
opencode_ejecutar) o se reconoce por palabras del encargo; si no se reconoce ninguno, va `codigo` (desarrollo-seguro)
y el parecido por embeddings completa como antes. `skills_tarea.paquetes` en la config los cambia o agrega.
"""

import json
import re
import shutil
from pathlib import Path

from . import modelos
from .config import CONFIG, DATOS, RAIZ

CARPETA = RAIZ / "skill"
CACHE = DATOS / "vectores" / "skills.json"
# Las que sirven a quien ESCRIBE código. Las demás usan herramientas MCP que dentro de una tarea no existen
# (neutron, leer-repos, investigar-mercados, ias-web) o son de Claude (preparar-encargo, codex).
CANDIDATAS = ("diseno", "frontend-design", "ui-ux-pro-max", "video-por-codigo", "desarrollo-seguro",
              "direccion-de-arte", "estilos-visuales", "control-visual", "video", "contar-historias",
              "documentar-para-usuarios")
# Paquetes por tipo de trabajo: (skills que viajan juntas, palabras que lo reconocen en el encargo).
PAQUETES = {
    "video": (("video", "contar-historias", "direccion-de-arte", "estilos-visuales", "video-por-codigo",
               "control-visual", "diseno"),
              r"\bvideos?\b|animaci[oó]n|animad[oa]|\bgif\b|\bloop\b|neutronseek|\bhve\b"),
    "interfaz": (("diseno", "frontend-design", "ui-ux-pro-max", "densidad-y-profundidad", "desarrollo-seguro"),
                 r"\binterfaz|\bp[aá]gina|\bpantalla|\bboceto|\bpanel\b|\bhtml\b|\bcss\b|\bbot[oó]n|"
                 r"\bformulario|\bdise[nñ]o\b|\bmockup"),
    "documentos": (("documentar-para-usuarios",),
                   r"\bmanual\b|\btutorial|gu[ií]a (de|para) (usuario|uso|primeros)|preguntas frecuentes|"
                   r"notas de (la )?versi[oó]n|\bleeme\b|\breadme\b"),
    # Android (2026-12-08): el router y lo de casi siempre; las demás especializadas las nombra el router.
    "android": (("android", "android-dev", "compose", "mobile-android-design", "edge-to-edge", "testing-setup",
                 "desarrollo-seguro"),
                r"\bandroid\b|\bapk\b|\bkotlin\b|jetpack compose"),
    # Comunicaciones (2026-12-13): textos, campañas y redes; las demás especializadas las nombra el router.
    "comunicaciones": (("comunicaciones", "product-marketing", "copywriting", "copy-editing", "humanizer",
                        "content-calendar"),
                       r"\bcomunicado|\bcampa[nñ]a|\bboletin|\bbolet[ií]n|\bnewsletter|\bpublicaci[oó]n(es)? (en|para) "
                       r"redes|\bredes sociales|\binstagram|\blinkedin|\btiktok|\bcopy\b|\bcaption|\bcalendario de "
                       r"(contenidos|publicaciones)"),
    "codigo": (("desarrollo-seguro",), ""),  # el de siempre si no se reconoce otro
}
# Orden al reconocer por palabras: el más específico primero (un video también trae «html»).
ORDEN_PAQUETES = ("video", "android", "comunicaciones", "documentos", "interfaz")
# Las que van juntas (2026-11-23, el dueño: «se deben activar a demanda, genérica o con estilo especial o propio»): un video
# sin dirección de arte ni control visual salió «genérico y fuera de límites». Las acompañantes no cuentan en `maximo`.
ACOMPANAN = {"video-por-codigo": ("direccion-de-arte", "control-visual"),
             "estilos-visuales": ("direccion-de-arte",),
             "direccion-de-arte": ("estilos-visuales",)}
ESTILOS = CARPETA / "estilos-visuales" / "estilos"
MAXIMO = 2
MINIMO = 0.35        # similitud coseno mínima
SOBRE_PROMEDIO = 0.05  # y al menos esto por encima del promedio de las candidatas


def _conf() -> dict:
    return CONFIG.get("skills_tarea") or {}


def catalogo(carpeta: Path | None = None) -> list[dict]:
    """Las skills candidatas que existen: nombre, descripción (del frontmatter) y carpeta."""
    carpeta = carpeta or CARPETA
    salida = []
    for nombre in _conf().get("candidatas", CANDIDATAS):
        archivo = carpeta / nombre / "SKILL.md"
        try:
            texto = archivo.read_text(encoding="utf-8")
        except OSError:
            continue
        m = re.search(r"^description:\s*(.+)$", texto, re.M)
        salida.append({"nombre": nombre, "descripcion": (m.group(1).strip() if m else "")[:600],
                       "carpeta": archivo.parent})
    return salida


def paquetes() -> dict[str, tuple[str, ...]]:
    """{nombre: skills} con lo de la config encima de lo de fábrica."""
    salida = {n: tuple(v[0]) for n, v in PAQUETES.items()}
    for n, v in (_conf().get("paquetes") or {}).items():
        salida[str(n)] = tuple(v.get("skills", ()) if isinstance(v, dict) else v)
    return salida


def paquete_pedido(texto: str) -> tuple[str, str]:
    """(paquete, motivo): el que nombra el encargo («PAQUETE DE SKILLS: video»), el que se reconoce por sus palabras
    o ("codigo", ...) si no hay otro. ("", ...) si el encargo dice «paquete: ninguno»."""
    disponibles = paquetes()
    m = re.search(r"paquete(?: de skills)?\s*:\s*([\w-]+)", texto, re.I)
    if m:
        nombre = m.group(1).lower().replace("ó", "o")
        if nombre in ("ninguno", "nada"):
            return "", "el encargo pide ninguno"
        if nombre in disponibles:
            return nombre, "lo pide el encargo"
    palabras = {**{n: v[1] for n, v in PAQUETES.items()},
                **{str(n): v.get("palabras", "") for n, v in (_conf().get("paquetes") or {}).items()
                   if isinstance(v, dict)}}
    for nombre in [*ORDEN_PAQUETES, *[n for n in palabras if n not in ORDEN_PAQUETES]]:
        patron = palabras.get(nombre)
        if patron and nombre in disponibles and re.search(patron, texto, re.I):
            return nombre, "por las palabras del encargo"
    return ("codigo", "trabajo de código") if "codigo" in disponibles else ("", "")


def _nombradas(texto: str, skills: list[dict]) -> list[str]:
    bajo = texto.lower().replace("ñ", "n")
    return [s["nombre"] for s in skills
            if re.search(r"(?<![\w-])" + re.escape(s["nombre"].lower()) + r"(?![\w-])", bajo)]


def estilos_disponibles(carpeta: Path | None = None) -> list[str]:
    """Los estilos del catálogo (estilos-visuales/estilos/<nombre>.md; la _plantilla no cuenta)."""
    carpeta = carpeta or ESTILOS
    try:
        return sorted(a.stem for a in carpeta.glob("*.md") if not a.stem.startswith("_"))
    except OSError:
        return []


def estilo_pedido(texto: str, estilos: list[str] | None = None) -> str:
    """El estilo que nombra el encargo («estilo: plano-tecnico», «en plano técnico»), «propio» o ""."""
    estilos = estilos_disponibles() if estilos is None else estilos
    bajo = texto.lower()
    for a, b in (("á", "a"), ("é", "e"), ("í", "i"), ("ó", "o"), ("ú", "u"), ("ñ", "n")):
        bajo = bajo.replace(a, b)
    for nombre in estilos:
        patron = re.escape(nombre).replace(r"\-", r"[-\s]")
        if re.search(r"(?<![\w-])" + patron + r"(?![\w-])", bajo):
            return nombre
    if re.search(r"estilo\s+propio|estilo:\s*propio", bajo):
        return "propio"
    return ""


def _coseno(a, b) -> float:
    num = sum(x * y for x, y in zip(a, b))
    den = (sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5)
    return num / den if den else 0.0


def _vectores_skills(skills: list[dict], modelo: str, vectores) -> list:
    """Los vectores de las descripciones, guardados por texto (cambian solo si cambia la descripción)."""
    try:
        guardado = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        guardado = {}
    clave = lambda s: f"{modelo}|{s['descripcion']}"
    faltan = [s for s in skills if clave(s) not in guardado]
    if faltan:
        for s, v in zip(faltan, vectores([s["descripcion"] for s in faltan], modelo)):
            guardado[clave(s)] = v
        try:
            CACHE.parent.mkdir(parents=True, exist_ok=True)
            CACHE.write_text(json.dumps(guardado), encoding="utf-8")
        except OSError:
            pass
    return [guardado[clave(s)] for s in skills]


def _vectores_ollama(textos: list[str], modelo: str) -> list:
    return modelos.ollama_vectores(textos, modelo=modelo, tiempo_max=20)


def elegir(texto: str, skills: list[dict] | None = None, vectores=None) -> list[dict]:
    """[{nombre, motivo, puntaje}] de las skills que pide la tarea: su paquete completo, las nombradas y, si el
    paquete es el de código, las que más se parezcan (como mucho `maximo` sin contar el paquete)."""
    skills = catalogo() if skills is None else skills
    if not skills or not texto.strip():
        return []
    maximo = int(_conf().get("maximo", MAXIMO))
    disponibles = {s["nombre"] for s in skills}
    paquete, motivo = paquete_pedido(texto)
    elegidas = [{"nombre": n, "motivo": f"paquete {paquete} ({motivo})", "puntaje": 1.0}
                for n in paquetes().get(paquete, ()) if n in disponibles]
    # Las que nombra el encargo entran todas: quien lo escribió ya decidió.
    elegidas += [{"nombre": n, "motivo": "la nombra el encargo", "puntaje": 1.0} for n in _nombradas(texto, skills)
                 if n not in {e["nombre"] for e in elegidas}]
    del_paquete = len([e for e in elegidas if e["motivo"].startswith("paquete ")])
    maximo += del_paquete
    if estilo_pedido(texto) and "estilos-visuales" in disponibles and             "estilos-visuales" not in {e["nombre"] for e in elegidas}:
        elegidas.append({"nombre": "estilos-visuales", "motivo": "pide un estilo", "puntaje": 1.0})
    if len(elegidas) < maximo and paquete in ("codigo", ""):
        _por_parecido(texto, skills, elegidas, maximo, vectores)
    for e in elegidas:  # la lista crece mientras se recorre: la acompañante de una acompañante también entra
        for compa in ACOMPANAN.get(e["nombre"], ()):
            if compa in disponibles and compa not in {x["nombre"] for x in elegidas}:
                elegidas.append({"nombre": compa, "motivo": f"acompaña a {e['nombre']}", "puntaje": e["puntaje"]})
    return elegidas


def _por_parecido(texto: str, skills: list[dict], elegidas: list[dict], maximo: int, vectores=None) -> None:
    """Completa `elegidas` (hasta `maximo`) con las que más se parecen al encargo por embeddings locales."""
    modelo = (CONFIG.get("ollama") or {}).get("modelo_vectores", "")
    if not modelo:
        return
    vectores = vectores or _vectores_ollama
    try:
        [consulta] = vectores([texto[:4000]], modelo)
        puntajes = [(_coseno(consulta, v), s["nombre"]) for v, s in zip(_vectores_skills(skills, modelo, vectores), skills)]
    except Exception:  # noqa: BLE001 — sin Ollama la tarea sigue con las nombradas (o ninguna)
        return
    promedio = sum(p for p, _ in puntajes) / len(puntajes)
    minimo = float(_conf().get("minimo", MINIMO))
    for puntaje, nombre in sorted(puntajes, reverse=True):
        if len(elegidas) >= maximo:
            break
        if nombre in {e["nombre"] for e in elegidas}:
            continue
        if puntaje >= minimo and puntaje - promedio >= SOBRE_PROMEDIO:
            elegidas.append({"nombre": nombre, "motivo": "se parece al encargo", "puntaje": round(puntaje, 3)})


def _ignorar(reglas: list):
    """Une patrones de nombre y funciones (carpeta, nombres) -> nombres a ignorar, para copytree."""
    patrones = shutil.ignore_patterns(*[r for r in reglas if isinstance(r, str)])
    funciones = [r for r in reglas if callable(r)]

    def ignorar(carpeta, nombres):
        fuera = set(patrones(carpeta, nombres))
        for f in funciones:
            fuera.update(f(str(carpeta), nombres))
        return fuera
    return ignorar


def con_paquete(especificacion: str, paquete: str) -> str:
    """La especificación con su línea «PAQUETE DE SKILLS: x» (para encolar_tarea y opencode_ejecutar)."""
    paquete = (paquete or "").strip().lower()
    if not paquete:
        return especificacion
    if paquete not in paquetes() and paquete not in ("ninguno", "nada"):
        raise ValueError(f"paquete de skills desconocido: {paquete} (hay: {', '.join(paquetes())}, ninguno)")
    return f"PAQUETE DE SKILLS: {paquete}\n{especificacion}"


def preparar(copia: str | Path, texto: str, skills: list[dict] | None = None, vectores=None) -> tuple[str, list[dict]]:
    """Copia las skills elegidas a <copia>/.neutron/skills/ y devuelve (índice para el encargo, elegidas)."""
    if not _conf().get("activo", True):
        return "", []
    skills = catalogo() if skills is None else skills
    elegidas = elegir(texto, skills, vectores)
    if not elegidas:
        return "", []
    por_nombre = {s["nombre"]: s for s in skills}
    destino = Path(copia) / ".neutron" / "skills"
    estilo = estilo_pedido(texto)
    # Lo de un paquete anterior en la misma copia (reintento, otro encargo) se va: solo viaja lo de este encargo.
    if destino.is_dir():
        for vieja in destino.iterdir():
            if vieja.is_dir() and vieja.name not in {e["nombre"] for e in elegidas}:
                shutil.rmtree(vieja, ignore_errors=True)
    lineas = []
    for e in elegidas:
        s = por_nombre[e["nombre"]]
        ignorar = ["__pycache__", "*.pyc"]
        lectura = f".neutron/skills/{s['nombre']}/SKILL.md"
        if s["nombre"] == "estilos-visuales" and estilo:
            # Con un estilo pedido va SOLO su archivo (y la plantilla si es el propio): el resto del catálogo distrae.
            quedan = {"_plantilla.md"} if estilo == "propio" else {f"{estilo}.md"}
            ignorar.append(lambda _d, nombres, q=quedan: [n for n in nombres if n.endswith(".md") and n != "SKILL.md"
                                                          and n != "NOTICE.md" and n not in q]
                           if _d.replace("\\", "/").endswith("/estilos") else [])
            lectura += (" y .neutron/skills/estilos-visuales/estilos/_plantilla.md (estilo propio: llénala con la "
                        "identidad de directorio/PROYECTO.md)" if estilo == "propio"
                        else f" y .neutron/skills/estilos-visuales/estilos/{estilo}.md (EL estilo de esta pieza)")
        try:
            if (destino / s["nombre"]).exists():
                shutil.rmtree(destino / s["nombre"], ignore_errors=True)
            shutil.copytree(s["carpeta"], destino / s["nombre"], ignore=_ignorar(ignorar))
        except OSError:
            continue
        lineas.append(f"- {s['nombre']}: {s['descripcion'][:160]} → {lectura}")
    if not lineas:
        return "", []
    return ("\n\nSKILLS PARA ESTA TAREA (guías del proyecto; ábrelas SOLO si las necesitas, con read):\n"
            + "\n".join(lineas) + "\n"), elegidas


# Las skills servidas por MCP (2026-12-03, el dueño: «que cualquier IA, incluida otra versión de Claude en otro equipo,
# tome las skills desde Neutron»): no todas las IAs leen una carpeta de skills, pero todas pueden llamar una
# herramienta. `listado()` y `leer()` sirven skill/<nombre>/ tal cual, solo dentro de esa carpeta y solo texto.
TEXTO = (".md", ".txt", ".csv", ".json", ".yaml", ".yml", ".py", ".js", ".html", ".css")


def listado(carpeta: Path | None = None) -> list[dict]:
    """[{nombre, descripcion}] de todas las skills del repositorio."""
    carpeta = carpeta or CARPETA
    salida = []
    for d in sorted(carpeta.iterdir()) if carpeta.is_dir() else []:
        archivo = d / "SKILL.md"
        if not archivo.is_file():
            continue
        m = re.search(r"^description:\s*(.+)$", archivo.read_text(encoding="utf-8"), re.M)
        salida.append({"nombre": d.name, "descripcion": (m.group(1).strip() if m else "")})
    return salida


def leer(nombre: str, archivo: str = "", carpeta: Path | None = None) -> str:
    """El SKILL.md de una skill, o uno de sus archivos (ruta relativa a su carpeta). Nada fuera de ella."""
    carpeta = (carpeta or CARPETA).resolve()
    base = (carpeta / nombre).resolve()
    if not nombre or base.parent != carpeta or not (base / "SKILL.md").is_file():
        raise ValueError(f"No hay una skill «{nombre}». Las que hay: " + ", ".join(s["nombre"] for s in listado(carpeta)))
    ruta = (base / (archivo or "SKILL.md")).resolve()
    if base not in ruta.parents or not ruta.is_file():
        otros = sorted(str(p.relative_to(base)).replace("\\", "/") for p in base.rglob("*")
                       if p.is_file() and p.suffix.lower() in TEXTO and "__pycache__" not in p.parts)
        raise ValueError(f"«{archivo}» no está en la skill {nombre}. Archivos: " + ", ".join(otros[:60]))
    if ruta.suffix.lower() not in TEXTO:
        raise ValueError(f"«{archivo}» no es un archivo de texto.")
    return ruta.read_text(encoding="utf-8", errors="replace")
