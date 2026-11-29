"""Encuentro entre equipos: cada equipo tiene su copia de Neutron (y de sus proyectos), y se ponen al día en
una carpeta del disco portátil, `<unidad>:\\Neutron-encuentro`. Nada se copia y pega encima de lo otro:

- El código viaja con git: cada repositorio tiene su copia «desnuda» en `repos\\<nombre>.git`. Sincronizar es
  traer (fusionar lo del otro equipo) y llevar (lo de este equipo). Si algo choca, no se trae nada y se dice
  qué: nunca se pisa trabajo. Lo que no tiene commit no viaja (se avisa).
- El tablero se fusiona por pendiente (`tablero.fusionar`), las memorias de Claude como siempre (gana la más
  reciente, el índice se une) y la bandeja y el contexto archivo por archivo, sin borrar nunca nada.

Lo de cada equipo no viaja: tareas, worktrees, .venv, llaves (.env), equipo.yaml. Los proyectos solo_local
solo viajan si su perfil dice `sincronizar: si` (por omisión se quedan).

Neutron-app.bat sincroniza al abrir (antes de setup: así llegan las dependencias nuevas) y al cerrar.
También: Sincronizar.bat, la herramienta MCP `sincronizar_equipos` y `python -m puente.encuentro`."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import memoria, procesos, registro, tablero
from . import privacidad as priv
from .config import CONFIG, RAIZ

CARPETA = "Neutron-encuentro"
MARCA = "encuentro.txt"
REMOTO = "encuentro"
GENERADOS = ("TABLERO.md",)  # se regeneran solos: un cambio de este equipo no debe frenar la fusión
PLANTILLA = RAIZ / "plantillas" / "encuentro"


def _conf() -> dict:
    return CONFIG.get("encuentro") or {}


def buscar() -> Path | None:
    """La carpeta del encuentro: la de equipo.yaml (encuentro.ruta) o la primera unidad que la tenga."""
    propia = _conf().get("ruta")
    if propia and (Path(propia) / MARCA).is_file():
        return Path(propia)
    unidades = os.listdrives() if hasattr(os, "listdrives") else [f"{l}:\\" for l in "DEFGHIJKLMNOPQRSTUVWXYZ"]
    for unidad in unidades:
        d = Path(unidad) / CARPETA
        try:
            if (d / MARCA).is_file():
                return d
        except OSError:
            continue
    return None


def crear(unidad: str) -> Path:
    """Prepara el encuentro en una unidad (p. ej. «E» o «E:»). No toca lo que ya haya."""
    d = Path(unidad.rstrip("\\/").rstrip(":") + ":\\") / CARPETA
    (d / "repos").mkdir(parents=True, exist_ok=True)
    (d / "datos").mkdir(exist_ok=True)
    if not (d / MARCA).exists():
        (d / MARCA).write_text(f"Encuentro de Neutron entre equipos. Creado el {registro.ahora()[:16]} desde "
                               f"{priv.equipo()}.\nNo borres esta carpeta: aquí se encuentran tus equipos.\n",
                               encoding="utf-8")
    _plantillas(d)
    _compartir(d)
    return d


def _compartir(d: Path) -> None:
    """Que la cuenta del otro equipo pueda modificar lo que deja esta. En un disco NTFS, cada equipo es «otro
    usuario» para el otro, y por omisión Usuarios solo puede crear (RX,W), no reemplazar ni borrar: git no podría
    mover una rama ni rehacerse tablero.json (medido en el disco portátil, 2026-11-05). Se da Modificar al grupo
    Usuarios (por su SID: el nombre cambia con el idioma) en esta carpeta y lo que se cree dentro."""
    procesos.correr(["icacls", str(d), "/grant", "*S-1-5-32-545:(OI)(CI)M", "/T", "/C", "/Q"],
                    capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _plantillas(d: Path) -> None:
    """El LEEME y el .bat que pone al día un equipo cuya copia aún no sabe encontrarse."""
    if PLANTILLA.is_dir():
        for f in PLANTILLA.iterdir():
            if f.is_file():
                shutil.copy2(f, d / f.name)


def repos() -> list[tuple[str, Path]]:
    """Neutron y los proyectos que viajan: los que son repositorio git, menos los excluidos (orq-sandbox se
    recrea en cada equipo) y los solo_local que no pidan `sincronizar: si`."""
    lista = [("orquestador", RAIZ)]
    excluir = set(_conf().get("excluir", ["orq-sandbox"]))
    for nombre, conf in priv.proyectos().items():
        ruta = Path(conf["ruta_abs"])
        if nombre in excluir or nombre == "orquestador" or ruta == RAIZ or not (ruta / ".git").is_dir():
            continue
        if conf.get("privacidad") == "solo_local" and str(conf.get("sincronizar", "")).lower() not in ("si", "sí", "true"):
            continue
        lista.append((nombre, ruta))
    return lista


def _privado(nombre: str) -> bool:
    """Datos de un proyecto que no viaja (solo_local sin permiso, o excluido)."""
    conf = priv.proyectos().get(nombre)
    if nombre in set(_conf().get("excluir", ["orq-sandbox"])):
        return True
    return bool(conf) and conf.get("privacidad") == "solo_local" and \
        str(conf.get("sincronizar", "")).lower() not in ("si", "sí", "true")


def _confiar(bare: Path) -> None:
    """El `-c safe.directory` de _git no llega al proceso que RECIBE un push local (git limpia esa
    configuración al lanzarlo): sin la entrada global, llevar al disco fallaba con «dubious ownership»
    en un repositorio que creó el otro equipo (proyecto.git, 2026-11-07). Igual que doctor.confiar_carpetas."""
    ruta = bare.as_posix()
    hay = procesos.correr(["git", "config", "--global", "--get-all", "safe.directory"], capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.splitlines()
    if ruta.lower() not in {h.strip().lower() for h in hay} and "*" not in hay:
        procesos.correr(["git", "config", "--global", "--add", "safe.directory", ruta], capture_output=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _git(repo: Path, bare: Path, *args) -> subprocess.CompletedProcess:
    # La copia del disco la creó el usuario del otro equipo: sin safe.directory, git no la lee.
    return procesos.correr(["git", "-c", f"safe.directory={bare.as_posix()}", "-C", str(repo), *args],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def _primera(r: subprocess.CompletedProcess) -> str:
    lineas = [l.strip() for l in ((r.stderr or "") + (r.stdout or "")).splitlines() if l.strip()]
    return lineas[0][:200] if lineas else f"git terminó con {r.returncode}"


def _cuenta(repo, bare, rango) -> int:
    salida = _git(repo, bare, "rev-list", "--count", rango).stdout.strip()
    return int(salida) if salida.isdigit() else 0


def _apartar_iguales(repo: Path, g, remota: str, archivos: list[str]) -> list[tuple[str, bytes]]:
    """Aparta los archivos que cambian al llegar pero que aquí ya están iguales sin commit (git se negaría a
    fusionar por ellos). Los deja como en HEAD y guarda sus bytes para devolverlos si la fusión falla."""
    apartados, sucios = [], set()
    entradas = g("status", "--porcelain", "-z", "--untracked-files=all").stdout.split("\0")
    i = 0
    while i < len(entradas):  # una sola llamada: con muchos archivos que llegan, una por archivo es lenta
        if len(entradas[i]) > 3:
            sucios.add(entradas[i][3:])
            if entradas[i][0] in "RC":
                i += 1  # en un renombrado la entrada siguiente es la ruta de antes
        i += 1
    for ruta in archivos:
        if ruta not in sucios:
            continue
        archivo = repo / ruta
        if not archivo.is_file():
            continue
        # hash-object aplica los filtros de git (core.autocrlf y .gitattributes): compara el contenido real.
        if g("hash-object", "--", ruta).stdout.strip() != g("rev-parse", f"{remota}:{ruta}").stdout.strip():
            continue
        datos = archivo.read_bytes()
        if g("cat-file", "-e", f"HEAD:{ruta}").returncode == 0:
            g("checkout", "HEAD", "--", ruta)
        else:  # sin seguimiento (o nuevo en el índice): como en HEAD es no existir
            g("rm", "-q", "--cached", "--force", "--ignore-unmatch", "--", ruta)
            archivo.unlink(missing_ok=True)
        apartados.append((ruta, datos))
    return apartados


def _devolver(repo: Path, apartados: list[tuple[str, bytes]]) -> None:
    """Devuelve sus bytes a los archivos apartados: la fusión falló y el dueño no debe perder nada."""
    for ruta, datos in apartados:
        archivo = repo / ruta
        archivo.parent.mkdir(parents=True, exist_ok=True)
        archivo.write_bytes(datos)


def sincronizar_repo(nombre: str, repo: Path, enc: Path) -> dict:
    """Trae y lleva un repositorio. Devuelve {linea, traidos (mensajes), archivos (los que cambiaron)}."""
    bare = enc / "repos" / f"{nombre}.git"
    g = lambda *a: _git(repo, bare, *a)
    rama = g("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if not rama or rama == "HEAD":
        return {"linea": f"{nombre}: no está en una rama; no se tocó", "traidos": [], "archivos": []}
    if not bare.exists():
        procesos.correr(["git", "init", "-q", "--bare", str(bare)], capture_output=True,
                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        _git(bare, bare, "symbolic-ref", "HEAD", f"refs/heads/{rama}")
    url = g("remote", "get-url", REMOTO)
    if url.returncode != 0:
        g("remote", "add", REMOTO, str(bare))
    elif os.path.normcase(url.stdout.strip()) != os.path.normcase(str(bare)):
        g("remote", "set-url", REMOTO, str(bare))  # el disco llegó con otra letra
    f = g("fetch", "-q", REMOTO)
    if f.returncode != 0:
        return {"linea": f"{nombre}: no pude leer el disco ({_primera(f)})", "traidos": [], "archivos": []}
    remota = f"refs/remotes/{REMOTO}/{rama}"
    hay_remota = g("rev-parse", "--verify", "-q", remota).returncode == 0
    traidos, archivos, problema = [], [], ""
    iguales = 0
    if hay_remota and _cuenta(repo, bare, f"{rama}..{remota}"):
        traidos = g("log", "--format=%s", f"{rama}..{remota}").stdout.splitlines()
        # -z: las rutas tal cual (sin -z, git pone entre comillas y en octal un nombre con tildes)
        archivos = [a for a in g("diff", "--name-only", "-z", rama, remota).stdout.split("\0") if a]
        for gen in GENERADOS:  # se regenera después; su versión local no vale la pena defenderla
            if gen in archivos and g("diff", "--quiet", "--", gen).returncode != 0:
                g("checkout", "--", gen)
        # Lo que aquí está sin commit pero ya es igual a lo que llega no debe frenar la fusión.
        apartados = _apartar_iguales(repo, g, remota, archivos)
        try:
            adelante = _cuenta(repo, bare, f"{remota}..{rama}")
            m = g("merge", "--no-edit", "-q", *([] if adelante else ["--ff-only"]), remota)
        except Exception:
            _devolver(repo, apartados)
            raise
        if m.returncode != 0:
            choques = g("diff", "--name-only", "--diff-filter=U").stdout.split()
            if choques:
                g("merge", "--abort")
                problema = (f"lo del otro equipo choca con lo de aquí en {', '.join(choques[:5])}: no se trajo nada. "
                            "Pídele a Claude que lo fusione")
            else:  # cambios sin commit o archivos nuevos que la fusión pisaría: git no hizo nada
                problema = f"no se trajo nada: {_primera(m)}"
            _devolver(repo, apartados)  # el dueño no pierde lo suyo aunque no se traiga nada
            traidos, archivos = [], []
        else:
            iguales = len(apartados)
    llevados = 0
    if not problema or not hay_remota:
        adelante = _cuenta(repo, bare, f"{remota}..{rama}" if hay_remota else rama)
        if adelante:
            _confiar(bare)
            p = g("push", "-q", REMOTO, rama)
            if p.returncode == 0:
                llevados = adelante
            else:
                problema = (problema + "; " if problema else "") + f"no pude llevarlo al disco: {_primera(p)}"
    sin_commit = [l for l in g("status", "--porcelain", "--untracked-files=no").stdout.splitlines()
                  if l.strip() and l[3:].strip() not in GENERADOS]
    partes = []
    if traidos:
        partes.append(f"traje {len(traidos)} cambio(s): " + "; ".join(traidos[:3]) + ("…" if len(traidos) > 3 else ""))
    if iguales:
        partes.append(f"{iguales} archivo(s) sin commit ya eran iguales a lo que llegó")
    if llevados:
        partes.append(f"llevé {llevados} cambio(s)" if hay_remota else "primera copia en el disco")
    if problema:
        partes.append(problema)
    if sin_commit:
        partes.append(f"{len(sin_commit)} archivo(s) con cambios sin commit: no viajan hasta hacer commit")
    return {"linea": f"{nombre}: " + ("; ".join(partes) if partes else "al día"), "traidos": traidos,
            "archivos": archivos}


def _espejo(a: Path, b: Path, saltar=lambda rel: False) -> int:
    """Copia de a a b lo que b no tiene o tiene más viejo. Nunca borra."""
    if not a.is_dir():
        return 0
    n = 0
    for f in a.rglob("*"):
        if not f.is_file() or saltar(f.relative_to(a)) or ".respaldo" in f.parts:
            continue
        d = b / f.relative_to(a)
        if d.exists() and d.stat().st_mtime >= f.stat().st_mtime - 1:
            continue
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, d)
        n += 1
    return n


def sincronizar_datos(enc: Path) -> list[str]:
    """Tablero, memorias de Claude, bandeja y contexto, en los dos sentidos y sin borrar nada."""
    datos, lineas = enc / "datos", []
    archivo = datos / "tablero.json"
    if archivo.is_file():
        cambios = tablero.fusionar(json.loads(archivo.read_text(encoding="utf-8")))
        if cambios:
            lineas.append("Tablero: " + "; ".join(cambios[:6]) + ("…" if len(cambios) > 6 else ""))
    tmp = archivo.with_suffix(".tmp")
    tmp.write_text(json.dumps(tablero.a_json(), ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, archivo)

    memoria.sincronizar()  # lo de Claude en este equipo, a memorias-claude
    destino = datos / "memorias"
    nombres = {d.name for base in (memoria.LLEVAR, destino) if base.is_dir() for d in base.iterdir() if d.is_dir()}
    traidas = llevadas = 0
    for nombre in sorted(nombres):
        if _privado(nombre):
            continue
        traidas += memoria._fusionar(destino / nombre, memoria.LLEVAR / nombre)
        llevadas += memoria._fusionar(memoria.LLEVAR / nombre, destino / nombre)
    if traidas:
        memoria.sincronizar()  # y de memorias-claude a Claude de este equipo
    if traidas or llevadas:
        lineas.append(f"Memorias de Claude: {traidas} traída(s), {llevadas} llevada(s)")

    privados = [n for n in priv.proyectos() if _privado(n)]
    saltar_bandeja = lambda rel: any(f"-{n}-" in rel.name for n in privados)
    saltar_contexto = lambda rel: rel.parts[0] in privados
    traidos = (_espejo(datos / "bandeja", RAIZ / "bandeja", saltar_bandeja) +
               _espejo(datos / "contexto", RAIZ / "contexto", saltar_contexto))
    llevados = (_espejo(RAIZ / "bandeja", datos / "bandeja", saltar_bandeja) +
                _espejo(RAIZ / "contexto", datos / "contexto", saltar_contexto))
    if traidos or llevados:
        lineas.append(f"Bandeja y contexto: {traidos} archivo(s) traído(s), {llevados} llevado(s)")
    return lineas


def _anotar_equipo(enc: Path) -> None:
    """Dónde está Neutron en cada equipo: lo usa el .bat del disco para poner al día una copia vieja."""
    archivo = enc / "carpetas.txt"
    lineas = archivo.read_text(encoding="utf-8").splitlines() if archivo.is_file() else []
    lineas = [l for l in lineas if not l.lower().startswith(priv.equipo().lower() + "=")]
    archivo.write_text("\n".join(lineas + [f"{priv.equipo()}={RAIZ}"]) + "\n", encoding="utf-8")


HERRAMIENTAS = RAIZ.parent / "herramientas"   # Colibri y su modelo… (fuera de git; nunca en C:, ver colibri.py)
NO_VIAJA = ("datos", "logs")                   # cuentas, bases y registros de una herramienta: son de cada equipo


def _huella_herramienta(d: Path, hondo: int = 3) -> str:
    """Barata: nombres y tamaños hasta 3 niveles (una versión nueva o un modelo nuevo la cambian) sin recorrer las
    decenas de miles de archivos de node_modules."""
    h = hashlib.sha256()

    def paso(carpeta: Path, nivel: int):
        try:
            hijos = sorted(os.scandir(carpeta), key=lambda e: e.name)
        except OSError:
            return
        for e in hijos:
            if e.name in NO_VIAJA or e.name.endswith(".log"):
                continue
            if e.is_dir(follow_symlinks=False):
                h.update(f"d:{e.name}/".encode())
                if nivel < hondo:
                    paso(Path(e.path), nivel + 1)
            else:
                h.update(f"f:{e.name}:{e.stat().st_size}".encode())
    paso(d, 1)
    return h.hexdigest()[:16]


def _robocopy(origen: Path, destino: Path) -> bool:
    """Copia lo nuevo o más reciente de origen a destino. Nunca borra (sin /MIR) y no lleva datos ni registros."""
    r = procesos.correr(["robocopy", str(origen), str(destino), "/E", "/XO", "/XD", *NO_VIAJA, "/XF", "*.log",
                         "/MT:16", "/R:1", "/W:1", "/NFL", "/NDL", "/NJH", "/NJS", "/NP"],
                        capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode < 8  # robocopy: 0-7 es éxito (1 = copió algo), 8 o más es error


def sincronizar_herramientas(enc: Path) -> list[str]:
    """Las herramientas que no van en git viajan por el disco (2026-11-07, el dueño: «una solución sencilla»): solo
    cuando una cambió (su huella no coincide), y en los dos sentidos sin borrar nada. Las cuentas (datos) se quedan."""
    disco, lineas = enc / "herramientas", []
    nombres = {p.name for base in (HERRAMIENTAS, disco) if base.is_dir() for p in base.iterdir() if p.is_dir()}
    for nombre in sorted(nombres):
        aqui, alla = HERRAMIENTAS / nombre, disco / nombre
        if aqui.is_dir() and alla.is_dir() and _huella_herramienta(aqui) == _huella_herramienta(alla):
            continue
        hechos = []
        if aqui.is_dir() and _robocopy(aqui, alla):
            hechos.append("llevada al disco")
        if alla.is_dir() and _robocopy(alla, aqui):
            hechos.append("traída del disco")
        lineas.append(f"Herramienta {nombre}: " + (" y ".join(hechos) if hechos else "no se pudo copiar"))
    return lineas


def sincronizar(enc: Path | None = None) -> dict:
    """Pone al día este equipo con el encuentro y deja ahí lo de este equipo.
    Devuelve {lineas, neutron_cambio (hay que reiniciar Neutron para usar lo nuevo)}."""
    enc = enc or buscar()
    if enc is None:
        return {"lineas": ["No está conectado el disco del encuentro (la carpeta Neutron-encuentro): se sigue "
                           "con lo de este equipo."], "neutron_cambio": False}
    _plantillas(enc)
    lineas, neutron_cambio = [], False
    for nombre, repo in repos():
        try:
            r = sincronizar_repo(nombre, repo, enc)
        except (OSError, subprocess.SubprocessError) as e:
            r = {"linea": f"{nombre}: no se pudo ({e})", "traidos": []}
        lineas.append(r["linea"])
        if nombre == "orquestador" and r["traidos"]:
            neutron_cambio = True
    try:
        lineas += sincronizar_datos(enc)
    except (OSError, ValueError) as e:
        lineas.append(f"Datos: no se pudieron sincronizar ({e})")
    try:
        lineas += sincronizar_herramientas(enc)
    except (OSError, subprocess.SubprocessError) as e:
        lineas.append(f"Herramientas: no se pudieron copiar ({e})")
    if neutron_cambio:  # las skills nuevas, ya; el resto rige al reiniciar
        from . import instalar
        try:
            instalar.instalar_skills()
        except OSError:
            pass
    _anotar_equipo(enc)
    return {"lineas": lineas, "neutron_cambio": neutron_cambio, "encuentro": str(enc)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Pone al día este equipo con el disco del encuentro.")
    ap.add_argument("--crear", metavar="UNIDAD", help="prepara el encuentro en esa unidad (p. ej. E)")
    ap.add_argument("--al-arrancar", action="store_true", help="lo usa Neutron-app.bat: avisos cortos")
    args = ap.parse_args(argv)
    enc = crear(args.crear) if args.crear else buscar()
    if enc is None:
        if not args.al_arrancar:
            print("  No encontré el disco del encuentro. Conéctalo; la primera vez: Sincronizar.bat --crear E")
        return 0
    print(f"  Encuentro entre equipos ({enc}):")
    r = sincronizar(enc)
    for linea in r["lineas"]:
        print("   ", linea)
    if r["neutron_cambio"] and not args.al_arrancar:
        print("  Llegaron herramientas nuevas: cierra Neutron y ábrelo de nuevo para usarlas.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
