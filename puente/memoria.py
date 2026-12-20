"""La memoria de contexto del dueño con Claude, para verla en el panel y para
cargarla como punto de partida.

Tres fuentes:
- Memorias de Claude Code: %USERPROFILE%\\.claude\\projects\\<carpeta>\\memory\\*.md (solo lectura)
- Documentos de contexto de cada proyecto registrado: CLAUDE.md, PROGRESO.md,
  README.md y Contexto\\*.md (el esquema habitual) (solo lectura)
- Paquetes subidos desde el panel o guardados por Claude: contexto\\<proyecto>\\*.md|txt.
  No se borran: al retirarlos o reemplazarlos van a contexto\\<proyecto>\\.papelera.
"""

import re
import shutil
from datetime import datetime
from pathlib import Path

from .config import CONTEXTO, RAIZ
from .privacidad import carpeta_existe, proyectos

MEMORIAS = Path.home() / ".claude" / "projects"
LLEVAR = RAIZ / "memorias-claude"  # la copia que viaja con Neutron (USB) entre equipos
DOCUMENTOS = ("CLAUDE.md", "PROGRESO.md", "README.md")
LEER_MAX = 200_000
SUBIR_MAX = 300_000
EXTENSIONES = (".md", ".txt")
GENERAL = "general"  # el contexto que no es de un proyecto: contexto\general\
ORDEN = {"subida": 0, "memoria": 1, "documento": 2}  # lo que el dueño subió a propósito va primero


def slug(ruta: str) -> str:
    """Cómo nombra Claude Code la carpeta de un proyecto: 'D:\\MiProyecto' -> 'D--MiProyecto'."""
    return re.sub(r"[^A-Za-z0-9]", "-", ruta)


def frontmatter(texto: str) -> dict:
    if not texto.startswith("---"):
        return {}
    fin = texto.find("\n---", 3)
    datos = {}
    for linea in texto[3:fin].splitlines():
        m = re.match(r"\s*(name|description|type)\s*:\s*(.+)", linea)
        if m:
            datos[m.group(1)] = m.group(2).strip().strip('"')
    return datos


def _grupo_de_slug(nombre_carpeta: str, por_slug: dict) -> str:
    if nombre_carpeta in por_slug:
        return por_slug[nombre_carpeta]
    legible = re.sub(r"^([A-Za-z])--", r"\1:\\", nombre_carpeta).replace("-", " ")
    return legible if len(legible) <= 60 else legible[:57] + "…"


def listar() -> list[dict]:
    regs = proyectos()
    por_slug = {slug(c["ruta_abs"]): n for n, c in regs.items()}
    items = []

    def agregar(grupo, origen, archivo: Path):
        texto = archivo.read_text(encoding="utf-8", errors="replace")[:4000]
        fm = frontmatter(texto)
        cuerpo = re.sub(r"^---.*?\n---\s*", "", texto, flags=re.S)
        primera = next((l.strip("# ").strip() for l in cuerpo.splitlines() if l.strip()), "")
        est = archivo.stat()
        if archivo.name == "MEMORY.md":
            fm = {"name": "Índice de memorias",
                  "description": f"{sum(l.lstrip().startswith('- [') for l in cuerpo.splitlines())} entradas: lo que Claude carga al empezar"}
        items.append({
            "id": str(archivo), "grupo": grupo, "origen": origen, "archivo": archivo.name,
            "nombre": fm.get("name") or archivo.stem, "descripcion": fm.get("description") or primera[:160],
            "tipo": fm.get("type") or ("indice" if archivo.name == "MEMORY.md" else origen),
            "modificado": datetime.fromtimestamp(est.st_mtime).isoformat(timespec="minutes"),
            "tamano": est.st_size})

    if MEMORIAS.exists():
        for carpeta in sorted(MEMORIAS.iterdir()):
            mem = carpeta / "memory"
            if mem.is_dir():
                for f in sorted(mem.glob("*.md")):
                    agregar(_grupo_de_slug(carpeta.name, por_slug), "memoria", f)
    if CONTEXTO.is_dir():
        for carpeta in sorted(p for p in CONTEXTO.iterdir() if p.is_dir()):
            for f in sorted(carpeta.iterdir()):
                if f.is_file() and f.suffix.lower() in EXTENSIONES:
                    agregar(carpeta.name, "subida", f)
    for nombre, conf in regs.items():
        base = Path(conf["ruta_abs"])
        if not base.is_dir():
            continue
        for doc in DOCUMENTOS:
            if (base / doc).is_file():
                agregar(nombre, "documento", base / doc)
        if (base / "Contexto").is_dir():
            for f in sorted((base / "Contexto").glob("*.md")):
                agregar(nombre, "documento", f)
    return items


def leer(item_id: str) -> str:
    """Solo se lee lo que listar() ofrece: nada de rutas arbitrarias."""
    if item_id not in {i["id"] for i in listar()}:
        raise FileNotFoundError("No es un archivo de memoria conocido")
    return Path(item_id).read_text(encoding="utf-8", errors="replace")[:LEER_MAX]


def _a_papelera(archivo: Path) -> None:
    papelera = archivo.parent / ".papelera"
    papelera.mkdir(exist_ok=True)
    destino = papelera / f"{datetime.now():%Y%m%d-%H%M%S}-{archivo.name}"
    n = 1
    while destino.exists():  # dos en el mismo segundo: ninguno pisa al otro
        destino = papelera / f"{datetime.now():%Y%m%d-%H%M%S}-{n}-{archivo.name}"
        n += 1
    archivo.replace(destino)


def guardar(proyecto: str, nombre: str, texto: str) -> dict:
    """Guarda un paquete de contexto en contexto\\<proyecto>\\. Con el mismo nombre
    reemplaza al anterior, que queda en la papelera. «general» es lo que vale para todos los
    proyectos (p. ej. lo que otra IA recuerda del dueño, desde la mudanza)."""
    if proyecto != GENERAL and proyecto not in proyectos():
        raise ValueError(f"'{proyecto}' no está registrado: regístralo primero en Proyectos.")
    if not texto.strip():
        raise ValueError("El archivo está vacío.")
    if len(texto) > SUBIR_MAX:
        raise ValueError(f"Máximo {SUBIR_MAX:,} caracteres por archivo: resúmelo o pártelo antes.")
    extension = Path(nombre).suffix.lower()
    base = re.sub(r"[^a-z0-9._-]+", "-", Path(nombre).stem.lower()).strip("-.")[:80] or "contexto"
    carpeta = CONTEXTO / proyecto
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / (base + (extension if extension in EXTENSIONES else ".md"))
    if destino.exists():
        _a_papelera(destino)
    destino.write_text(texto, encoding="utf-8")
    return next(i for i in listar() if i["id"] == str(destino))


def archivar(item_id: str) -> None:
    """Retira un paquete subido del contexto. No se borra: va a la papelera."""
    item = next((i for i in listar() if i["id"] == item_id), None)
    if not item or item["origen"] != "subida":
        raise FileNotFoundError("Solo se pueden retirar los paquetes subidos.")
    _a_papelera(Path(item_id))


# ---- Llevar las memorias de Claude entre equipos ------------------------------------

def carpeta_claude(ruta_abs: str) -> Path:
    """Dónde guarda Claude Code las memorias de un proyecto en ESTE equipo: la carpeta de
    su ruta o la de la carpeta que la contiene (si Claude se abrió en la carpeta que
    contiene al proyecto). Si no hay ninguna, la de su ruta (la que usaría una sesión nueva)."""
    p = Path(ruta_abs)
    for candidato in (p, p.parent):
        d = MEMORIAS / slug(str(candidato)) / "memory"
        if d.is_dir():
            return d
    return MEMORIAS / slug(str(p)) / "memory"


def _fusionar(origen: Path, destino: Path) -> int:
    """Copia de origen a destino lo nuevo o más reciente. Lo reemplazado va a destino\\.respaldo;
    MEMORY.md (el índice) se une línea a línea; un renglón que apunta a un archivo que el índice ya
    nombra no se añade (si no, cada renglón editado vuelve duplicado). Devuelve cuántos archivos cambiaron."""
    if not origen.is_dir():
        return 0
    n = 0
    for f in sorted(origen.glob("*.md")):
        d = destino / f.name
        if f.name == "MEMORY.md" and d.exists():
            actuales = d.read_text(encoding="utf-8").splitlines()
            nombrados = {m for l in actuales for m in re.findall(r"\]\(([^)]+\.md)\)", l)}
            nuevas = [l for l in f.read_text(encoding="utf-8").splitlines() if l.strip() and l not in actuales
                      and not any(m in nombrados for m in re.findall(r"\]\(([^)]+\.md)\)", l))]
            if nuevas:
                d.write_text("\n".join(actuales + nuevas) + "\n", encoding="utf-8")
                n += 1
            continue
        if d.exists() and (d.read_bytes() == f.read_bytes() or d.stat().st_mtime >= f.stat().st_mtime):
            continue
        destino.mkdir(parents=True, exist_ok=True)
        if d.exists():
            respaldo = destino / ".respaldo"
            respaldo.mkdir(exist_ok=True)
            shutil.copy2(d, respaldo / f"{d.stem}-{datetime.now():%Y%m%d-%H%M%S}.md")
        shutil.copy2(f, d)  # conserva la fecha: así la otra pasada no la devuelve
        n += 1
    return n


def sincronizar() -> list[str]:
    """Fusiona, en los dos sentidos, las memorias de Claude de cada proyecto registrado con
    la copia que viaja en memorias-claude\\<proyecto>. Los proyectos cuya carpeta no existe
    en este equipo se saltan: sus memorias siguen en la copia para el equipo donde sí está."""
    hechos, vistas = [], set()
    # Primero el de ruta más corta: un proyecto dentro de otro (orq-sandbox) usa la memoria del que lo contiene,
    # y dos copias de la misma carpeta se devolvían renglones viejos sin parar (2026-10-30).
    for nombre, conf in sorted(proyectos().items(), key=lambda p: len(p[1]["ruta_abs"])):
        if not carpeta_existe(conf["ruta_abs"]):
            continue
        local, llevada = carpeta_claude(conf["ruta_abs"]), LLEVAR / nombre
        if local in vistas:
            continue
        vistas.add(local)
        llegaron, salieron = _fusionar(llevada, local), _fusionar(local, llevada)
        if llegaron or salieron:
            hechos.append(f"{nombre}: {llegaron} traída(s) a este equipo, {salieron} llevada(s) a la copia")
    return hechos


def contexto(grupo: str, max_caracteres: int = 30_000) -> str:
    """Paquete de contexto de un proyecto para empezar una sesión (o para
    pegarlo en otra IA): memorias completas primero, que son cortas y curadas;
    luego los documentos hasta llenar el máximo."""
    items = [i for i in listar() if i["grupo"].lower() == grupo.lower()]
    if not items:
        grupos = sorted({i["grupo"] for i in listar()})
        return f"No hay memoria para '{grupo}'. Grupos disponibles: {', '.join(grupos)}"
    partes = [f"# Contexto de {grupo} (memorias de Claude y documentos del proyecto)\n"]
    usados = len(partes[0])
    pendientes = []
    for i in sorted(items, key=lambda x: (ORDEN[x["origen"]], x["archivo"] != "MEMORY.md", x["archivo"])):
        # La fecha deja ver si un paquete está viejo antes de fiarse de él.
        bloque = (f"\n## {i['origen']}: {i['archivo']} ({i['modificado'][:10]})\n"
                  f"{Path(i['id']).read_text(encoding='utf-8', errors='replace').strip()}\n")
        if usados + len(bloque) <= max_caracteres:
            partes.append(bloque)
            usados += len(bloque)
        else:
            pendientes.append(f"- {i['archivo']} ({i['tamano'] // 1024} KB): {i['descripcion']} → {i['id']}")
    if pendientes:
        partes.append("\n## No incluidos por tamaño (leerlos o resumirlos por su ruta)\n" + "\n".join(pendientes))
    return "".join(partes)
