"""Mudanza de Neutron entre equipos: todo lo del dueño en un solo .zip.

`exportar()` arma un .zip con las memorias de Claude (memorias-claude/), el contexto
subido, la bandeja, proyectos.yaml, TABLERO.md y una copia consistente de tareas.db.
`importar()` lo trae de vuelta validando el manifiesto y el sha256 de cada archivo, sin
pisar nunca la base viva ni los archivos que ya existen aquí. Además, `importar_memoria_ia`
guarda en el contexto lo que otra IA (ChatGPT, Gemini…) recuerda del dueño.

Reglas de seguridad:
- Nunca viajan .env ni nada que parezca llave o secreto, ni carpetas internas.
- El importado rechaza rutas absolutas, con «..» o fuera del manifiesto (zip slip) antes
  de escribir nada.
- La base viva no se pisa: en un equipo vacío se restaura con respaldo de la de aquí; en
  uno con datos, la importada queda aparte para consultarla.
"""

import hashlib
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

import yaml

from . import config, memoria, registro, tablero

# Tope por memoria de otra IA (el panel avisa si se pasa).
MAX_MEMORIA_IA = 200_000

# Carpetas que nunca entran al .zip, además de lo oculto y lo que huele a secreto.
_EXCLUIR_DIRS = {"worktrees", "releases", "cache-uv", "app", "logs", "lab", "__pycache__"}


def carpeta() -> Path:
    """Dónde se guardan los .zip y las copias de respaldo: datos\\mudanzas\\."""
    return config.DATOS / "mudanzas"


def _nombre_seguro(nombre: str) -> str:
    """Un nombre de equipo apto para meterse en un nombre de archivo."""
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(nombre)).strip("-.") or "equipo"


def _fecha_archivo(fecha: str) -> str:
    """La fecha del manifiesto, sin caracteres que Windows no deja en un archivo."""
    s = re.sub(r"[^0-9A-Za-z.-]+", "-", str(fecha)).strip("-.")
    return s or datetime.now().strftime("%Y%m%d-%H%M%S")


def _es_secreto(nombre: str) -> bool:
    n = nombre.lower()
    return (n.endswith(".env") or n.startswith(".env.") or n.endswith(".key")
            or n.endswith(".pem") or n.startswith("secret") or n.startswith("llave"))


def _omitir(partes) -> bool:
    """True si una ruta (parte a parte) no debe entrar al .zip: ocultos, secretos o internos."""
    for p in partes:
        pl = str(p).lower()
        if pl.startswith("."):  # .env, .git, .respaldo, .papelera, .venv…
            return True
        if pl in _EXCLUIR_DIRS:
            return True
        if _es_secreto(str(p)):
            return True
    return False


def _sha256(ruta: Path) -> str:
    h = hashlib.sha256()
    with ruta.open("rb") as f:
        for bloque in iter(lambda: f.read(65536), b""):
            h.update(bloque)
    return h.hexdigest()


def _rutas_de(carpeta: Path, raiz: Path) -> dict[str, Path]:
    """Todos los archivos de una carpeta, como {ruta_relativa_al_raiz: Path}, sin lo prohibido."""
    out = {}
    if not carpeta.is_dir():
        return out
    for f in sorted(carpeta.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(raiz)
        if _omitir(rel.parts):
            continue
        out[rel.as_posix()] = f
    return out


def _ruta_segura(nombre: str) -> bool:
    """Rechaza rutas absolutas, con «..» o con partes vacías (zip slip)."""
    partes = nombre.replace("\\", "/").split("/")
    if not partes or any(p in ("", "..") for p in partes):
        return False
    return not re.match(r"^[A-Za-z]:", partes[0])


def exportar() -> Path:
    """Arma el .zip de la mudanza y devuelve su ruta."""
    memoria.sincronizar()  # memorias-claude trae lo último de Claude antes de viajar
    equipo = _nombre_seguro(os.environ.get("COMPUTERNAME", "equipo"))
    sello = datetime.now().strftime("%Y%m%d-%H%M%S")
    carpeta().mkdir(parents=True, exist_ok=True)
    destino = carpeta() / f"neutron-{equipo}-{sello}.zip"

    archivos: dict[str, Path] = {}
    archivos.update(_rutas_de(memoria.LLEVAR, config.RAIZ))
    archivos.update(_rutas_de(config.CONTEXTO, config.RAIZ))
    archivos.update(_rutas_de(config.BANDEJA, config.RAIZ))
    if (config.RAIZ / "proyectos.yaml").is_file():
        archivos["proyectos.yaml"] = config.RAIZ / "proyectos.yaml"
    if (config.RAIZ / "TABLERO.md").is_file():
        archivos["TABLERO.md"] = config.RAIZ / "TABLERO.md"

    # Copia consistente de la base viva (con.backup(), nunca copiar el archivo).
    db_tmp: Path | None = None
    db_live = registro.DATOS / "tareas.db"
    if db_live.is_file():
        src = sqlite3.connect(db_live)
        try:
            with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
                db_tmp = Path(tmp.name)
            dst = sqlite3.connect(db_tmp)
            src.backup(dst)
            dst.close()
            archivos["datos/tareas.db"] = db_tmp
        finally:
            src.close()

    manifiesto = {
        "version": 1,
        "equipo": os.environ.get("COMPUTERNAME", "equipo"),
        "fecha": datetime.now().isoformat(timespec="seconds"),
        "archivos": {ruta: _sha256(f) for ruta, f in sorted(archivos.items())},
    }

    try:
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
            for ruta, f in sorted(archivos.items()):
                z.write(f, ruta)
            z.writestr("manifiesto.json", json.dumps(manifiesto, ensure_ascii=False, indent=2))
    finally:
        if db_tmp is not None:
            db_tmp.unlink(missing_ok=True)
    return destino


def importar(ruta_zip) -> dict:
    """Trae un .zip de mudanza. Valida todo antes de escribir nada; devuelve un resumen."""
    ruta_zip = Path(ruta_zip)
    try:
        z = zipfile.ZipFile(ruta_zip)
    except (zipfile.BadZipFile, OSError) as e:
        raise ValueError(f"No es un .zip válido: {e}")

    with z:
        if "manifiesto.json" not in z.namelist():
            raise ValueError("El .zip no trae manifiesto.json")
        try:
            manifiesto = json.loads(z.read("manifiesto.json").decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as e:
            raise ValueError(f"manifiesto.json no se puede leer: {e}")
        if not isinstance(manifiesto, dict) or not isinstance(manifiesto.get("archivos"), dict):
            raise ValueError("manifiesto.json sin lista de archivos")
        archivos = manifiesto["archivos"]
        equipo = _nombre_seguro(manifiesto.get("equipo") or "otro-equipo")
        fecha = manifiesto.get("fecha") or ""

        # Primera pasada: validar todo (zip slip y sha256) antes de escribir nada.
        entradas: dict[str, bytes] = {}
        for info in z.infolist():
            nombre = info.filename
            if nombre == "manifiesto.json" or nombre.endswith("/"):
                continue
            if not _ruta_segura(nombre):
                raise ValueError(f"Ruta insegura en el .zip: {nombre}")
            if nombre not in archivos:
                raise ValueError(f"«{nombre}» no está en el manifiesto")
            datos = z.read(nombre)
            if hashlib.sha256(datos).hexdigest() != archivos[nombre]:
                raise ValueError(f"El sha256 de «{nombre}» no coincide")
            entradas[nombre] = datos

    # Todo validado: escribir a una carpeta temporal y luego integrar.
    tmpdir = Path(tempfile.mkdtemp(prefix="neutron-mudanza-"))
    try:
        for nombre, datos in entradas.items():
            destino = tmpdir / nombre
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_bytes(datos)

        res_tareas = ({"accion": "sin-base"} if not (tmpdir / "datos" / "tareas.db").is_file()
                      else _importar_tareas(tmpdir / "datos" / "tareas.db", equipo, fecha))
        return {
            "equipo": equipo,
            "memorias": _importar_memorias(tmpdir / "memorias-claude"),
            "contexto": _importar_archivos(tmpdir / "contexto", config.CONTEXTO, equipo),
            "bandeja": _importar_archivos(tmpdir / "bandeja", config.BANDEJA, equipo),
            "tareas": res_tareas,
            "proyectos": _importar_proyectos(tmpdir / "proyectos.yaml", equipo, fecha),
        }
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _importar_memorias(origen: Path) -> dict:
    """Fusiona cada proyecto importado en la copia que viaja (LLEVAR) y sincroniza."""
    proyectos, cambiados = [], 0
    if origen.is_dir():
        for proy in sorted(p for p in origen.iterdir() if p.is_dir()):
            n = memoria._fusionar(proy, memoria.LLEVAR / proy.name)
            cambiados += n
            if n:
                proyectos.append(proy.name)
    memoria.sincronizar()
    return {"proyectos": proyectos, "archivos_cambiados": cambiados}


def _importar_archivos(origen: Path, destino_raiz: Path, equipo: str) -> dict:
    res = {"copiados": 0, "iguales": 0, "importados": 0}
    if not origen.is_dir():
        return res
    for f in sorted(origen.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(origen)
        if _omitir(rel.parts):
            continue
        estado = _copiar_sin_pisar(f, destino_raiz / rel.parent, equipo)
        res[estado + "s"] += 1
    return res


def _copiar_sin_pisar(origen: Path, destino_carpeta: Path, equipo: str) -> str:
    """Copia sin pisar: lo que no existe, tal cual; lo distinto queda como -importado-<equipo>."""
    destino_carpeta.mkdir(parents=True, exist_ok=True)
    destino = destino_carpeta / origen.name
    if not destino.exists():
        shutil.copy2(origen, destino)
        return "copiado"
    if destino.read_bytes() == origen.read_bytes():
        return "igual"
    alterno = destino_carpeta / f"{origen.stem}-importado-{equipo}{origen.suffix}"
    n = 1
    while alterno.exists():
        alterno = destino_carpeta / f"{origen.stem}-importado-{equipo}-{n}{origen.suffix}"
        n += 1
    shutil.copy2(origen, alterno)
    return "importado"


def _importar_tareas(archivo_importado: Path, equipo: str, fecha: str) -> dict:
    """Nunca pisa la base viva: la restaura solo en un equipo vacío (con respaldo) o la
    guarda aparte y agrega al tablero solo los pendientes que no están aquí."""
    con_local = tablero.conectar()
    hay_tareas = con_local.execute("SELECT COUNT(*) FROM tareas").fetchone()[0] > 0
    hay_tablero = con_local.execute("SELECT COUNT(*) FROM tablero").fetchone()[0] > 0
    carpeta().mkdir(parents=True, exist_ok=True)
    sello = _fecha_archivo(fecha)

    if not hay_tareas and not hay_tablero:  # equipo nuevo: se usa la importada entera
        respaldo = carpeta() / f"{equipo}-{sello}-tareas-local-respaldo.db"
        with sqlite3.connect(respaldo) as dst:
            con_local.backup(dst)
        con_importado = sqlite3.connect(archivo_importado)
        con_importado.backup(con_local)
        con_importado.close()
        con_local.close()
        tablero.exportar_md(config.RAIZ / "TABLERO.md")
        return {"accion": "restaurada", "respaldo": respaldo.name}

    # Equipo con datos: la importada queda aparte y solo se agrega lo nuevo al tablero.
    guardada = carpeta() / f"{equipo}-{sello}-tareas.db"
    shutil.copy2(archivo_importado, guardada)
    con_importado = sqlite3.connect(archivo_importado)
    con_importado.row_factory = sqlite3.Row
    pendientes = _pendientes_importadas(con_importado)
    con_importado.close()
    titulos = {f["titulo"] for f in con_local.execute("SELECT titulo FROM tablero").fetchall()}
    agregados = 0
    for p in pendientes:
        if p["titulo"] in titulos:
            continue
        _agregar_pendiente(con_local, p, equipo)
        titulos.add(p["titulo"])
        agregados += 1
    con_local.close()
    if agregados:
        tablero.exportar_md(config.RAIZ / "TABLERO.md")
    return {"accion": "agregados", "agregados": agregados, "base_guardada": guardada.name}


def _pendientes_importadas(con) -> list[dict]:
    tablas = {f["name"] for f in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    if "tablero" not in tablas:
        return []
    filas = con.execute("SELECT * FROM tablero WHERE estado IN ('pendiente','tomada','bloqueada')"
                        " ORDER BY prioridad, id").fetchall()
    notas = {}
    if "tablero_notas" in tablas:
        for n in con.execute("SELECT * FROM tablero_notas ORDER BY id").fetchall():
            notas.setdefault(n["item_id"], []).append(
                {"autor": n["autor"], "texto": n["texto"], "fecha": n["fecha"]})
    out = []
    for f in filas:
        d = dict(f)
        d["notas"] = notas.get(d["id"], [])
        out.append(d)
    return out


def _agregar_pendiente(con, p: dict, equipo: str) -> int:
    prioridad = p.get("prioridad")
    try:
        prioridad = int(prioridad)
    except (TypeError, ValueError):
        prioridad = 2
    if prioridad not in (1, 2, 3):
        prioridad = 2
    cur = con.execute(
        "INSERT INTO tablero (titulo, detalle, etiqueta, prioridad, estado, creada, actualizada)"
        " VALUES (?,?,?,?, 'pendiente', ?, ?)",
        (p.get("titulo", ""), p.get("detalle") or "", p.get("etiqueta") or "",
         prioridad, registro.ahora(), registro.ahora()))
    item_id = cur.lastrowid
    con.execute("INSERT INTO tablero_notas (item_id, autor, texto, fecha) VALUES (?,?,?,?)",
                (item_id, "mudanza", f"importado de {equipo}", registro.ahora()))
    for n in p.get("notas", []):
        con.execute("INSERT INTO tablero_notas (item_id, autor, texto, fecha) VALUES (?,?,?,?)",
                    (item_id, n.get("autor") or equipo, n.get("texto") or "",
                     n.get("fecha") or registro.ahora()))
    con.commit()
    return item_id


def _importar_proyectos(archivo: Path, equipo: str = "otro-equipo", fecha: str = "") -> dict:
    """Agrega a proyectos.yaml los proyectos que no existen aquí, sin tocar los existentes. Se
    AGREGAN al final, como hace catalogo.agregar: reescribir el archivo entero borraba los
    comentarios del dueño (revisión de Claude, 2026-10-28). Se valida antes de reemplazar."""
    if not archivo.is_file():
        return {"agregados": [], "rutas_faltantes": []}
    try:
        importados = yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        importados = {}
    if not isinstance(importados, dict):
        importados = {}
    ruta_local = config.RAIZ / "proyectos.yaml"
    crudo = ruta_local.read_bytes() if ruta_local.is_file() else b""
    texto = crudo.decode("utf-8").replace("\r\n", "\n")
    try:
        locales = yaml.safe_load(texto) or {}
    except yaml.YAMLError:
        return {"agregados": [], "rutas_faltantes": [], "error": "proyectos.yaml de aquí no se pudo leer"}
    if not isinstance(locales, dict):
        locales = {}
    agregados, faltantes, bloques = [], [], []
    for nombre, conf in importados.items():
        if (not isinstance(conf, dict) or nombre in locales
                or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", str(nombre))
                or conf.get("privacidad") not in ("solo_local", "permite_nube")):
            continue
        bloques.append(f"# importado de {equipo}{' el ' + fecha[:10] if fecha else ''}\n"
                       + yaml.safe_dump({nombre: conf}, allow_unicode=True, sort_keys=False))
        agregados.append(nombre)
        ruta = Path(str(conf.get("ruta", "")))
        ruta_abs = ruta if ruta.is_absolute() else config.RAIZ / ruta
        if not ruta_abs.is_dir():
            faltantes.append(nombre)
    if bloques:
        nuevo = (texto.rstrip("\n") + "\n\n" if texto.strip() else "") + "\n".join(bloques)
        datos = yaml.safe_load(nuevo) or {}
        if not all(n in datos for n in agregados) or len(datos) != len(locales) + len(agregados):
            raise ValueError("proyectos.yaml quedaría mal formado; no se cambió nada.")
        fin = "\r\n" if b"\r\n" in crudo else "\n"  # el fin de línea que ya tenía
        tmp = ruta_local.with_name("proyectos.yaml.tmp")
        tmp.write_text(nuevo, encoding="utf-8", newline=fin)
        os.replace(tmp, ruta_local)
    return {"agregados": agregados, "rutas_faltantes": faltantes}


def importar_memoria_ia(ia: str, texto: str, proyecto: str = "general") -> dict:
    """Guarda en contexto\\<proyecto>\\ lo que otra IA recuerda del dueño."""
    ia_limpia = re.sub(r"\s+", "", str(ia)).lower()
    if not ia_limpia:
        raise ValueError("Falta el nombre de la IA.")
    if not texto or not str(texto).strip():
        raise ValueError("El texto está vacío.")
    if len(texto) > MAX_MEMORIA_IA:
        raise ValueError(f"Máximo {MAX_MEMORIA_IA:,} caracteres por memoria de IA.")
    fecha = datetime.now().strftime("%Y-%m-%d")
    encabezado = f"Lo que {str(ia).strip()} recuerda del dueño (importado el {fecha})"
    return memoria.guardar(proyecto, f"memoria-de-{ia_limpia}", f"{encabezado}\n\n{texto}")
