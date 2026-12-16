"""impacto_rust.py — «¿quién usa este archivo o esta función?» en Rust.

Responde sin modelo, sin red y sin ejecutar cargo: lee el código como texto y
resuelve las rutas de módulo de Rust (crate, super, self y el nombre del
paquete para tests/, benches/, examples/ y src/bin/). Es la versión Rust de
puente/impacto.py, que es quien lo conecta al resto de la herramienta.

Guía: probar la superficie de impacto con dependencias reales (no adivinar por
nombres de carpetas) y marcar lo desconocido como sin verificar.
"""

import os
import re
import tomllib
from pathlib import Path

EXTENSIONES = (".rs",)

# Carpetas que no se recorren (se saltan completas).
_SALTAR = {"target", ".git", "worktrees"}

_RE_USE = re.compile(
    r"(?m)^[ \t]*(?:pub(?:\s*\([^)\n]*\))?\s+)?use\s+([^;]*);"
)
_RE_CFG_TEST = re.compile(r"#\[\s*cfg\s*\(\s*test\s*\)\s*\]")
_RE_TEST = re.compile(r"#\[\s*test\s*\]")
_RE_MOD_TEST = re.compile(
    r"#\[\s*cfg\s*\(\s*test\s*\)\s*\]\s*(?:#\[[^\]]*\]\s*)*"
    r"(?:pub(?:\s*\([^)]*\))?\s+)?mod\s+[A-Za-z_]\w*\s*\{"
)
_RE_FN = re.compile(
    r"(?m)^[ \t]*(?P<ini>(?:pub(?:\s*\([^)\n]*\))?\s+)?"
    r"(?:(?:const|async|unsafe|extern)\s+)*fn\s+(?P<nombre>[A-Za-z_]\w*))"
)
_RE_TIPO = re.compile(
    r"(?m)^[ \t]*(?P<ini>(?:pub(?:\s*\([^)\n]*\))?\s+)?"
    r"(?P<tipo>struct|enum|trait)\s+(?P<nombre>[A-Za-z_]\w*))"
)


def _se_salta(nombre: str) -> bool:
    return nombre in _SALTAR or nombre.startswith(".venv")


def _de_git(repo: Path) -> list[str] | None:
    """Los .rs que git conoce, o None si no es un repo de git."""
    import subprocess

    try:
        r = subprocess.run(
            ["git", "-C", str(repo), "ls-files", "-z", "--cached",
             "--others", "--exclude-standard"],
            capture_output=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0:
        return None
    salida = []
    for p in r.stdout.decode("utf-8", "replace").split("\0"):
        if not p.endswith(EXTENSIONES):
            continue
        if any(_se_salta(parte) for parte in p.split("/")):
            continue
        salida.append(p)
    return salida


def archivos(repo: Path) -> list[str]:
    """Rutas relativas con «/» de los .rs del repo, ordenadas."""
    repo = Path(repo)
    de_git = _de_git(repo)
    if de_git is not None:
        return sorted(de_git)
    salida = []
    for raiz, dirs, nombres in os.walk(str(repo)):
        dirs[:] = [d for d in dirs if not _se_salta(d)]
        for nombre in nombres:
            if nombre.endswith(EXTENSIONES):
                salida.append((Path(raiz) / nombre).relative_to(repo).as_posix())
    return sorted(salida)


def _limpiar(fuente: str) -> str:
    """Comentarios y contenido de cadenas como espacios, conservando saltos.

    Así un `use` comentado no cuenta y las líneas siguen en su sitio.
    """
    salida = []
    i, n = 0, len(fuente)
    while i < n:
        c = fuente[i]
        if fuente.startswith("//", i):
            j = fuente.find("\n", i)
            if j == -1:
                j = n
            salida.append(" " * (j - i))
            i = j
            continue
        if fuente.startswith("/*", i):
            prof = 1
            j = i + 2
            while j < n and prof:
                if fuente.startswith("/*", j):
                    prof += 1
                    j += 2
                elif fuente.startswith("*/", j):
                    prof -= 1
                    j += 2
                else:
                    j += 1
            for ch in fuente[i:j]:
                salida.append("\n" if ch == "\n" else " ")
            i = j
            continue
        if c == '"':
            j = i + 1
            while j < n:
                if fuente[j] == "\\":
                    j += 2
                    continue
                if fuente[j] == '"':
                    j += 1
                    break
                j += 1
            for ch in fuente[i:j]:
                salida.append("\n" if ch == "\n" else " ")
            i = j
            continue
        if c == "'":
            # Una vida ('a, 'static) no es un carácter: se deja tal cual.
            if (i + 1 < n and (fuente[i + 1].isalpha() or fuente[i + 1] == "_")
                    and fuente[i + 2:i + 3] != "'"):
                salida.append(c)
                i += 1
                continue
            j = i + 1
            while j < n:
                if fuente[j] == "\\":
                    j += 2
                    continue
                if fuente[j] == "'":
                    j += 1
                    break
                j += 1
            for ch in fuente[i:j]:
                salida.append("\n" if ch == "\n" else " ")
            i = j
            continue
        if c in "rb":
            m = re.match(r'(?:br|rb|r)(#*)"', fuente[i:])
            previo = fuente[i - 1] if i else ""
            if m and not (previo.isalnum() or previo == "_"):
                cierre = '"' + m.group(1)
                j = fuente.find(cierre, i + m.end())
                j = n if j == -1 else j + len(cierre)
                for ch in fuente[i:j]:
                    salida.append("\n" if ch == "\n" else " ")
                i = j
                continue
        salida.append(c)
        i += 1
    return "".join(salida)


def _niveles(texto: str) -> list[int]:
    """Profundidad de llaves al empezar cada línea (0 = nivel superior)."""
    niveles = []
    prof = 0
    for linea in texto.split("\n"):
        niveles.append(prof)
        prof += linea.count("{") - linea.count("}")
        if prof < 0:
            prof = 0
    return niveles


def _firma_fn(texto: str, ini: int) -> str:
    """Desde `pub`/`fn` hasta antes de «{», «where» o «;» (con paréntesis)."""
    prof = 0
    i = ini
    while i < len(texto):
        c = texto[i]
        if c in "([":
            prof += 1
        elif c in ")]":
            prof = max(0, prof - 1)
        elif c == "{" and prof == 0:
            break
        elif c == ";" and prof == 0:
            break
        elif (c == "w" and prof == 0 and texto.startswith("where", i)
              and (i == 0 or not (texto[i - 1].isalnum() or texto[i - 1] == "_"))
              and (i + 5 >= len(texto)
                   or not (texto[i + 5].isalnum() or texto[i + 5] == "_"))):
            break
        i += 1
    bruto = texto[ini:i].strip().rstrip(",;").strip()
    return re.sub(r"\s+", " ", bruto)


def firmas(fuente: str) -> dict[str, str]:
    """Funciones de nivel superior y tipos: nombre -> firma normalizada."""
    texto = _limpiar(fuente)
    niveles = _niveles(texto)
    salida = {}
    for m in _RE_FN.finditer(texto):
        linea = texto.count("\n", 0, m.start())
        if niveles[linea] != 0:
            continue
        salida[m.group("nombre")] = _firma_fn(texto, m.start("ini"))
    for m in _RE_TIPO.finditer(texto):
        linea = texto.count("\n", 0, m.start())
        if niveles[linea] != 0:
            continue
        salida[m.group("nombre")] = f"{m.group('tipo')} {m.group('nombre')}"
    return salida


def es_prueba(rel: str, fuente: str = "") -> bool:
    """True bajo tests/ o benches/, o si el código lleva #[cfg(test)] / #[test]."""
    partes = [p for p in str(rel).replace("\\", "/").split("/") if p]
    if "tests" in partes[:-1] or "benches" in partes[:-1]:
        return True
    return bool(_RE_CFG_TEST.search(fuente) or _RE_TEST.search(fuente))


def _raiz_crate(repo: Path, rel: str) -> Path:
    """La carpeta del Cargo.toml más cercano hacia arriba."""
    repo = Path(repo).resolve()
    actual = (repo / rel).resolve().parent
    while True:
        if (actual / "Cargo.toml").is_file():
            return actual
        if actual == repo or actual.parent == actual:
            return repo
        actual = actual.parent


def _nombre_paquete(raiz: Path) -> str:
    """Nombre de la biblioteca (o del paquete), con «-» cambiado por «_»."""
    try:
        datos = tomllib.loads((raiz / "Cargo.toml").read_text(
            encoding="utf-8", errors="replace"))
    except (OSError, tomllib.TOMLDecodeError):
        return raiz.name.replace("-", "_")
    lib = datos.get("lib") if isinstance(datos.get("lib"), dict) else {}
    paquete = datos.get("package") if isinstance(datos.get("package"), dict) else {}
    nombre = lib.get("name") or paquete.get("name") or raiz.name
    return str(nombre).replace("-", "_")


def _ruta_modulo(rel: str, raiz: Path, repo: Path) -> str:
    """Ruta de módulo del archivo, con «crate» como raíz canónica.

    src/lib.rs y src/main.rs son «crate»; src/a.rs es crate::a; src/a/b.rs es
    crate::a::b. Los archivos de tests/, benches/, examples/ y src/bin/ son
    crates aparte: su raíz también se llama «crate» aquí y sus imports de la
    biblioteca se resuelven por el nombre del paquete.
    """
    try:
        rc = (Path(repo) / rel).resolve().relative_to(Path(raiz).resolve()).as_posix()
    except ValueError:
        rc = rel.replace("\\", "/")
    if rc in ("src/lib.rs", "src/main.rs"):
        return "crate"
    for carpeta in ("tests/", "benches/", "examples/", "src/bin/"):
        if rc.startswith(carpeta):
            partes = [p for p in rc[len(carpeta):].split("/") if p]
            if len(partes) == 1:
                return "crate"
            if len(partes) == 2 and partes[1] == "main.rs":
                return "crate"
            resto = partes[1:]
            ultimo = resto[-1]
            if ultimo.endswith(".rs"):
                ultimo = ultimo[:-3]
            segs = resto[:-1] + ([ultimo] if ultimo not in ("lib", "main", "mod") else [])
            segs = [p for p in segs if p]
            return "crate" if not segs else "crate::" + "::".join(segs)
    sub = rc[4:] if rc.startswith("src/") else rc
    partes = [p for p in sub.split("/") if p]
    if not partes:
        return "crate"
    ultimo = partes[-1]
    if ultimo.endswith(".rs"):
        ultimo = ultimo[:-3]
    partes = partes[:-1] + ([ultimo] if ultimo not in ("lib", "main", "mod") else [])
    if not partes:
        return "crate"
    return "crate::" + "::".join(partes)


def _partir(texto: str) -> list[str]:
    """Parte por comas de primer nivel (respeta las llaves de un grupo use)."""
    partes = []
    prof = 0
    ini = 0
    for i, ch in enumerate(texto):
        if ch == "{":
            prof += 1
        elif ch == "}":
            prof = max(0, prof - 1)
        elif ch == "," and prof == 0:
            partes.append(texto[ini:i])
            ini = i + 1
    partes.append(texto[ini:])
    return [p for p in (x.strip() for x in partes) if p]


def _expandir(texto: str, prefijo: list[str]) -> list[tuple[list[str], str | None]]:
    """Las hojas de un árbol `use`: (segmentos, alias)."""
    texto = texto.strip()
    if not texto:
        return []
    abre = texto.find("{")
    if abre >= 0:
        cierra = texto.rfind("}")
        if cierra < abre:
            cierra = len(texto)
        base = texto[:abre].strip().rstrip(":").strip()
        pre = list(prefijo)
        if base:
            pre += [p.strip() for p in base.split("::") if p.strip()]
        salida = []
        for parte in _partir(texto[abre + 1:cierra]):
            salida += _expandir(parte, pre)
        return salida
    m = re.search(r"\s+as\s+", texto)
    alias = None
    if m:
        alias = texto[m.end():].strip()
        texto = texto[:m.start()].strip()
    segs = list(prefijo)
    for p in texto.split("::"):
        p = p.strip()
        if not p:
            continue
        if p == "self" and segs:
            continue
        segs.append(p)
    return [(segs, alias)] if segs else []


def _resolver(segs: list[str], modulo: list[str], paquete: str) -> list[str]:
    """Resuelve crate/self/super/nombre del paquete a la raíz «crate»."""
    if not segs:
        return []
    if segs[0] == "crate":
        return list(segs)
    if segs[0] == "self":
        return list(modulo) + list(segs[1:])
    if segs[0] == "super":
        base = list(modulo)
        i = 0
        while i < len(segs) and segs[i] == "super":
            if len(base) > 1:
                base.pop()
            i += 1
        return base + list(segs[i:])
    if paquete and segs[0] == paquete:
        return ["crate"] + list(segs[1:])
    return list(segs)


def _usos(texto: str, modulo: list[str], paquete: str,
          objetivo: list[str]) -> dict:
    """Qué `use` del archivo importa el módulo objetivo y qué nombres trae."""
    info = {"importa": False, "linea": None, "aliases": set(), "nombres": set(),
            "comodin": False, "lineas_use": set()}
    for m in _RE_USE.finditer(texto):
        inicio = texto.count("\n", 0, m.start()) + 1
        fin = texto.count("\n", 0, m.end()) + 1
        info["lineas_use"].update(range(inicio, fin + 1))
        for segs, alias in _expandir(m.group(1), []):
            res = _resolver(segs, modulo, paquete)
            if not res:
                continue
            if res == objetivo:
                info["importa"] = True
                if info["linea"] is None:
                    info["linea"] = inicio
                info["aliases"].add(alias or res[-1])
            elif res[:len(objetivo)] == objetivo:
                info["importa"] = True
                if info["linea"] is None:
                    info["linea"] = inicio
                resto = res[len(objetivo):]
                if resto == ["*"]:
                    info["comodin"] = True
                elif len(resto) == 1:
                    info["nombres"].add(alias or resto[0])
    return info


def _region_test(texto: str) -> tuple[int, int] | None:
    """Líneas (1-based, inclusive) del bloque `#[cfg(test)] mod ... { }`."""
    m = _RE_MOD_TEST.search(texto)
    if not m:
        return None
    abre = texto.find("{", m.start())
    prof = 0
    for i in range(abre, len(texto)):
        if texto[i] == "{":
            prof += 1
        elif texto[i] == "}":
            prof -= 1
            if prof == 0:
                return (texto.count("\n", 0, abre) + 1,
                        texto.count("\n", 0, i) + 1)
    return None


def _bloque(texto: str, inicio: int) -> tuple[str, int]:
    """El texto desde `inicio` hasta cerrar la primera llave que abra."""
    abre = texto.find("{", inicio)
    if abre < 0:
        return texto[inicio:], len(texto)
    prof = 0
    for i in range(abre, len(texto)):
        if texto[i] == "{":
            prof += 1
        elif texto[i] == "}":
            prof -= 1
            if prof == 0:
                return texto[inicio:i + 1], i + 1
    return texto[inicio:], len(texto)


def _macros(rel: str, texto: str, objetivo: str) -> list[str]:
    """Avisos de `include!` y `macro_rules!` que nombran el módulo objetivo."""
    ultimo = objetivo.split("::")[-1]
    patron = re.compile(r"\b" + re.escape(ultimo) + r"\b")
    lineas = texto.split("\n")
    salida = []
    for i, linea in enumerate(lineas, 1):
        if "include!" in linea and (objetivo in linea or patron.search(linea)):
            salida.append(f"macro que puede usar el módulo sin nombrarlo ({rel}:{i})")
        elif "macro_rules!" in linea:
            inicio = sum(len(x) + 1 for x in lineas[:i - 1])
            trozo, _ = _bloque(texto, inicio)
            if objetivo in trozo or patron.search(trozo):
                salida.append(f"macro que puede usar el módulo sin nombrarlo ({rel}:{i})")
    return salida


def _prefijos(objetivo: str, paquete: str) -> list[str]:
    """La ruta completa del módulo: crate::a::b y, si aplica, paquete::a::b."""
    partes = objetivo.split("::")
    salida = ["::".join(partes)]
    if partes[0] == "crate" and paquete:
        cola = "::".join(partes[1:])
        salida.append(paquete + ("::" + cola if cola else ""))
    return sorted(set(salida), key=len, reverse=True)


def _patron_ruta(prefijos: list[str]):
    if not prefijos:
        return None
    unidos = "|".join(re.escape(p) for p in prefijos)
    return re.compile(r"(?<![\w:])(?:" + unidos + r")::([A-Za-z_]\w*)"
                      r"\s*(?:::\s*<[^>]*>)?\s*\(")


def _patron_nombre(nombre: str):
    return re.compile(r"(?<![\w:.])" + re.escape(nombre)
                      + r"\s*(?:::\s*<[^>]*>)?\s*\(")


def _patron_alias(alias: str, funcion: str):
    return re.compile(r"(?<![\w:])" + re.escape(alias) + r"\s*::\s*"
                      + re.escape(funcion) + r"\s*(?:::\s*<[^>]*>)?\s*\(")


def _codigo(lineas: list[str], numero: int) -> str:
    if 1 <= numero <= len(lineas):
        return lineas[numero - 1].strip()[:160]
    return ""


def analizar(repo: Path, ruta_obj: str, funcion: str, lista: list[str]) -> dict:
    """Quién importa el módulo de `ruta_obj` y, si hay `funcion`, quién la llama.

    Solo se miran los archivos del mismo paquete (mismo Cargo.toml). Sin modelo,
    sin red y sin ejecutar cargo.
    """
    repo = Path(repo)
    ruta_obj = str(ruta_obj).replace("\\", "/")
    if ruta_obj.startswith("./"):
        ruta_obj = ruta_obj[2:]
    resultado = {"importan": [], "llaman": [], "pruebas": [], "sin_verificar": []}

    raiz_obj = _raiz_crate(repo, ruta_obj)
    paquete = _nombre_paquete(raiz_obj)
    modulo_obj = _ruta_modulo(ruta_obj, raiz_obj, repo)
    objetivo = modulo_obj.split("::")
    patron_ruta = _patron_ruta(_prefijos(modulo_obj, paquete))

    rels = {str(r).replace("\\", "/") for r in lista if str(r).endswith(EXTENSIONES)}
    rels.add(ruta_obj)
    fuentes = {}
    infos = {}
    sin_verificar = []

    for rel in sorted(rels):
        raiz = _raiz_crate(repo, rel)
        if raiz.resolve() != raiz_obj.resolve():
            continue
        try:
            original = (repo / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        limpia = _limpiar(original)
        modulo = _ruta_modulo(rel, raiz, repo).split("::")
        info = _usos(limpia, modulo, paquete, objetivo)
        # Ruta completa sin use: crate::a::b::x( o mi_crate::a::b::x(
        info["rutas"] = []
        if patron_ruta:
            for n, texto_linea in enumerate(limpia.split("\n"), 1):
                if n in info["lineas_use"]:
                    continue
                for m in patron_ruta.finditer(texto_linea):
                    info["importa"] = True
                    info["rutas"].append((n, m.group(1)))
                    if info["linea"] is None or n < info["linea"]:
                        info["linea"] = n
        fuentes[rel] = (original, limpia, original.splitlines())
        infos[rel] = info
        sin_verificar.extend(_macros(rel, limpia, modulo_obj))

    for rel in sorted(infos):
        info = infos[rel]
        if rel != ruta_obj and info["importa"]:
            resultado["importan"].append({"archivo": rel, "linea": info["linea"]})

    if funcion:
        patron_def = re.compile(r"\bfn\s+" + re.escape(funcion) + r"\b")
        for rel in sorted(infos):
            if rel == ruta_obj:
                continue
            info = infos[rel]
            if not info["importa"]:
                continue
            _, limpia, lineas = fuentes[rel]
            puestas = set()
            for n, nombre in info["rutas"]:
                if nombre == funcion and n not in info["lineas_use"] and n not in puestas:
                    puestas.add(n)
                    resultado["llaman"].append(
                        {"archivo": rel, "linea": n, "codigo": _codigo(lineas, n)})
            patrones = [_patron_alias(a, funcion) for a in sorted(info["aliases"])]
            nombres = set(info["nombres"])
            if info["comodin"]:
                nombres.add(funcion)
            patrones += [_patron_nombre(x) for x in sorted(nombres)]
            for n, texto_linea in enumerate(limpia.split("\n"), 1):
                if n in puestas or n in info["lineas_use"]:
                    continue
                if patron_def.search(texto_linea):
                    continue
                if any(p.search(texto_linea) for p in patrones):
                    puestas.add(n)
                    resultado["llaman"].append(
                        {"archivo": rel, "linea": n, "codigo": _codigo(lineas, n)})

        # En el propio archivo objetivo, dentro de #[cfg(test)] mod tests con
        # `use super::*;`, la llamada directa también cuenta (es su prueba).
        info_obj = infos.get(ruta_obj)
        if info_obj is not None:
            texto = fuentes[ruta_obj][1]
            region = _region_test(texto)
            if region:
                ini, fin = region
                partes = texto.split("\n")[ini - 1:fin]
                if re.search(r"use\s+super\s*::\s*\*", "\n".join(partes)):
                    patron = _patron_nombre(funcion)
                    lineas = fuentes[ruta_obj][2]
                    for n in range(ini, fin + 1):
                        if n in info_obj["lineas_use"]:
                            continue
                        texto_linea = partes[n - ini] if n - ini < len(partes) else ""
                        if patron_def.search(texto_linea):
                            continue
                        if patron.search(texto_linea):
                            resultado["llaman"].append(
                                {"archivo": ruta_obj, "linea": n,
                                 "codigo": _codigo(lineas, n)})

    resultado["importan"].sort(key=lambda x: (x["archivo"], x["linea"]))
    resultado["llaman"].sort(key=lambda x: (x["archivo"], x["linea"]))

    vistas = set()
    for x in resultado["importan"] + resultado["llaman"]:
        rel = x["archivo"]
        if rel in vistas:
            continue
        fuente = fuentes.get(rel, ("", "", []))[0]
        if es_prueba(rel, fuente):
            vistas.add(rel)
            resultado["pruebas"].append(rel)
    resultado["pruebas"].sort()
    resultado["sin_verificar"] = sorted(set(sin_verificar))
    return resultado
