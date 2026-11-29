"""Grafo de símbolos de un proyecto propio, armado con Graphify sobre un espejo.

Graphify (uvx) recorre el código y deja `graphify-out/graph.json` con nodos
(símbolos) y enlaces (llamadas). Aquí se corre SIEMPRE sobre una copia espejo
en `datos/grafos`, nunca dentro del repo del dueño: así no se le ensucia el
árbol ni se le crean carpetas. El espejo conserva la caché de Graphify y, por
tanto, la segunda pasada es incremental.

Dos usos:
  - `esquema(repo, archivos)`: firmas reales (con su línea) de los archivos
    que va a tocar un encargo, y quién las usa desde otros archivos.
  - `validar_guia(repo)`: qué entradas de `.neutron/guia/GUIA.md` siguen en su
    línea, cuáles se movieron y cuáles ya no existen.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import procesos
from .config import DATOS

CARPETA = DATOS / "grafos"
_FUENTE = "fuente"
_SALIDA = "graphify-out"
_GRAFO = "graph.json"
_UVX_PAQUETE = "graphifyy==0.9.112"
NO_FIRMA = ('"""', "'''", '"', "'", "#", "//", "/*", "*", "<!--")   # líneas que no son una firma

# (espejo, mtime del graph.json) -> índice ya cargado.
_MEMORIA = {}
_ULTIMO_MOTIVO = ""


def motivo() -> str:
    """Por qué falló el último `armar` (vacío si salió bien)."""
    return _ULTIMO_MOTIVO


def _fallo(texto):
    global _ULTIMO_MOTIVO
    _ULTIMO_MOTIVO = texto
    return None


def espejo_de(repo) -> Path:
    """Carpeta del espejo para un repo: nombre + hash corto de su ruta real."""
    ruta = Path(repo).resolve()
    huella = hashlib.sha1(str(ruta).lower().encode()).hexdigest()[:8]
    return CARPETA / f"{ruta.name}-{huella}"


def _uvx():
    """Ruta de uvx, o None si no está instalado."""
    encontrado = shutil.which("uvx")
    if encontrado:
        return encontrado
    casa = Path.home() / ".local" / "bin" / "uvx.exe"
    return str(casa) if casa.is_file() else None


def _ruta(valor) -> str:
    """Ruta relativa con '/' y sin './' delante, como la usa el grafo."""
    texto = str(valor or "").replace("\\", "/")
    while texto.startswith("./"):
        texto = texto[2:]
    return texto.lstrip("/")


def _linea(valor) -> int:
    """'L153' -> 153; lo que no traiga línea -> 0."""
    encontrado = re.search(r"(\d+)", str(valor or ""))
    return int(encontrado.group(1)) if encontrado else 0


def _nombre(label) -> str:
    """'encolar()' -> 'encolar'; '.procesar()' -> 'procesar'."""
    texto = str(label or "").strip()
    if texto.endswith("()"):
        texto = texto[:-2]
    return texto.lstrip(".").strip()


def _listar(repo) -> list:
    """Archivos versionados del repo (rutas con '/' relativas a repo)."""
    # También lo que aún no tiene commit pero no está ignorado (un proyecto real, 2026-11: 10 .py nuevos sin commit): el
    # grafo es del código como está hoy, no del último commit.
    resultado = procesos.correr(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120,
    )
    if resultado.returncode != 0:
        raise RuntimeError((resultado.stderr or "git ls-files falló").strip()[:300])
    return [_ruta(parte) for parte in resultado.stdout.split("\0") if parte]


def _borrar_sobrantes(fuente: Path, vigentes: set):
    """Quita del espejo lo que ya no está en el repo (sin tocar graphify-out)."""
    for actual, carpetas, archivos in os.walk(fuente):
        carpeta = Path(actual)
        if carpeta != fuente and carpeta.name == _SALIDA:
            carpetas[:] = []
            continue
        for nombre in archivos:
            ruta = (carpeta / nombre).relative_to(fuente).as_posix()
            if ruta not in vigentes:
                try:
                    (carpeta / nombre).unlink()
                except OSError:
                    pass
    # Carpetas vacías que quedaron de archivos borrados.
    for actual, carpetas, archivos in os.walk(fuente, topdown=False):
        carpeta = Path(actual)
        if carpeta == fuente or carpeta.name == _SALIDA:
            continue
        try:
            if not any(carpeta.iterdir()):
                carpeta.rmdir()
        except OSError:
            pass


def sincronizar(repo) -> Path:
    """Copia el repo (solo archivos versionados) al espejo. Nunca escribe en repo."""
    repo = Path(repo).resolve()
    espejo = espejo_de(repo)
    fuente = espejo / _FUENTE

    relativas = _listar(repo)
    vigentes = set(relativas)

    for relativa in relativas:
        origen = repo / relativa
        destino = fuente / relativa
        if not origen.is_file():
            continue
        try:
            igual = (
                destino.is_file()
                and destino.stat().st_size == origen.stat().st_size
                and destino.stat().st_mtime_ns == origen.stat().st_mtime_ns
            )
        except OSError:
            igual = False
        if not igual:
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origen, destino)

    if fuente.is_dir():
        _borrar_sobrantes(fuente, vigentes)
    return espejo


def _cargar(espejo: Path):
    """Lee graph.json y lo deja en el índice que usan esquema y validar_guia."""
    candidatos = [espejo / _FUENTE / _SALIDA / _GRAFO, espejo / _SALIDA / _GRAFO]
    salida = next((ruta for ruta in candidatos if ruta.is_file()), None)
    if salida is None:
        return _fallo("Graphify no dejó graph.json en el espejo")
    clave = (str(espejo), salida.stat().st_mtime_ns)
    if clave in _MEMORIA:
        return _MEMORIA[clave]

    try:
        datos = json.loads(salida.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError) as exc:
        return _fallo(f"No pude leer graph.json: {exc}")

    nodos = datos.get("nodes") or []
    enlaces = datos.get("links") or []
    por_id = {}
    simbolos = {}
    for nodo in nodos:
        nombre = _nombre(nodo.get("label"))
        ruta = _ruta(nodo.get("source_file"))
        linea = _linea(nodo.get("source_location"))
        if nodo.get("id") is not None:
            por_id[str(nodo["id"])] = (ruta, nombre, linea)
        if ruta and nombre and linea:
            lista = simbolos.setdefault(ruta, [])
            if (nombre, linea) not in lista:
                lista.append((nombre, linea))
    for lista in simbolos.values():
        lista.sort(key=lambda par: par[1])

    llamadas = []
    for enlace in enlaces:
        if enlace.get("relation") not in ("calls", "indirect_call"):
            continue
        origen = por_id.get(str(enlace.get("source")), ("", "", 0))
        destino = por_id.get(str(enlace.get("target")), ("", "", 0))
        origen_ruta = _ruta(enlace.get("source_file")) or origen[0]
        origen_nombre = origen[1]
        origen_linea = _linea(enlace.get("source_location")) or origen[2]
        if not (origen_ruta and destino[0] and destino[1]):
            continue
        llamadas.append(
            (origen_ruta, origen_linea, origen_nombre, destino[0], destino[1])
        )

    indice = {"simbolos": simbolos, "llamadas": llamadas, "nodos": len(nodos)}

    for vieja in [k for k in _MEMORIA if k[0] == clave[0]]:
        _MEMORIA.pop(vieja, None)
    _MEMORIA[clave] = indice
    return indice


def armar(repo):
    """Sincroniza el espejo, corre Graphify y devuelve el índice (o None)."""
    global _ULTIMO_MOTIVO
    _ULTIMO_MOTIVO = ""
    repo = Path(repo)
    try:
        espejo = sincronizar(repo)
    except (OSError, RuntimeError) as exc:
        return _fallo(f"No pude sincronizar el espejo: {exc}")

    uvx = _uvx()
    if not uvx:
        return _fallo(
            "No encuentro uvx (viene con uv): sin él no puedo correr Graphify. "
            "Instala uv y vuelve a intentar."
        )

    fuente = espejo / _FUENTE
    if not fuente.is_dir():
        return _fallo("El espejo quedó vacío: el repo no tiene archivos versionados")

    args = [uvx, "--from", _UVX_PAQUETE, "graphify", "update", ".", "--no-cluster"]
    entorno = dict(os.environ)
    # GIT_CEILING_DIRECTORIES: el espejo vive dentro de la carpeta de Neutron; sin el techo, Graphify le preguntaba a git
    # el commit y anotaba el de NEUTRON en el informe de otro proyecto (medido con un proyecto real, 2026-11).
    entorno.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "GIT_CEILING_DIRECTORIES": str(espejo)})
    try:
        resultado = procesos.correr(
            args,
            cwd=str(fuente),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=600,
            env=entorno,
        )
    except subprocess.TimeoutExpired:
        return _fallo("Graphify tardó más de 10 minutos y lo cancelé")
    except OSError as exc:
        return _fallo(f"No pude lanzar Graphify: {exc}")

    if resultado.returncode != 0:
        cola = (resultado.stderr or resultado.stdout or "").strip()[-400:]
        return _fallo(f"Graphify falló ({resultado.returncode}): {cola}")
    return _cargar(espejo)


def _leer_lineas(repo: Path, ruta: str):
    try:
        return (repo / ruta).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def _usos(g, archivo, limite=5):
    vistos = []
    for origen_ruta, origen_linea, origen_nombre, destino_ruta, _ in g.get("llamadas", []):
        if destino_ruta != archivo or origen_ruta == archivo or not origen_ruta:
            continue
        texto = f"{origen_ruta}:{origen_linea} {origen_nombre}".strip()
        if texto not in vistos:
            vistos.append(texto)
        if len(vistos) >= limite:
            break
    return vistos


def esquema(repo, archivos, maximo=2500, g=None) -> str:
    """Firmas reales (con línea) de `archivos`, y quién las usa desde otros.

    Sirve para encargos: hasta un modelo pequeño ve la línea exacta y no
    rompe firmas sin darse cuenta.
    """
    repo = Path(repo)
    if g is None:
        g = armar(repo)
    if not g:
        return ""

    simbolos = g.get("simbolos") or {}
    lineas = ["ESQUEMA (del código actual; no cambies estas firmas sin decirlo):"]
    for archivo in archivos:
        ruta = _ruta(archivo)
        if not ruta or not (repo / ruta).is_file():
            continue
        lista = simbolos.get(ruta)
        if not lista:
            continue
        codigo = _leer_lineas(repo, ruta)
        lineas.append(f"- {ruta}")
        vistas = set()
        for nombre, numero in lista:
            real = codigo[numero - 1] if 0 < numero <= len(codigo) else ""
            # Graphify también marca los docstrings y comentarios (relación rationale_for): no son firmas.
            if numero in vistas or not real.strip() or real.lstrip().startswith(NO_FIRMA):
                continue
            vistas.add(numero)
            lineas.append(f"  L{numero} {real.rstrip()[:140]}")
        usos = _usos(g, ruta)
        if usos:
            lineas.append("  lo usan: " + " · ".join(usos))

    texto = "\n".join(lineas)
    if maximo and len(texto) > maximo:
        texto = texto[:maximo].rstrip() + "\n(…más en el grafo)"
    return texto


_RE_ENTRADA = re.compile(r"^-\s+(.+)$")
_RE_COMMIT = re.compile(r"#\s*Gu[ií]a del proyecto \(commit ([^)]*)\)")


def _entrada_guia(linea: str):
    """'nombre — qué hace — ruta:153 [m]' -> (nombre, ruta, línea) o None."""
    encontrado = _RE_ENTRADA.match(linea.strip())
    if not encontrado:
        return None
    partes = [parte.strip() for parte in encontrado.group(1).split(" — ")]
    if len(partes) < 3:
        return None
    nombre = partes[0]
    donde = partes[-1].replace(" [m]", "").strip()
    if ":" not in donde:
        return None
    ruta, _, numero = donde.rpartition(":")
    if not numero.strip().isdigit() or not ruta.strip():
        return None
    corto = nombre.split(".")[-1].strip()
    if not corto:
        return None
    return corto, _ruta(ruta.strip()), int(numero.strip())


def validar_guia(repo, g=None) -> dict:
    """Compara GUIA.md con el grafo: igual, movida, no_existe, sin_grafo."""
    repo = Path(repo)
    vacio = {
        "total": 0,
        "igual": 0,
        "movida": 0,
        "no_existe": 0,
        "sin_grafo": 0,
        "ejemplos": {"igual": [], "movida": [], "no_existe": [], "sin_grafo": []},
        "commit_guia": "",
    }
    guia = repo / ".neutron" / "guia" / "GUIA.md"
    try:
        texto = guia.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return vacio

    if g is None:
        g = armar(repo)
    simbolos = (g or {}).get("simbolos") or {}

    resultado = dict(vacio)
    resultado["ejemplos"] = {estado: [] for estado in vacio["ejemplos"]}
    commit = _RE_COMMIT.search(texto)
    resultado["commit_guia"] = (commit.group(1).strip() if commit else "")

    for linea in texto.splitlines():
        entrada = _entrada_guia(linea)
        if not entrada:
            continue
        nombre, ruta, numero = entrada
        resultado["total"] += 1
        candidatos = simbolos.get(ruta)
        donde = f"{nombre} {ruta}:{numero}"
        if not candidatos:
            estado = "sin_grafo"
            detalle = donde
        else:
            numeros = [l for n, l in candidatos if n == nombre]
            if not numeros:
                estado = "no_existe"
                detalle = donde
            elif numero in numeros:
                estado = "igual"
                detalle = donde
            else:
                nueva = min(numeros, key=lambda l: abs(l - numero))
                estado = "movida"
                detalle = f"{donde} → {nueva}"
        resultado[estado] += 1
        if len(resultado["ejemplos"][estado]) < 8:
            resultado["ejemplos"][estado].append(detalle)
    return resultado


def texto_validacion(r) -> str:
    """Resumen corto y legible de `validar_guia`."""
    if not r or not r.get("total"):
        return "La guía no tiene entradas con línea (o no existe)."
    partes = [
        f"Guía ({r.get('commit_guia') or 'sin commit'}): {r['total']} entradas con línea.",
        f"{r['igual']} en su línea · {r['movida']} movidas · "
        f"{r['no_existe']} ya no existen · {r['sin_grafo']} sin grafo.",
    ]
    for estado in ("movida", "no_existe"):
        for ejemplo in r.get("ejemplos", {}).get(estado, [])[:3]:
            partes.append(f"  {estado}: {ejemplo}")
    if r.get("movida"):
        partes.append("Si hay movidas: guia_armar las corrige.")
    return "\n".join(partes)


# ---------------------------------------------------------------------------------------------------------------------
# El árbol de cómo funciona un proyecto (pedido del dueño, 2026-11, probado con un proyecto real): por ARCHIVO, no por función.
# Medido en un proyecto real: Graphify vio 80 de 106 imports reales entre archivos (0 inventados) porque no ve los `import`
# dentro de funciones, que ese proyecto usa mucho. Por eso los imports de Python salen del AST (exactos) y Graphify aporta
# las llamadas entre archivos y los demás lenguajes.

ENTRADA = re.compile(r"if\s+__name__\s*==\s*['\"]__main__['\"]")

# Recursos que usa un archivo: datos que abre, librerías que importa y servicios a los que se conecta.
_RE_DATO = re.compile(
    r"""["']([^"'\n]{1,240}?\.(?:xlsx|xlsm|xls|csv|html?|h5|hdf5|txt|md|json|parquet|sqlite|db))["']""",
    re.I,
)
_RE_URL = re.compile(r"""https?://([^/\s"'<>()\\]+)""", re.I)
_RE_PY_BAT = re.compile(r"""["']?([^"'\s<>&|]+\.py)["']?""", re.I)
_RE_ABSOLUTA = re.compile(r"^(?:[A-Za-z]:[/\\]|[/\\])")
_RE_COMENTARIO_BAT = re.compile(r"^(?:rem(?:\s|$)|::)", re.I)
_NO_ARCHIVO = "()[]{}%*?<>|"    # lo que delata un trozo de f-string o una plantilla, no un nombre


def _normalizar_dato(valor: str) -> str:
    """Una ruta de datos como se compara aquí: barras normales y sin el './' del principio."""
    valor = valor.replace("\\", "/").strip()
    while valor.startswith("./"):
        valor = valor[2:]
    return valor


def _dentro(repo: Path, candidato: Path) -> bool:
    """¿`candidato` resuelto queda dentro de `repo`? (una ruta absoluta solo es interna si cae aquí)."""
    try:
        candidato = candidato.resolve()
        base = repo.resolve()
    except (OSError, ValueError):
        return False
    return candidato == base or base in candidato.parents


def _parece_archivo(valor: str) -> bool:
    """¿El texto parece un nombre de archivo y no un trozo de plantilla o una frase?"""
    if not valor or any(c in valor for c in _NO_ARCHIVO):
        return False
    nombre = valor.replace("\\", "/").rsplit("/", 1)[-1]
    tallo = nombre.rsplit(".", 1)[0]
    return any(c.isalnum() for c in tallo)


def _por_nombre(valor: str, listado: list):
    """La ruta del proyecto cuyo nombre de archivo coincide con `valor` (sin carpeta ni mayúsculas), o None."""
    valor = _normalizar_dato(valor)
    if not valor:
        return None
    bajo = valor.lower()
    for ruta in listado:
        if ruta.lower() == bajo:
            return ruta
    base = bajo.rsplit("/", 1)[-1]
    iguales = [ruta for ruta in listado if ruta.rsplit("/", 1)[-1].lower() == base]
    return iguales[0] if len(iguales) == 1 else None


def _interna(repo: Path, valor: str, listado: list):
    """La ruta interna a la que corresponde `valor` (exacta o por nombre único), o None."""
    valor = _normalizar_dato(valor)
    if not valor:
        return None
    bajo = valor.lower()
    for ruta in listado:
        if ruta.lower() == bajo:
            return ruta
    try:
        candidato = repo / valor
        if candidato.is_file() and _dentro(repo, candidato):
            return valor
    except (OSError, ValueError):
        pass
    return _por_nombre(valor, listado)


def _resolver_dato(repo: Path, valor: str, listado: list):
    """Una ruta de datos como {'ruta': ..., 'externo': ...}; None si es basura de f-string.

    Una ruta absoluta es externa siempre, salvo que al resolverla quede dentro del repo. Un nombre suelto se
    busca por nombre en todo el proyecto (`render_template('index.html')` -> templates/index.html). De una frase
    que termina en extensión solo se conserva la última palabra («NO está en usuarios.xlsx» -> usuarios.xlsx).
    """
    valor = _normalizar_dato(valor)
    if not valor or "\n" in valor or "\t" in valor or any(c in valor for c in _NO_ARCHIVO):
        return None
    if _RE_ABSOLUTA.match(valor):
        try:
            externo = not _dentro(repo, Path(valor))
        except (OSError, ValueError):
            externo = True
        return {"ruta": valor, "externo": externo} if _parece_archivo(valor) else None
    interna = _interna(repo, valor, listado)
    if interna:
        return {"ruta": interna, "externo": False}
    if " " in valor:
        ultimo = valor.rsplit(None, 1)[-1]
        if not _parece_archivo(ultimo):
            return None
        return _resolver_dato(repo, ultimo, listado)
    return {"ruta": valor, "externo": True} if _parece_archivo(valor) else None


def _recursos(repo: Path, archivos: list, textos: dict, listado: list):
    """Datos (con interno/externo) y dominios de red que aparecen en el código de cada archivo."""
    datos, servicios = {}, {}
    for ruta in archivos:
        vistos = {}
        for hallado in _RE_DATO.finditer(textos[ruta]):
            valor = hallado.group(1)
            if "://" in valor or valor.lower().startswith(("http:", "https:", "mailto:")):
                continue
            item = _resolver_dato(repo, valor, listado)
            if not item:
                continue
            # Si el mismo recurso aparece como interno y como externo, gana el interno.
            antes = vistos.get(item["ruta"])
            if antes is not None and not antes["externo"]:
                continue
            vistos[item["ruta"]] = item
        # Primero los internos y después los externos, como en la sección que se lee.
        datos[ruta] = sorted(vistos.values(), key=lambda d: (d["externo"], d["ruta"]))
        dominios = set()
        for hallado in _RE_URL.finditer(textos[ruta]):
            dominio = hallado.group(1).strip().lower().rstrip(".,;:")
            if "@" in dominio:      # usuario:clave@host
                dominio = dominio.rsplit("@", 1)[-1]
            if dominio:
                dominios.add(dominio)
        servicios[ruta] = sorted(dominios)
    return datos, servicios


def _librerias(repo: Path, archivos: list) -> dict:
    """Librerías externas que importa cada archivo: ni la biblioteca estándar ni módulos del proyecto."""
    import ast
    import sys
    propios = {nombre.split(".")[0] for nombre in _modulos(archivos)}
    estandar = set(getattr(sys, "stdlib_module_names", ())) | set(sys.builtin_module_names)
    salida = {}
    for ruta in archivos:
        nombres = set()
        try:
            arbol = ast.parse((repo / ruta).read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError, ValueError):
            salida[ruta] = []
            continue
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.Import):
                nombres |= {a.name.split(".")[0] for a in nodo.names}
            elif isinstance(nodo, ast.ImportFrom) and not nodo.level and nodo.module:
                nombres.add(nodo.module.split(".")[0])
        salida[ruta] = sorted(n for n in nombres
                              if n and n not in estandar and n not in propios and n != "__future__")
    return salida


def _lanzados_bat(repo: Path, listado: list, archivos: list) -> dict:
    """{'x.bat': ['app.py']}: los .py que cada .bat/.cmd del proyecto lanza (también son entradas).

    Se lee línea por línea, se saltan los comentarios (REM y ::) y cualquier palabra que termine en `.py` se
    resuelve por nombre contra los .py del proyecto, venga entre comillas o como «%~dp0App.py».
    """
    lanzados = {}
    for ruta in listado:
        if not ruta.lower().endswith((".bat", ".cmd")):
            continue
        try:
            lineas = (repo / ruta).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        destinos = []
        for linea in lineas:
            limpia = linea.strip()
            if not limpia or _RE_COMENTARIO_BAT.match(limpia):
                continue
            for hallado in _RE_PY_BAT.finditer(limpia):
                # «%~dp0App.py» es la carpeta del .bat, no parte del nombre.
                token = re.sub(r"^%~[A-Za-z]*\d*", "", _normalizar_dato(hallado.group(1)))
                destino = _por_nombre(token, archivos)
                if destino and destino not in destinos:
                    destinos.append(destino)
        if destinos:
            lanzados[ruta] = destinos
    return lanzados


def _modulos(archivos: list) -> dict:
    """Nombre importable -> ruta: 'lesli_config' y 'paquete.modulo' (y 'paquete' para su __init__.py)."""
    salida = {}
    for ruta in archivos:
        punto = ruta[:-3].replace("/", ".")
        if punto.endswith(".__init__"):
            punto = punto[: -len(".__init__")]
        salida.setdefault(punto, ruta)
        salida.setdefault(punto.rsplit(".", 1)[-1], ruta)
    return salida


def _imports_ast(repo: Path, archivos: list) -> set:
    """(archivo, archivo que importa) con TODOS los import de Python, también los que van dentro de funciones."""
    import ast
    modulos, pares = _modulos(archivos), set()
    for ruta in archivos:
        try:
            arbol = ast.parse((repo / ruta).read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError, ValueError):
            continue
        carpeta = ruta.rsplit("/", 1)[0].replace("/", ".") if "/" in ruta else ""
        for nodo in ast.walk(arbol):
            opciones = []   # por cada nombre importado, de lo más preciso a lo más general
            if isinstance(nodo, ast.Import):
                opciones = [[a.name, a.name.split(".")[0]] for a in nodo.names]
            elif isinstance(nodo, ast.ImportFrom):
                base = nodo.module or ""
                if nodo.level:   # relativo: desde la carpeta del archivo
                    partes = carpeta.split(".") if carpeta else []
                    if nodo.level > 1:
                        partes = partes[: len(partes) - (nodo.level - 1)]
                    base = ".".join([p for p in partes if p] + ([base] if base else []))
                # «from pkg import datos» es pkg/datos.py si existe; si no (una función o clase), pkg mismo.
                opciones = [[f"{base}.{a.name}" if base else a.name, base, base.split(".")[0]] for a in nodo.names]
            for nombres in opciones:
                destino = next((modulos[n] for n in nombres if n and n in modulos), None)
                if destino and destino != ruta:
                    pares.add((ruta, destino))
    return pares


def _descripciones(repo: Path, archivos: list) -> dict:
    """Qué hace cada archivo: la guía de teléfono si la tiene; si no, la primera línea de su docstring."""
    import ast
    salida = {}
    guia = repo / ".neutron" / "guia" / "GUIA.md"
    try:
        for linea in guia.read_text(encoding="utf-8", errors="replace").splitlines():
            partes = linea[2:].split(" — ") if linea.startswith("- ") else []
            ruta = partes[-1].replace(" [m]", "").strip() if len(partes) >= 3 else ""
            if ruta in archivos:
                que = " — ".join(partes[1:-1]).strip()
                nombre = ruta.rsplit("/", 1)[-1]
                que = re.sub(r"^" + re.escape(nombre) + r"\s+—\s+", "", que, flags=re.I).strip()
                if que and que != "?":
                    salida[ruta] = que[:110]
    except OSError:
        pass
    for ruta in archivos:
        if ruta in salida:
            continue
        try:
            doc = ast.get_docstring(ast.parse((repo / ruta).read_text(encoding="utf-8", errors="replace"))) or ""
        except (OSError, SyntaxError, ValueError):
            doc = ""
        if doc.strip():
            salida[ruta] = doc.strip().splitlines()[0][:110]
    # «lesli_desercion.py — Ausentismo…»: el nombre ya va delante en el árbol.
    return {r: re.sub(r"^" + re.escape(r.rsplit("/", 1)[-1]) + r"\s*[—–-]+\s*", "", t, flags=re.I) or t
            for r, t in salida.items()}


def mapa(repo, g=None):
    """El mapa por archivo: quién usa a quién (import del AST + llamadas de Graphify), las entradas (por donde
    arranca, también lo que lanza un .bat), el núcleo (lo usan 3 o más), los sueltos (nadie los usa ni usan a
    nadie) y los recursos que toca cada uno: datos (internos o externos), librerías externas y dominios de red.
    None si falla."""
    repo = Path(repo)
    if g is None:
        g = armar(repo)
    try:
        listado = _listar(repo)
        archivos = sorted(r for r in listado if r.endswith(".py") and (repo / r).is_file())
    except (OSError, RuntimeError) as exc:
        return _fallo(f"No pude listar el proyecto: {exc}")
    importa = _imports_ast(repo, archivos)
    llama = {(o, d) for o, _, _, d, _ in (g or {}).get("llamadas", [])
             if o != d and o in archivos and d in archivos}
    usa = {r: set() for r in archivos}
    usado_por = {r: set() for r in archivos}
    for o, d in importa | llama:
        usa[o].add(d)
        usado_por[d].add(o)
    texto = {r: (repo / r).read_text(encoding="utf-8", errors="replace") for r in archivos}
    lanzados = _lanzados_bat(repo, listado, archivos)
    arrancados = {destino for destinos in lanzados.values() for destino in destinos}
    entradas = [r for r in archivos
                if ENTRADA.search(texto[r]) or r in arrancados or (usa[r] and not usado_por[r])]
    nucleo = sorted((r for r in archivos if len(usado_por[r]) >= 3), key=lambda r: -len(usado_por[r]))
    sueltos = [r for r in archivos if not usa[r] and not usado_por[r] and r not in entradas]
    datos, servicios = _recursos(repo, archivos, texto, listado)
    return {"proyecto": repo.name, "archivos": archivos, "usa": {k: sorted(v) for k, v in usa.items()},
            "usado_por": {k: sorted(v) for k, v in usado_por.items()}, "entradas": entradas, "nucleo": nucleo,
            "sueltos": sueltos, "descripcion": _descripciones(repo, archivos),
            "datos": datos, "librerias": _librerias(repo, archivos), "servicios": servicios,
            "lanzados": lanzados,
            "conexiones": len(importa | llama), "solo_llamadas": len(llama - importa),
            "lineas": {r: texto[r].count("\n") + 1 for r in archivos}, "nodos": (g or {}).get("nodos", 0)}


def _rama(m: dict, ruta: str, nivel: int, vistos: set, maximo: int) -> list:
    sangria = "  " * nivel
    que = m["descripcion"].get(ruta, "")
    usan = len(m["usado_por"][ruta])
    linea = f"{sangria}- **{ruta}**" + (f" — {que}" if que else "") + (f" · lo usan {usan}" if usan > 1 else "")
    if ruta in vistos:
        return [linea + (" · (se abre más arriba)" if m["usa"][ruta] else "")]
    vistos.add(ruta)
    salida = [linea]
    if nivel < maximo:
        for hijo in m["usa"][ruta]:
            salida += _rama(m, hijo, nivel + 1, vistos, maximo)
    elif m["usa"][ruta]:
        salida.append(f"{sangria}  - … y {len(m['usa'][ruta])} más")
    return salida


def _datos_en_texto(items: list) -> str:
    """«datos/x.csv (interno), data/externo.csv (externo)» para la sección en Markdown."""
    partes = []
    for item in items:
        if isinstance(item, dict):
            ruta = item.get("ruta", "?")
            partes.append(f"{ruta} ({'externo' if item.get('externo') else 'interno'})")
        else:
            partes.append(str(item))
    return ", ".join(partes)


def _lanzados_de(m: dict) -> set:
    """Los .py que arranca un .bat, sin importar que `lanzados` sea dict (nuevo) o lista (mapa viejo)."""
    lanzados = m.get("lanzados") or {}
    if isinstance(lanzados, dict):
        return {destino for destinos in lanzados.values() for destino in destinos}
    return set(lanzados)


def _seccion_recursos(m: dict) -> list:
    """Un bloque por archivo con los datos que toca, sus librerías externas y sus servicios de red."""
    arrancados = _lanzados_de(m)
    salida = []
    for ruta in m.get("archivos", []):
        datos = (m.get("datos") or {}).get(ruta) or []
        librerias = (m.get("librerias") or {}).get(ruta) or []
        servicios = (m.get("servicios") or {}).get(ruta) or []
        if not (datos or librerias or servicios):
            continue
        salida += [f"### {ruta}", ""]
        if datos:
            salida.append(f"- Datos: {_datos_en_texto(datos)}")
        if librerias:
            salida.append(f"- Librerías externas: {', '.join(librerias)}")
        if servicios:
            salida.append(f"- Servicios de red: {', '.join(servicios)}")
        if ruta in arrancados:
            salida.append("- Lo arranca un .bat del proyecto")
        salida.append("")
    return salida


def texto_mapa(m: dict, profundidad: int = 3) -> str:
    """El árbol en Markdown: desde cada entrada, qué usa; el núcleo, los sueltos y los datos y recursos por archivo."""
    if not m:
        return f"No pude armar el mapa: {motivo()}"
    lineas = [f"# Cómo funciona {m['proyecto']}", "",
              f"{len(m['archivos'])} archivos Python · {m['conexiones']} conexiones entre ellos "
              f"({m['solo_llamadas']} vistas solo como llamada) · grafo de {m['nodos']} piezas. "
              "Imports del AST de Python (todos, también dentro de funciones) y llamadas de Graphify; sin modelo.",
              "", "## Por dónde arranca (entradas) y qué usa cada una", ""]
    alcanzados: set = set()
    for entrada in m["entradas"]:
        vistos: set = set()    # cada entrada es su propio árbol: lo repetido se marca solo dentro de ella
        lineas += _rama(m, entrada, 0, vistos, profundidad)
        alcanzados |= vistos
    lineas += ["", "## El núcleo: lo que más se usa", ""]
    for r in m["nucleo"]:
        lineas.append(f"- **{r}** — lo usan {len(m['usado_por'][r])}: " + ", ".join(m["usado_por"][r]))
    resto = [r for r in m["archivos"] if r not in alcanzados and r not in m["sueltos"]]
    if resto:
        lineas += ["", "## Usados, pero que ninguna entrada alcanza", ""]
        lineas += [f"- {r} — lo usan: {', '.join(m['usado_por'][r]) or 'nadie'}" for r in resto]
    if m["sueltos"]:
        lineas += ["", "## Sueltos: nadie los usa ni usan a nadie (scripts aparte o código que quedó)", ""]
        lineas += [f"- {r} ({m['lineas'][r]} líneas)" + (f" — {m['descripcion'][r]}" if r in m["descripcion"] else "")
                   for r in m["sueltos"]]
    recursos = _seccion_recursos(m)
    if recursos:
        lineas += ["", "## Datos y recursos que toca cada archivo", ""] + recursos
    return "\n".join(lineas) + "\n"


_ESTILO = """:root{--fondo:#f4f1fa;--sup:#fbf9fe;--texto:#2b2540;--suave:#5a5272;--borde:#d3c8e6;--acento:#5b3fc0}
@media(prefers-color-scheme:dark){:root{--fondo:#161424;--sup:#221e33;--texto:#f2eefb;--suave:#b9b0d4;
--borde:#3f375c;--acento:#b39dff}}
body{margin:0;padding:24px 16px;background:var(--fondo);color:var(--texto);
font:15px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif}
main{max-width:1000px;margin:auto}section{background:var(--sup);border:1px solid var(--borde);
border-radius:12px;padding:16px 20px;margin:16px 0}h1{margin:0 0 4px}h2{font-size:17px;margin:0 0 8px}
ul{list-style:none;padding-left:18px;margin:2px 0}li{overflow-wrap:anywhere}
@media(max-width:520px){ul{padding-left:10px}section{padding:12px}}section>ul{padding-left:0}
summary{cursor:pointer}summary:focus-visible{outline:3px solid var(--acento)}.q{color:var(--suave)}
.n{font-size:12px;color:var(--acento);margin-left:6px}.ya{color:var(--suave)}p{color:var(--suave)}
h3{font-size:15px;margin:12px 0 4px}"""


def html_mapa(m: dict) -> str:
    """El mismo árbol como página local desplegable (sin red, día y noche)."""
    import html as _h

    def nodo(ruta, vistos, nivel):
        que = _h.escape(m["descripcion"].get(ruta, ""))
        usan = len(m["usado_por"][ruta])
        etiqueta = (f"<b>{_h.escape(ruta)}</b>" + (f" <span class=q>{que}</span>" if que else "")
                    + (f" <span class=n>lo usan {usan}</span>" if usan > 1 else ""))
        hijos = m["usa"][ruta]
        if ruta in vistos:
            return f"<li>{etiqueta}" + (" <span class=ya>· se abre más arriba</span>" if hijos else "") + "</li>"
        vistos.add(ruta)
        if not hijos:
            return f"<li>{etiqueta}</li>"
        abierto = " open" if nivel < 1 else ""
        return (f"<li><details{abierto}><summary>{etiqueta}</summary><ul>"
                + "".join(nodo(h, vistos, nivel + 1) for h in hijos) + "</ul></details></li>")

    arbol = "".join(nodo(e, set(), 0) for e in m["entradas"])
    nucleo = "".join(f"<li><b>{_h.escape(r)}</b> <span class=n>lo usan {len(m['usado_por'][r])}</span> "
                     f"<span class=q>{_h.escape(', '.join(m['usado_por'][r]))}</span></li>" for r in m["nucleo"])
    sueltos = "".join(f"<li>{_h.escape(r)} <span class=n>{m['lineas'][r]} líneas</span></li>" for r in m["sueltos"])

    def inverso(clave):
        """Recurso -> archivos que lo usan (y si es dato, interno o externo)."""
        indice = {}
        for ruta, items in (m.get(clave) or {}).items():
            for item in items:
                if isinstance(item, dict):
                    nombre = item.get("ruta", "?")
                    nota = "externo" if item.get("externo") else "interno"
                else:
                    nombre, nota = str(item), ""
                entrada = indice.setdefault(nombre, {"nota": nota, "archivos": []})
                entrada["archivos"].append(ruta)
        return indice

    def lista_recursos(titulo, indice):
        if not indice:
            return ""
        filas = []
        for nombre in sorted(indice):
            info = indice[nombre]
            nota = f" <span class=n>{info['nota']}</span>" if info["nota"] else ""
            usan = ", ".join(sorted(set(info["archivos"])))
            filas.append(f"<li><b>{_h.escape(nombre)}</b>{nota} "
                         f"<span class=q>lo usan: {_h.escape(usan)}</span></li>")
        return f"<h3>{titulo}</h3><ul>{''.join(filas)}</ul>"

    recursos = (lista_recursos("Datos", inverso("datos"))
                + lista_recursos("Librerías externas", inverso("librerias"))
                + lista_recursos("Servicios de red", inverso("servicios")))
    recursos = recursos or "<p>No se encontraron datos, librerías externas ni servicios.</p>"
    nombre = _h.escape(m["proyecto"])
    return ("<!doctype html><html lang=es><meta charset=utf-8><meta name=viewport content='width=device-width'>"
            f"<title>Cómo funciona {nombre}</title><style>{_ESTILO}</style><main>"
            f"<h1>Cómo funciona {nombre}</h1>"
            f"<p>{len(m['archivos'])} archivos Python · {m['conexiones']} conexiones · grafo de {m['nodos']} piezas. "
            "Abre cada archivo para ver qué usa. Hecho en este equipo, sin modelo.</p>"
            f"<section><h2>Por dónde arranca y qué usa</h2><ul>{arbol}</ul></section>"
            f"<section><h2>El núcleo: lo que más se usa</h2><ul>{nucleo}</ul></section>"
            f"<section><h2>Sueltos: nadie los usa ni usan a nadie</h2><ul>{sueltos or '<li>Ninguno</li>'}</ul>"
            "</section>"
            f"<section><h2>Datos y Recursos</h2>"
            "<p>Qué archivos de datos toca cada uno, qué librerías externas usa y a qué servicios de red se conecta."
            " Un dato es interno si está dentro del proyecto y externo si apunta fuera.</p>"
            f"{recursos}</section></main></html>")


def escribir_mapa(repo, g=None):
    """Arma el mapa (con sus datos, librerías y servicios) y lo deja en <repo>/.neutron/mapa/ARBOL.md y
    ARBOL.html (carpeta que git ignora)."""
    repo = Path(repo)
    m = mapa(repo, g)
    if not m:
        return None
    carpeta = repo / ".neutron" / "mapa"
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "ARBOL.md").write_text(texto_mapa(m), encoding="utf-8")
    (carpeta / "ARBOL.html").write_text(html_mapa(m), encoding="utf-8")
    m["md"], m["html"] = str(carpeta / "ARBOL.md"), str(carpeta / "ARBOL.html")
    return m
