"""Memoria de decisiones de arquitectura (ADR) de cada proyecto.

Un registro de solo agregar: cada decisión vive en <repo>/decisiones/ADR-NNNN-slug.md
y explica el porqué (contexto, decisión, alternativas descartadas y consecuencias),
para no tener que releer todo el historial.

Lo único que se modifica de un archivo ya escrito es su línea «- Estado:», cuando
una decisión reemplaza a otra.
"""

import re
from datetime import date, datetime
from pathlib import Path

CARPETA = "decisiones"
ESTADOS = ("propuesta", "aceptada", "reemplazada", "descartada")
LARGO_SLUG = 50
PALABRA_MIN = 4

_SIN_TILDE = {
    "á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ü": "u",
    "à": "a", "è": "e", "ì": "i", "ò": "o", "ù": "u",
    "â": "a", "ê": "e", "î": "i", "ô": "o", "û": "u",
    "ä": "a", "ë": "e", "ï": "i", "ö": "o", "ñ": "n", "ç": "c",
}


def _plano(texto: str) -> str:
    """Minúsculas y sin tildes ni ñ."""
    return "".join(_SIN_TILDE.get(c, c) for c in str(texto).lower())


def _slug(titulo: str) -> str:
    """Título a nombre de archivo: minúsculas, sin tildes, solo [a-z0-9-]."""
    limpio = re.sub(r"[^a-z0-9]+", "-", _plano(titulo)).strip("-")
    limpio = limpio[:LARGO_SLUG].strip("-")
    return limpio or "decision"


def _lista(valor) -> list[str]:
    """Acepta una lista o un texto con viñetas y devuelve una lista limpia."""
    if not valor:
        return []
    if isinstance(valor, str):
        valor = valor.splitlines()
    salida = []
    for item in valor:
        item = str(item).strip()
        if item.startswith("-"):
            item = item[1:].strip()
        if item:
            salida.append(item)
    return salida


def _fecha(valor) -> str:
    if valor is None:
        return date.today().isoformat()
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    return str(valor).strip()


def _carpeta(repo) -> Path:
    return Path(repo) / CARPETA


def _numero(ruta: Path) -> int:
    m = re.match(r"ADR-(\d+)", ruta.name, re.I)
    return int(m.group(1)) if m else 0


def _archivo(carpeta: Path, numero) -> Path | None:
    """El archivo de una decisión por su número, o None si no está."""
    buscado = _como_numero(numero)
    for ruta in carpeta.glob("ADR-*.md"):
        if _numero(ruta) == buscado:
            return ruta
    return None


def _como_numero(valor) -> int:
    if isinstance(valor, int):
        return valor
    m = re.search(r"\d+", str(valor))
    if not m:
        raise ValueError(f"número de decisión inválido: {valor!r}")
    return int(m.group())


def registrar(repo, titulo, contexto, decision, alternativas=None, consecuencias="",
              estado="aceptada", autor="", archivos=None, fecha=None) -> dict:
    """Escribe una decisión nueva en <repo>/decisiones/ y devuelve lo que quedó."""
    titulo = str(titulo or "").strip()
    contexto = str(contexto or "").strip()
    decision = str(decision or "").strip()
    if not titulo:
        raise ValueError("el título no puede estar vacío")
    if not contexto:
        raise ValueError("el contexto no puede estar vacío")
    if not decision:
        raise ValueError("la decisión no puede estar vacía")
    if estado not in ESTADOS:
        raise ValueError(f"estado desconocido: {estado!r}; usa uno de: {', '.join(ESTADOS)}")

    carpeta = _carpeta(repo)
    carpeta.mkdir(parents=True, exist_ok=True)
    numero = max((_numero(p) for p in carpeta.glob("ADR-*.md")), default=0) + 1
    slug = _slug(titulo)
    ruta = carpeta / f"ADR-{numero:04d}-{slug}.md"
    while ruta.exists():  # nunca se sobrescribe nada
        numero += 1
        ruta = carpeta / f"ADR-{numero:04d}-{slug}.md"
    ident = f"ADR-{numero:04d}"

    lineas = [f"# {ident}: {titulo}", "", f"- Estado: {estado}", f"- Fecha: {_fecha(fecha)}"]
    if autor:
        lineas.append(f"- Autor: {str(autor).strip()}")
    lista_archivos = _lista(archivos)
    if lista_archivos:
        lineas.append(f"- Archivos: {', '.join(lista_archivos)}")

    lineas += ["", "## Contexto", contexto, "", "## Decisión", decision]

    lista_alternativas = _lista(alternativas)
    if lista_alternativas:
        lineas += ["", "## Alternativas descartadas"]
        lineas += [f"- {alternativa}" for alternativa in lista_alternativas]

    consecuencias = str(consecuencias or "").strip()
    if consecuencias:
        lineas += ["", "## Consecuencias", consecuencias]

    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return leer(ruta)


def leer(ruta) -> dict:
    """Lee una decisión tolerando secciones que falten."""
    ruta = Path(ruta)
    adr = {
        "numero": _numero(ruta),
        "id": "",
        "titulo": "",
        "estado": "",
        "fecha": "",
        "autor": "",
        "archivos": [],
        "contexto": "",
        "decision": "",
        "alternativas": [],
        "consecuencias": "",
        "ruta": str(ruta),
    }
    texto = ruta.read_text(encoding="utf-8", errors="replace")

    cabecera, secciones, actual = [], {}, None
    for linea in texto.splitlines():
        if linea.startswith("## "):
            actual = _plano(linea[3:].strip())
            secciones[actual] = []
        elif actual is None:
            cabecera.append(linea)
        else:
            secciones[actual].append(linea)

    for linea in cabecera:
        limpia = linea.strip()
        if limpia.startswith("#"):
            encabezado = limpia.lstrip("#").strip()
            enc = re.match(r"ADR-(\d+)\s*:\s*(.*)", encabezado, re.I)
            if enc:
                adr["numero"] = int(enc.group(1))
                adr["titulo"] = enc.group(2).strip()
            else:
                adr["titulo"] = encabezado
            continue
        dato = re.match(r"-\s*([^:]+):\s*(.*)", limpia)
        if dato:
            clave, valor = _plano(dato.group(1).strip()), dato.group(2).strip()
            if clave == "estado":
                adr["estado"] = valor
            elif clave == "fecha":
                adr["fecha"] = valor
            elif clave == "autor":
                adr["autor"] = valor
            elif clave == "archivos":
                adr["archivos"] = _lista(valor.replace(",", "\n"))

    if adr["numero"]:
        adr["id"] = f"ADR-{adr['numero']:04d}"
    adr["contexto"] = "\n".join(secciones.get("contexto", [])).strip()
    adr["decision"] = "\n".join(secciones.get("decision", [])).strip()
    adr["consecuencias"] = "\n".join(secciones.get("consecuencias", [])).strip()
    adr["alternativas"] = [
        linea.strip()[1:].strip()
        for linea in secciones.get("alternativas descartadas", [])
        if linea.strip().startswith("-") and linea.strip()[1:].strip()
    ]
    return adr


def listar(repo) -> list[dict]:
    """Todas las decisiones del proyecto, de la más vieja a la más nueva."""
    carpeta = _carpeta(repo)
    if not carpeta.is_dir():
        return []
    adrs = []
    for ruta in carpeta.glob("ADR-*.md"):
        try:
            adrs.append(leer(ruta))
        except OSError:
            continue
    adrs.sort(key=lambda adr: adr["numero"])
    return adrs


def _palabras(texto) -> set[str]:
    """Palabras de 4+ letras, en minúsculas y sin tildes."""
    return {p for p in re.findall(r"[a-z0-9]+", _plano(texto)) if len(p) >= PALABRA_MIN}


def _puntaje(palabras: set[str], adr: dict) -> int:
    campos = (
        (adr["titulo"], 3),
        (adr["decision"], 2),
        (adr["contexto"], 1),
        (" ".join(adr["alternativas"]), 1),
    )
    return sum(peso for campo, peso in campos for palabra in _palabras(campo) if palabra in palabras)


def buscar(repo, texto: str, limite: int = 5) -> list[dict]:
    """Las decisiones más parecidas al texto; a igual puntaje gana la más nueva."""
    palabras = _palabras(texto)
    if not palabras:
        return []
    halladas = [(puntaje, adr) for adr in listar(repo) if (puntaje := _puntaje(palabras, adr)) > 0]
    halladas.sort(key=lambda par: (par[0], par[1]["numero"]), reverse=True)
    return [adr for _, adr in halladas[:limite]]


def _normal(ruta) -> str:
    return str(ruta).replace("\\", "/").strip().lower()


def por_archivo(repo, ruta) -> list[dict]:
    """Las decisiones que nombran ese archivo en «Archivos»."""
    buscada = _normal(ruta)
    encontradas = []
    for adr in listar(repo):
        for archivo in adr["archivos"]:
            guardada = _normal(archivo)
            if guardada == buscada or guardada.endswith("/" + buscada) or buscada.endswith("/" + guardada):
                encontradas.append(adr)
                break
    return encontradas


def reemplazar(repo, numero_viejo, numero_nuevo) -> dict:
    """Marca la vieja como «reemplazada por» la nueva. Lo único que se edita."""
    carpeta = _carpeta(repo)
    viejo = _archivo(carpeta, numero_viejo)
    if viejo is None:
        raise ValueError(f"no existe la decisión ADR-{_como_numero(numero_viejo):04d}")
    nuevo = _archivo(carpeta, numero_nuevo)
    if nuevo is None:
        raise ValueError(f"no existe la decisión ADR-{_como_numero(numero_nuevo):04d}")
    ident = f"ADR-{_como_numero(numero_nuevo):04d}"

    texto = viejo.read_text(encoding="utf-8", errors="replace")
    salida, cambiado = [], False
    for linea in texto.splitlines():
        if not cambiado and re.match(r"-\s*estado\s*:", linea, re.I):
            salida.append(f"- Estado: reemplazada por {ident}")
            cambiado = True
        else:
            salida.append(linea)
    if not cambiado:
        salida.insert(1, f"- Estado: reemplazada por {ident}")
    viejo.write_text("\n".join(salida) + "\n", encoding="utf-8")
    return leer(viejo)


def texto(adr: dict) -> str:
    """Un renglón para listar: id, estado, título y la primera frase de la decisión."""
    decision = " ".join(adr.get("decision", "").split())
    primera = re.split(r"(?<=[.!?])\s+", decision, maxsplit=1)[0] if decision else ""
    if len(primera) > 160:
        primera = primera[:157].rstrip() + "…"
    linea = f"{adr['id']} [{adr['estado']}] {adr['titulo']}"
    return f"{linea} — {primera}" if primera else linea
