"""Publicar una app que corre desde una carpeta de producción (Dev -> Final).

A diferencia de `produccion.migrar` (que compila), aquí la app YA corre desde una
carpeta de producción: se copia el contenido del último commit del proyecto, sin
secretos, con vista previa, respaldo, reinicio, comprobación de salud y vuelta atrás
automática si la salud falla.

Fuente = el ÚLTIMO COMMIT (git ls-tree + git cat-file --filters), nunca lo que esté sin
commit. «reiniciar» debe detener la versión que corre y lanzar la nueva: si la vieja sigue
viva, sería ella la que contesta la comprobación de salud.

Uso desde la línea de comandos: scripts\\llevar_a_productivo.py <proyecto> [--aplicar]
"""

import fnmatch
import hashlib
import json
import shutil
import subprocess
import threading
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from . import config, produccion
from .privacidad import proyectos
from . import procesos

# Nunca se publican, aunque el perfil los incluya (ni nada de .git/).
SECRETOS = (".env", "*.env", ".env.*", "secretos*", "*secret*", "*.key", "*.pem", "*.p12", "*.pfx",
            "id_rsa*", "id_ed25519*", "credenciales*")

_CREATE_NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
# Tras lanzar «reiniciar», cuánto esperar antes de la primera comprobación de salud (que la vieja alcance a caer).
ESPERA_REINICIO_S = 3
# Una publicación a la vez: el botón del panel y «Por aprobar» corren en el mismo proceso.
_EN_CURSO = threading.Lock()


def _git(repo, *args, revisar=True):
    r = procesos.correr(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if revisar and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} falló: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def _git_bytes(repo, *args):
    r = procesos.correr(["git", "-C", str(repo), *args], capture_output=True)
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])} falló: "
                           f"{r.stderr.decode('utf-8', 'replace')[:300]}")
    return r.stdout


def _listar(repo) -> list[str]:
    """Rutas del último commit. Con -z git no pone comillas ni escapes a las rutas con tildes."""
    return [r for r in _git(repo, "ls-tree", "-r", "-z", "--name-only", "HEAD").split("\0") if r]


def _contenido(repo, ruta: str) -> bytes:
    """El archivo como lo deja git al sacarlo (CRLF si core.autocrlf, filtros como LFS): así coincide con la
    copia de trabajo y con lo que ya está en producción. `git show` daría LF y todo saldría «modificado»."""
    return _git_bytes(repo, "cat-file", "--filters", f"HEAD:{ruta}")


def _sha256_bytes(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def _sha256(archivo: Path) -> str:
    return _sha256_bytes(archivo.read_bytes())


def _coincide(ruta: str, patron: str) -> bool:
    """¿La ruta (relativa, con '/') casa con el patrón con comodines?"""
    return fnmatch.fnmatch(ruta, patron)


def _es_secreto(ruta: str) -> bool:
    """Cualquier .env, llave o credencial (y nada de .git/) queda fuera aunque lo pida el perfil."""
    if ruta == ".git" or ruta.startswith(".git/") or "/.git/" in ruta:
        return True
    nombre = Path(ruta).name
    return any(fnmatch.fnmatch(ruta, p) or fnmatch.fnmatch(nombre, p) for p in SECRETOS)


def _conf_carpeta(proyecto: str) -> dict:
    conf = proyectos().get(proyecto)
    if not conf:
        raise ValueError(f"No hay un proyecto «{proyecto}» registrado.")
    if conf.get("publicar_tipo") != "carpeta":
        raise ValueError(f"El proyecto «{proyecto}» no es de tipo «carpeta» "
                         f"(publicar_tipo={conf.get('publicar_tipo')!r}).")
    if not conf.get("produccion_ruta"):
        raise ValueError(f"El perfil de «{proyecto}» no dice «produccion_ruta»: complétalo en Proyectos.")
    destino = Path(conf["produccion_ruta"]).resolve()
    if not destino.is_dir():
        raise ValueError(f"La carpeta de producción de «{proyecto}» no existe: {conf['produccion_ruta']}")
    for otra, nombre in ((Path(conf["ruta_abs"]).resolve(), "la del proyecto"), (config.RAIZ.resolve(), "la de Neutron")):
        if destino == otra or otra in destino.parents or destino in otra.parents:
            raise ValueError(f"La carpeta de producción de «{proyecto}» no puede ser {nombre}, ni estar dentro "
                             f"de ella ni contenerla: {destino}")
    return conf


def _patrones(conf: dict, clave: str) -> list[str]:
    return [p.strip() for p in (conf.get(clave) or "").split(";") if p.strip()]


def _archivos_fuente(conf: dict) -> dict[str, str]:
    """{ruta_relativa: sha256} del último commit, filtrado por incluir/excluir y sin secretos."""
    repo = conf["ruta_abs"]
    incluir = _patrones(conf, "incluir")
    if not incluir:
        raise ValueError("El perfil no dice qué incluir («incluir»): complétalo en Proyectos.")
    excluir = _patrones(conf, "excluir")
    archivos: dict[str, str] = {}
    for ruta in _listar(repo):
        if not any(_coincide(ruta, p) for p in incluir):
            continue
        if any(_coincide(ruta, p) for p in excluir):
            continue
        if _es_secreto(ruta):
            continue
        archivos[ruta] = _sha256_bytes(_contenido(repo, ruta))
    return archivos


def _carpeta(proyecto: str) -> Path:
    return config.RELEASES / proyecto


def _version_actual(proyecto: str) -> str | None:
    try:
        return json.loads((_carpeta(proyecto) / "actual.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return None


def _ultimo_manifiesto(proyecto: str) -> dict | None:
    version = _version_actual(proyecto)
    if not version:
        return None
    m = _carpeta(proyecto) / version / "manifiesto.json"
    return json.loads(m.read_text(encoding="utf-8")) if m.is_file() else None


def _dependencias_nuevas(conf: dict, anterior: dict | None) -> list[str]:
    """Líneas agregadas en requirements*.txt entre el commit de la última publicación y HEAD."""
    if not anterior or not anterior.get("commit"):
        return []
    repo = conf["ruta_abs"]
    prev = anterior["commit"]
    nuevos: list[str] = []
    for rel in _listar(repo):
        if not fnmatch.fnmatch(Path(rel).name, "requirements*.txt"):
            continue
        for linea in _git(repo, "diff", prev, "HEAD", "--", rel, revisar=False).splitlines():
            if linea.startswith("+") and not linea.startswith("+++"):
                contenido = linea[1:].strip()
                if contenido and not contenido.startswith("#"):
                    nuevos.append(contenido)
    return nuevos


def _analizar(proyecto: str) -> dict:
    """El estado completo: fuente del commit, lo que hay en producción y la clasificación."""
    conf = _conf_carpeta(proyecto)
    repo = conf["ruta_abs"]
    destino = Path(conf["produccion_ruta"])
    commit = _git(repo, "rev-parse", "HEAD").strip()
    fuente = _archivos_fuente(conf)
    anterior = _ultimo_manifiesto(proyecto)
    anterior_archivos = (anterior or {}).get("archivos") or {}

    produccion_actual: dict[str, str] = {}
    for ruta in set(fuente) | set(anterior_archivos):
        p = destino / ruta
        if p.is_file():
            produccion_actual[ruta] = _sha256(p)

    agregados: list[str] = []
    modificados: list[str] = []
    eliminados: list[str] = []
    conflictos: list[str] = []
    iguales = 0
    for ruta in sorted(fuente):
        if ruta in produccion_actual:
            if produccion_actual[ruta] == fuente[ruta]:
                iguales += 1
            else:
                modificados.append(ruta)
                if ruta in anterior_archivos and anterior_archivos[ruta] != produccion_actual[ruta]:
                    conflictos.append(ruta)
        else:
            agregados.append(ruta)

    for ruta in sorted(anterior_archivos):
        if ruta not in fuente and ruta in produccion_actual:
            eliminados.append(ruta)
            if anterior_archivos[ruta] != produccion_actual[ruta]:
                conflictos.append(ruta)

    return {
        "conf": conf, "destino": destino, "commit": commit, "fuente": fuente,
        "anterior": anterior, "agregados": agregados, "modificados": modificados,
        "eliminados": eliminados, "conflictos": sorted(set(conflictos)), "iguales": iguales,
        "dependencias_nuevas": _dependencias_nuevas(conf, anterior),
    }


def vista_previa(proyecto: str) -> dict:
    """Qué pasaría al publicar, sin tocar producción."""
    a = _analizar(proyecto)
    return {
        "proyecto": proyecto, "commit": a["commit"], "destino": str(a["destino"]),
        "agregados": a["agregados"], "modificados": a["modificados"], "eliminados": a["eliminados"],
        "conflictos": a["conflictos"], "iguales": a["iguales"],
        "dependencias_nuevas": a["dependencias_nuevas"],
    }


def en_carpeta(comando: str, carpeta: Path) -> str:
    """Si el comando empieza por un archivo de la carpeta («iniciar.bat»), lo deja con su ruta completa: con
    NoDefaultCurrentDirectoryInExePath (lo pone Claude Code, y lo heredan el MCP y OpenCode) cmd no busca en la
    carpeta actual y respondería «"iniciar.bat" no se reconoce como un comando»."""
    comando = comando.strip()
    if comando.startswith('"'):
        primero, _, resto = comando[1:].partition('"')
    else:
        primero, espacio, resto = comando.partition(" ")
        resto = espacio + resto
    if primero and not Path(primero).is_absolute() and (Path(carpeta) / primero).is_file():
        return f'"{Path(carpeta) / primero}"{resto}'
    return comando


def _lanzar_reinicio(comando: str, destino: Path) -> None:
    procesos.lanzar(en_carpeta(comando, destino), shell=True, cwd=str(destino), creationflags=_CREATE_NEW_CONSOLE)


def _salud_http(url: str, tiempo_salud_s: int) -> str:
    inicio = time.time()
    intentos = 0
    while True:
        intentos += 1
        try:
            with urllib.request.urlopen(url, timeout=2) as respuesta:
                if respuesta.getcode() == 200:
                    return f"200 (intento {intentos}, {time.time() - inicio:.1f} s)"
        except Exception:
            pass
        if time.time() - inicio >= tiempo_salud_s:
            break
        time.sleep(2)
    raise RuntimeError(f"{url} no respondió 200 en {tiempo_salud_s} s")


def _salud_comando(comando: str, destino: Path, tiempo_salud_s: int) -> str:
    try:
        r = procesos.correr(en_carpeta(comando, destino), shell=True, cwd=str(destino), capture_output=True,
                           timeout=tiempo_salud_s)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"El comando de salud no terminó en {tiempo_salud_s} s") from None
    if r.returncode != 0:
        detalle = (r.stderr or r.stdout).decode("utf-8", "replace").strip()[:300]
        raise RuntimeError(f"El comando de salud terminó con código {r.returncode}"
                           + (f": {detalle}" if detalle else ""))
    return "ok (código 0)"


def _comprobar_salud(salud: str, destino: Path, tiempo_salud_s: int) -> str:
    salud = (salud or "").strip()
    if not salud:
        return "no verificado"
    if salud.lower().startswith(("http://", "https://")):
        return _salud_http(salud, tiempo_salud_s)
    return _salud_comando(salud, destino, tiempo_salud_s)


def _guardar(carpeta_version: Path, manifiesto: dict) -> None:
    carpeta_version.mkdir(parents=True, exist_ok=True)
    (carpeta_version / "manifiesto.json").write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2),
                                                     encoding="utf-8")


def _revertir(destino: Path, respaldo: Path, agregados: list[str]) -> None:
    """Restaura lo que se sobrescribió o borró y quita lo que se agregó."""
    if respaldo.is_dir():
        for p in respaldo.rglob("*"):
            if p.is_file():
                final = destino / p.relative_to(respaldo)
                final.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, final)
    for ruta in agregados:
        p = destino / ruta
        if p.is_file():
            p.unlink()


def publicar(proyecto: str, permitir_borrar: bool = False, permitir_pisar: bool = False,
             tiempo_salud_s: int = 30) -> dict:
    """Publica el último commit en la carpeta de producción y devuelve el manifiesto."""
    if not _EN_CURSO.acquire(blocking=False):
        raise ValueError("Ya hay una publicación de Neutron en curso: espera a que termine.")
    try:
        return _publicar(proyecto, permitir_borrar, permitir_pisar, tiempo_salud_s)
    finally:
        _EN_CURSO.release()


def _publicar(proyecto: str, permitir_borrar: bool, permitir_pisar: bool, tiempo_salud_s: int) -> dict:
    a = _analizar(proyecto)
    conf = a["conf"]
    destino = a["destino"]
    commit = a["commit"]
    agregados = a["agregados"]
    modificados = a["modificados"]
    eliminados = a["eliminados"]

    if a["conflictos"] and not permitir_pisar:
        raise ValueError("Hay conflictos en producción (cambiados a mano desde la última publicación): "
                         + ", ".join(a["conflictos"]) + ". Para sobrescribirlos: --pisar.")
    a_borrar = eliminados if permitir_borrar else []
    if not (agregados or modificados or a_borrar):
        raise ValueError(f"Nada que publicar: producción ya tiene el commit {commit[:7]}"
                         + (f" (quedan {len(eliminados)} archivo(s) que ya no están en él; para quitarlos: borrar)"
                            if eliminados else "") + ".")

    version = f"{datetime.now():%Y%m%d-%H%M%S}-{commit[:7]}"
    carpeta_version = _carpeta(proyecto) / version
    respaldo = carpeta_version / "respaldo"
    reinicio = conf.get("reiniciar", "")
    salud = conf.get("salud", "")
    copiados: list[str] = []
    borrados: list[str] = []
    manifiesto = {
        "version": version, "proyecto": proyecto, "tipo": "carpeta", "commit": commit,
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "destino": str(destino),
        "archivos": a["fuente"],
        "copiados": copiados, "borrados": borrados,
        "reinicio": reinicio, "salud": salud,
        "anterior": a["anterior"]["version"] if a["anterior"] else None,
        "estado": "publicada",
    }

    def revertida(motivo: str, relanzar: bool) -> None:
        _revertir(destino, respaldo, agregados)
        if relanzar and reinicio:
            _lanzar_reinicio(reinicio, destino)
        manifiesto.update(estado="revertida", motivo=motivo)
        _guardar(carpeta_version, manifiesto)

    try:
        # 1. Respaldo de cada archivo que se va a sobrescribir o borrar.
        for ruta in modificados + a_borrar:
            origen = destino / ruta
            if origen.is_file():
                final = respaldo / ruta
                final.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(origen, final)
        # 2. Copiar agregados y modificados desde el último commit.
        for ruta in agregados + modificados:
            final = destino / ruta
            final.parent.mkdir(parents=True, exist_ok=True)
            final.write_bytes(_contenido(conf["ruta_abs"], ruta))
            copiados.append(ruta)
        # 3. Borrar eliminados solo con permiso.
        for ruta in a_borrar:
            p = destino / ruta
            if p.is_file():
                p.unlink()
            borrados.append(ruta)
    except Exception as error:  # p. ej. un archivo que la app tiene abierto: producción no queda a medias
        revertida(f"no se pudo copiar: {error}", relanzar=False)
        raise RuntimeError(f"No se pudo copiar a producción ({error}). Se revirtió: producción quedó como "
                           f"estaba (respaldo en {respaldo}).") from error

    if reinicio:
        _lanzar_reinicio(reinicio, destino)
        time.sleep(ESPERA_REINICIO_S)

    try:
        resultado_salud = _comprobar_salud(salud, destino, tiempo_salud_s)
    except RuntimeError as error:
        manifiesto["salud"] = f"falló: {error}"
        revertida(str(error), relanzar=True)
        raise RuntimeError(f"La comprobación de salud falló: {error}. Se revirtió la publicación; "
                           f"producción quedó como estaba (respaldo en {respaldo}).") from error

    manifiesto["salud"] = resultado_salud
    _guardar(carpeta_version, manifiesto)
    produccion.marcar_actual(proyecto, version)
    return manifiesto


def deshacer_ultima(proyecto: str) -> dict:
    """Vuelve atrás la versión actual: restaura su respaldo, borra lo agregado y relanza 'reiniciar'."""
    if not _EN_CURSO.acquire(blocking=False):
        raise ValueError("Hay una publicación de Neutron en curso: espera a que termine.")
    try:
        return _deshacer(proyecto)
    finally:
        _EN_CURSO.release()


def _deshacer(proyecto: str) -> dict:
    conf = _conf_carpeta(proyecto)
    destino = Path(conf["produccion_ruta"])
    version = _version_actual(proyecto)
    if not version:
        raise ValueError(f"«{proyecto}» no tiene ninguna versión publicada que deshacer.")
    carpeta_version = _carpeta(proyecto) / version
    manifiesto_path = carpeta_version / "manifiesto.json"
    if not manifiesto_path.is_file():
        raise ValueError(f"No existe el manifiesto de la versión {version} de «{proyecto}».")
    manifiesto = json.loads(manifiesto_path.read_text(encoding="utf-8"))
    respaldo = carpeta_version / "respaldo"

    respaldados: set[str] = set()
    if respaldo.is_dir():
        for p in respaldo.rglob("*"):
            if p.is_file():
                rel = p.relative_to(respaldo)
                respaldados.add(rel.as_posix())
                final = destino / rel
                final.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(p, final)

    for ruta in manifiesto.get("copiados", []):
        if ruta in respaldados:
            continue
        p = destino / ruta
        if p.is_file():
            p.unlink()

    reinicio = manifiesto.get("reinicio") or conf.get("reiniciar", "")
    if reinicio:
        _lanzar_reinicio(reinicio, destino)

    manifiesto["estado"] = "deshecha"
    manifiesto_path.write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2), encoding="utf-8")

    anterior = manifiesto.get("anterior")
    if anterior and (_carpeta(proyecto) / anterior / "manifiesto.json").is_file():
        produccion.marcar_actual(proyecto, anterior)
    else:
        (_carpeta(proyecto) / "actual.json").unlink(missing_ok=True)

    return manifiesto
