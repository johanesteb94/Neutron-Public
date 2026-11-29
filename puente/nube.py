"""Las memorias de Neutron en OneDrive (2026-11-07, el dueño): «allí debe quedar todo lo que son las memorias hoy, y
las llaves, para que al instalarlo en el otro equipo no tenga que volver a configurar todo». Reemplaza al disco
del encuentro para lo que dice «de qué vamos»; el disco queda solo para llevar el instalador.

Carpeta: `<OneDrive>\\Neutron memorias` (equipo.yaml → nube.carpeta, o se busca sola en las carpetas OneDrive del
usuario). Qué va y cómo:
- llaves (.env) y equipo.yaml: gana el más reciente; el reemplazado se guarda en datos\\respaldos. Decisión del
  dueño: el .env va tal cual (sabe que en un OneDrive institucional TI podría verlo).
- proyectos.yaml: se fusiona sin rutas (cada equipo tiene las suyas en equipo.yaml); los avances y las decisiones
  de cada proyecto viajan como contexto.
- memorias de Claude, contexto y bandeja: se unen en los dos sentidos, sin borrar nada (como el encuentro).
- tablero: se fusiona por pendiente (tablero.fusionar).
- historial (datos\\tareas.db): cada equipo deja su instantánea `historial\\tareas-<equipo>.db` hecha con la copia
  segura de SQLite (nunca se abre la base dentro de OneDrive: la sincronización de OneDrive la dañaría a medias).
  Un equipo recién instalado, sin tareas, arranca con la instantánea más reciente.
Lo de cada equipo no va: rutas de proyectos (equipo.yaml), .venv, worktrees, herramientas, registros.
Regla 1: nada de un proyecto solo_local sale a OneDrive (memorias, contexto, bandeja ni su historial).
"""

import os
import shutil
import sqlite3
import time
from pathlib import Path

import yaml

from . import privacidad as priv
from .config import CONFIG, CONTEXTO, BANDEJA, DATOS, RAIZ

NOMBRE = "Neutron memorias"
# gana el más reciente. equipo.yaml también (2026-11-07): ahí se encienden los asesores y va la escalera del dueño;
# lo de cada equipo (rutas_proyectos) va por nombre de equipo, así que no se pisa. proyectos.yaml no va aquí: se
# fusiona sin rutas en _fusionar_proyectos (2026-11-17, el dueño: «las rutas no son iguales»).
ARCHIVOS = (".env", "equipo.yaml")
# De datos/: lo que la persona agrega en el panel y debe tener igual en todos sus equipos (2026-11-24): las APIs
# agregadas (su llave va en .env, que ya viaja) y las IAs web que agregó. Sin llaves ni rutas: solo direcciones.
DATOS_QUE_VIAJAN = ("apis.json", "asesores.json")
CLAVES_RUTA = ("ruta", "rutas", "ruta_abs")
TABLAS_CON_PROYECTO = ("tareas", "aprobaciones", "consultas", "planes", "cola")
TABLAS_CON_TAREA = ("eventos", "corridas", "artefactos")


def carpeta() -> Path | None:
    """La carpeta de OneDrive, si está en este equipo."""
    propia = (CONFIG.get("nube") or {}).get("carpeta")
    if propia:
        return Path(propia) if Path(propia).is_dir() else None
    bases = [os.environ.get(v) for v in ("OneDriveCommercial", "OneDrive", "OneDriveConsumer")]
    bases += [str(d) for d in Path.home().glob("OneDrive*") if d.is_dir()]
    for base in bases:
        if base and (Path(base) / NOMBRE).is_dir():
            return Path(base) / NOMBRE
    return None


def _privados() -> set[str]:
    return {n for n, c in priv.proyectos().items() if c.get("privacidad") == "solo_local"}


def _mas_reciente(local: Path, nube: Path, primera_vez: bool = False) -> str:
    """Copia el más reciente sobre el otro; el que se reemplaza en este equipo queda en datos\\respaldos. La
    primera vez de un equipo manda OneDrive: un recién instalado trae archivos de ejemplo con fecha de hoy, y
    por «más reciente» habría pisado los del dueño."""
    if not local.is_file() and not nube.is_file():
        return ""
    if local.is_file() and nube.is_file() and not primera_vez:
        if abs(local.stat().st_mtime - nube.stat().st_mtime) < 2 or local.read_bytes() == nube.read_bytes():
            return ""
        if nube.stat().st_mtime < local.stat().st_mtime:
            shutil.copy2(local, nube)
            return f"{local.name}: llevado a OneDrive"
    if local.is_file():
        if not nube.is_file():
            shutil.copy2(local, nube)
            return f"{local.name}: llevado a OneDrive"
        respaldos = DATOS / "respaldos"
        respaldos.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local, respaldos / f"{local.name}-{time.strftime('%Y%m%d-%H%M%S')}")
    shutil.copy2(nube, local)
    return f"{local.name}: traído de OneDrive"


def _sin_rutas(conf: dict) -> dict:
    """El proyecto sin lo que solo vale en un equipo: sus rutas."""
    return {k: v for k, v in conf.items() if k not in CLAVES_RUTA}


def _leer_yaml(archivo: Path) -> dict:
    """El YAML como dict de proyectos; un archivo que falta (o raro) es {}."""
    if not archivo.is_file():
        return {}
    datos = yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}
    if not isinstance(datos, dict):
        return {}
    return {n: c if isinstance(c, dict) else {} for n, c in datos.items()}


def _fusionar_proyectos(local: Path, nube: Path, primera_vez: bool = False) -> str:
    """Une los proyectos de los dos equipos sin sus rutas. La ruta local de cada uno se conserva tal cual;
    un proyecto que solo está en OneDrive entra sin ruta (la de este equipo va en equipo.yaml). Nada de un
    proyecto solo_local sale a OneDrive (regla 1). La primera vez de un equipo mandan los campos de OneDrive:
    un recién instalado trae proyectos de ejemplo con fecha de hoy."""
    locales, remotos = _leer_yaml(local), _leer_yaml(nube)
    privados = _privados()
    if primera_vez and remotos:
        gana_nube = True
    elif local.is_file() and nube.is_file():
        gana_nube = nube.stat().st_mtime > local.stat().st_mtime
    else:
        gana_nube = nube.is_file() and not local.is_file()
    nombres = list(locales) + [n for n in remotos if n not in locales]

    resultado_local, resultado_nube = {}, {}
    for nombre in nombres:
        conf_local, conf_remoto = locales.get(nombre, {}), remotos.get(nombre, {})
        if nombre in locales and nombre in remotos:
            campos = conf_remoto if gana_nube else conf_local
            rutas = {k: conf_local[k] for k in CLAVES_RUTA if k in conf_local}
            resultado_local[nombre] = {**_sin_rutas(campos), **rutas}
        elif nombre in locales:
            resultado_local[nombre] = dict(conf_local)
        else:
            resultado_local[nombre] = _sin_rutas(conf_remoto)
        if nombre not in privados:
            if nombre in remotos:
                resultado_nube[nombre] = _sin_rutas(conf_remoto if gana_nube else conf_local)
            else:
                resultado_nube[nombre] = _sin_rutas(conf_local)

    traidos = sum(1 for n, c in resultado_local.items() if c != locales.get(n, {}))
    llevados = sum(1 for n, c in resultado_nube.items() if c != remotos.get(n, {}))
    if resultado_local == locales and resultado_nube == remotos:
        return ""
    if resultado_local != locales:
        if local.is_file():
            respaldos = DATOS / "respaldos"
            respaldos.mkdir(parents=True, exist_ok=True)
            shutil.copy2(local, respaldos / f"proyectos.yaml-{time.strftime('%Y%m%d-%H%M%S')}")
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_text(yaml.safe_dump(resultado_local, allow_unicode=True, sort_keys=False), encoding="utf-8")
    if resultado_nube != remotos:
        nube.parent.mkdir(parents=True, exist_ok=True)
        nube.write_text(yaml.safe_dump(resultado_nube, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return f"proyectos.yaml: {traidos} traído(s) sin ruta, {llevados} llevado(s)"


def _copiar_si_cambia(origen: Path, destino: Path) -> bool:
    """Copia solo si el destino no existe o es distinto (comparado por bytes)."""
    try:
        if destino.is_file() and origen.read_bytes() == destino.read_bytes():
            return False
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origen, destino)
        return True
    except OSError:
        return False


def _conocimiento_de_proyectos(privados: set[str]) -> int:
    """Lo que cada proyecto sabe (PROGRESO.md y decisiones/*.md) va a CONTEXTO/<proyecto>/proyecto/ para
    viajar con el contexto. Nada de un proyecto solo_local (regla 1). Devuelve cuántos archivos copió."""
    copiados = 0
    try:
        proyectos = priv.proyectos()
    except (OSError, yaml.YAMLError):
        return 0
    for nombre, conf in proyectos.items():
        if nombre in privados or not conf.get("ruta_abs"):
            continue
        origen = Path(str(conf["ruta_abs"]))
        if not origen.is_dir():
            continue
        destino = CONTEXTO / nombre / "proyecto"
        if (origen / "PROGRESO.md").is_file() and \
                _copiar_si_cambia(origen / "PROGRESO.md", destino / "PROGRESO.md"):
            copiados += 1
        decisiones = origen / "decisiones"
        if decisiones.is_dir():
            for doc in sorted(decisiones.glob("*.md")):
                if _copiar_si_cambia(doc, destino / "decisiones" / doc.name):
                    copiados += 1
    return copiados


def _instantanea(nube: Path) -> str:
    """Copia segura del historial a OneDrive, sin lo de los proyectos solo_local."""
    origen = DATOS / "tareas.db"
    if not origen.is_file():
        return ""
    destino = nube / "historial" / f"tareas-{priv.equipo()}.db"
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = DATOS / "historial-para-onedrive.db"
    temporal.unlink(missing_ok=True)
    fuente, copia = sqlite3.connect(origen), sqlite3.connect(temporal)
    try:
        fuente.backup(copia)
        privados = sorted(_privados())
        if privados:
            marcas = ",".join("?" * len(privados))
            tablas = {r[0] for r in copia.execute("select name from sqlite_master where type='table'")}
            ids = [r[0] for r in copia.execute(f"select id from tareas where proyecto in ({marcas})", privados)] \
                if "tareas" in tablas else []
            for t in TABLAS_CON_TAREA:
                if t in tablas and ids:
                    copia.execute(f"delete from {t} where tarea_id in ({','.join('?' * len(ids))})", ids)
            for t in TABLAS_CON_PROYECTO:
                if t in tablas:
                    copia.execute(f"delete from {t} where proyecto in ({marcas})", privados)
            copia.commit()
        copia.execute("vacuum")
    finally:  # cerradas antes de mover: en Windows no se reemplaza un archivo abierto (y `with` no cierra)
        fuente.close()
        copia.close()
    # En dos pasos y en la misma carpeta: OneDrive nunca ve un archivo a medio escribir, y os.replace no cruza de
    # disco (los datos pueden estar en E: y OneDrive en C:; pasó el 2026-11-07).
    a_medias = destino.with_suffix(".db.parcial")
    shutil.copyfile(temporal, a_medias)
    os.replace(a_medias, destino)
    temporal.unlink(missing_ok=True)
    return f"historial: instantánea de {priv.equipo()} en OneDrive"


def _restaurar_historial(nube: Path) -> str:
    """Un equipo recién instalado (sin tareas) arranca con el historial más reciente de OneDrive."""
    local = DATOS / "tareas.db"
    if local.is_file():
        try:
            c = sqlite3.connect(f"file:{local}?mode=ro", uri=True)
            try:
                if c.execute("select count(*) from tareas").fetchone()[0]:
                    return ""
            finally:
                c.close()
        except sqlite3.Error:
            return ""
    copias = sorted((nube / "historial").glob("tareas-*.db"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not copias:
        return ""
    DATOS.mkdir(parents=True, exist_ok=True)
    fuente, copia = sqlite3.connect(copias[0]), sqlite3.connect(local)
    try:
        fuente.backup(copia)
    finally:
        fuente.close()
        copia.close()
    return f"historial: traído de {copias[0].stem.removeprefix('tareas-')}"


def sincronizar(al_cerrar: bool = False) -> list[str]:
    """Al abrir trae (y restaura el historial si es un equipo nuevo); al cerrar, además, deja la instantánea."""
    nube = carpeta()
    if nube is None:
        return []
    from . import encuentro, memoria, tablero  # aquí: el encuentro importa el registro, que abre la base
    lineas = []
    marca = DATOS / "nube-equipo.txt"   # este equipo ya se sincronizó alguna vez con OneDrive
    primera_vez = not marca.is_file()
    for nombre in ARCHIVOS:
        try:
            linea = _mas_reciente(RAIZ / nombre, nube / nombre, primera_vez and (nube / nombre).is_file())
            if linea:
                lineas.append(linea)
        except OSError as e:
            lineas.append(f"{nombre}: no se pudo ({e})")
    for nombre in DATOS_QUE_VIAJAN:
        try:
            linea = _mas_reciente(DATOS / nombre, nube / nombre, primera_vez and (nube / nombre).is_file())
            if linea:
                lineas.append(linea)
        except OSError as e:
            lineas.append(f"{nombre}: no se pudo ({e})")
    try:
        linea = _fusionar_proyectos(RAIZ / "proyectos.yaml", nube / "proyectos.yaml", primera_vez)
        if linea:
            lineas.append(linea)
    except (OSError, yaml.YAMLError) as e:
        lineas.append(f"proyectos.yaml: no se pudo ({e})")
    if primera_vez:
        DATOS.mkdir(parents=True, exist_ok=True)
        marca.write_text(f"{priv.equipo()} {time.strftime('%Y-%m-%d %H:%M')}\n", encoding="utf-8")
    if any(l.startswith(".env: traído") for l in lineas):
        from .config import cargar_env
        cargar_env()   # se leyó al arrancar, antes de traerlo: un equipo recién instalado no tendría llaves
    if not al_cerrar:
        try:
            linea = _restaurar_historial(nube)
            if linea:
                lineas.append(linea)
        except (OSError, sqlite3.Error) as e:
            lineas.append(f"historial: no se pudo traer ({e})")
    privados = _privados()
    # Avances y decisiones de cada proyecto: viajan con el contexto (antes del espejo).
    try:
        copiados = _conocimiento_de_proyectos(privados)
        if copiados:
            lineas.append(f"Avances y decisiones: {copiados} archivo(s) de los proyectos")
    except OSError as e:
        lineas.append(f"Avances y decisiones: no se pudo ({e})")
    # Memorias de Claude: OneDrive ↔ la copia local (memorias-claude) ↔ las de Claude Code de este equipo.
    nube_mem = nube / "memorias-claude"
    nombres = {d.name for base in (memoria.LLEVAR, nube_mem) if base.is_dir() for d in base.iterdir() if d.is_dir()}
    traidas = llevadas = 0
    for nombre in sorted(nombres - privados):
        traidas += memoria._fusionar(nube_mem / nombre, memoria.LLEVAR / nombre)
    lineas += [f"Memorias: {l}" for l in memoria.sincronizar()]
    for nombre in sorted({d.name for d in memoria.LLEVAR.iterdir() if d.is_dir()} - privados
                         if memoria.LLEVAR.is_dir() else []):
        llevadas += memoria._fusionar(memoria.LLEVAR / nombre, nube_mem / nombre)
    if traidas or llevadas:
        lineas.append(f"Memorias de Claude: {traidas} traída(s), {llevadas} llevada(s)")
    # Contexto y bandeja: los dos sentidos, sin borrar, sin lo solo_local.
    saltar_bandeja = lambda rel: any(f"-{n}-" in rel.name for n in privados)
    saltar_contexto = lambda rel: rel.parts[0] in privados
    n = (encuentro._espejo(nube / "contexto", CONTEXTO, saltar_contexto) +
         encuentro._espejo(CONTEXTO, nube / "contexto", saltar_contexto) +
         encuentro._espejo(nube / "bandeja", BANDEJA, saltar_bandeja) +
         encuentro._espejo(BANDEJA, nube / "bandeja", saltar_bandeja))
    if n:
        lineas.append(f"Contexto y bandeja: {n} archivo(s) puestos al día")
    # Tablero: se fusiona por pendiente y queda el resultado en OneDrive.
    archivo = nube / "tablero.json"
    try:
        import json
        if archivo.is_file():
            cambios = tablero.fusionar(json.loads(archivo.read_text(encoding="utf-8")))
            if cambios:
                lineas.append("Tablero: " + "; ".join(cambios[:4]) + ("…" if len(cambios) > 4 else ""))
        tmp = archivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(tablero.a_json(), ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, archivo)
    except (OSError, ValueError) as e:
        lineas.append(f"Tablero: no se pudo ({e})")
    # Lecciones (2026-11-11): lo que un equipo aprendió de sus pruebas sirve en el otro. Se juntan, sin solo_local.
    archivo = nube / "lecciones.json"
    try:
        import json
        from . import lecciones
        if archivo.is_file():
            nuevas = lecciones.fusionar(json.loads(archivo.read_text(encoding="utf-8")), privados)
            if nuevas:
                lineas.append(f"Lecciones: {nuevas} traída(s)")
        tmp = archivo.with_suffix(".tmp")
        tmp.write_text(json.dumps(lecciones.para_nube(privados), ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, archivo)
    except (OSError, ValueError) as e:
        lineas.append(f"Lecciones: no se pudo ({e})")
    if al_cerrar:
        try:
            linea = _instantanea(nube)
            if linea:
                lineas.append(linea)
        except (OSError, sqlite3.Error) as e:
            lineas.append(f"historial: no se pudo dejar la instantánea ({e})")
    return lineas


def main() -> int:
    import argparse, sys
    ap = argparse.ArgumentParser(description="Pone al día las memorias de Neutron con OneDrive.")
    ap.add_argument("--al-cerrar", action="store_true", help="además deja la instantánea del historial")
    a = ap.parse_args()
    nube = carpeta()
    if nube is None:
        print(f"  No encontré la carpeta «{NOMBRE}» en tu OneDrive.")
        return 0
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"  Memorias en OneDrive ({nube}):")
    for linea in sincronizar(a.al_cerrar) or ["al día"]:
        print("   ", linea)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
