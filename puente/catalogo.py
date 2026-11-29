"""Alta y baja de proyectos en proyectos.yaml, desde el panel o desde Claude.

El archivo se edita como texto para no perder sus comentarios. Quitar un
proyecto solo lo saca del registro: su carpeta no se toca.
"""

import os
import re
from pathlib import Path

import yaml

from . import privacidad as priv
from .config import DATOS, RAIZ

PRIVACIDADES = ("solo_local", "permite_nube")
PROPIOS = ("orquestador", "orq-sandbox")  # sin ellos el puente no se reconoce a sí mismo


def listar() -> dict:
    """Los proyectos con su ruta absoluta y si la carpeta existe en este equipo."""
    return {n: {k: v for k, v in c.items() if k != "ruta_abs"} |
               {"ruta": c["ruta_abs"], "existe": Path(c["ruta_abs"]).is_dir(), "propio": n in PROPIOS}
            for n, c in priv.proyectos().items()}


def _escalar(valor: str) -> str:
    """El valor tal cual si YAML lo lee igual; si no (dos puntos, #, comillas), entre comillas."""
    try:
        if yaml.safe_load(f"k: {valor}") == {"k": valor}:
            return valor
    except yaml.YAMLError:
        pass
    return '"' + valor.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _guardar(texto: str, comprobar) -> None:
    """Escribe por un temporal y lo valida antes de reemplazar: un proyectos.yaml roto
    dejaría al puente sin privacidad."""
    tmp = priv.ARCHIVO.with_name(priv.ARCHIVO.name + ".tmp")
    fin_de_linea = "\r\n" if b"\r\n" in priv.ARCHIVO.read_bytes() else "\n"  # el que ya tenía
    tmp.write_text(texto, encoding="utf-8", newline=fin_de_linea)
    try:
        comprobar(yaml.safe_load(texto) or {})
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    os.replace(tmp, priv.ARCHIVO)


def agregar(nombre: str, ruta: str, privacidad: str, verificacion: str = "") -> dict:
    nombre = nombre.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", nombre):
        raise ValueError("El nombre va en minúsculas y sin espacios: letras, números, - y _.")
    if privacidad not in PRIVACIDADES:
        raise ValueError(f"La privacidad es {' o '.join(PRIVACIDADES)}.")
    carpeta = Path(ruta.strip().strip('"'))
    if not carpeta.is_absolute():
        raise ValueError("Da la ruta completa, p. ej. D:\\Mi proyecto.")
    carpeta = carpeta.resolve()
    if not carpeta.is_dir():
        raise ValueError(f"No existe la carpeta {carpeta}.")
    actuales = priv.proyectos()
    if nombre in actuales:
        raise ValueError(f"Ya hay un proyecto '{nombre}'. Quítalo primero si quieres cambiarlo.")
    for otro, conf in actuales.items():
        if Path(conf["ruta_abs"]) == carpeta:
            raise ValueError(f"Esa carpeta ya está registrada como '{otro}'.")
    # Gana la ruta más específica: un permite_nube dentro de un solo_local sería un atajo.
    contenedor, conf = priv.proyecto_de_ruta(str(carpeta))
    if contenedor and conf.get("privacidad") == "solo_local" and privacidad != "solo_local":
        raise priv.ErrorPrivacidad(f"Está dentro de '{contenedor}', que es solo_local: el nuevo también debe serlo.")

    try:
        guardada = str(carpeta.relative_to(RAIZ))  # dentro del orquestador, relativa: viaja en USB
    except ValueError:
        guardada = str(carpeta)
    bloque = f"\n{nombre}:\n  ruta: {_escalar(guardada)}\n  privacidad: {privacidad}\n"
    if verificacion.strip():
        bloque += f"  verificacion: {_escalar(verificacion.strip())}\n"
    texto = priv.ARCHIVO.read_text(encoding="utf-8").rstrip("\n") + "\n" + bloque

    def comprobar(datos):
        if datos.get(nombre, {}).get("privacidad") != privacidad or len(datos) != len(actuales) + 1:
            raise RuntimeError("proyectos.yaml quedaría mal formado; no se cambió nada.")
    _guardar(texto, comprobar)
    return listar()[nombre] | {"nombre": nombre}


PERFIL = {  # lo que se puede ajustar de un proyecto, además de ruta y privacidad
    "verificacion": "comando de los tests (corre en el Laboratorio, en una jaula)",
    "entorno": "comando que prepara el entorno de un worktree (si no, se copia el .venv del proyecto con uv)",
    "compilar": "comando que compila (p. ej. PyInstaller + Inno Setup)",
    "migrar": "comando que deja la versión de producción (si no, se usa compilar)",
    "artefactos": "dónde quedan los resultados, separados por ; (p. ej. dist/*.exe; entregas/*.zip)",
    "memoria_mb": "memoria para compilar dentro de la jaula (p. ej. 4096)",
    # Publicar (2026-10-26): «carpeta» si la app corre desde una carpeta de producción aparte (dev → final),
    # «instalable» si se compila un .exe/.zip, «ninguno» si solo vive en el proyecto.
    "publicar_tipo": "carpeta | instalable | ninguno",
    "produccion_ruta": "carpeta de producción (tipo carpeta), p. ej. D:\\Proyecto\\Final",
    "incluir": "qué se publica, lista cerrada separada por ; (p. ej. *.py; templates/*.html)",
    "excluir": "qué no se publica aunque coincida (los secretos nunca se publican)",
    "reiniciar": "comando que relanza producción después de publicar (corre en su carpeta)",
    "salud": "URL que debe responder (p. ej. http://localhost:5000) o comando que debe salir con 0",
    "probar": "comando que abre la app de pruebas desde la zona de pruebas (otro puerto, su propio .env)",
}


def _bloque(lineas: list[str], nombre: str) -> tuple[int, int]:
    """Dónde está el bloque de un proyecto: la línea de su nombre y la siguiente a su última línea con contenido."""
    inicio = next(i for i, l in enumerate(lineas) if re.match(rf"{re.escape(nombre)}\s*:", l))
    fin = next((i for i in range(inicio + 1, len(lineas)) if lineas[i].strip() and not lineas[i][0].isspace()),
               len(lineas))
    while fin > inicio + 1 and not lineas[fin - 1].strip():
        fin -= 1  # el bloque termina en su última línea con contenido
    return inicio, fin


def actualizar(nombre: str, campos: dict) -> dict:
    """Cambia campos del perfil del proyecto en proyectos.yaml (un valor vacío quita el campo)."""
    actuales = priv.proyectos()
    if nombre not in actuales:
        raise ValueError(f"No hay un proyecto «{nombre}».")
    desconocidos = set(campos) - set(PERFIL)
    if desconocidos:
        raise ValueError(f"Campos que no son del perfil: {', '.join(sorted(desconocidos))}.")
    if str(campos.get("memoria_mb") or "").strip() and not str(campos["memoria_mb"]).strip().isdigit():
        raise ValueError("memoria_mb es un número de megas, p. ej. 4096.")
    if str(campos.get("publicar_tipo") or "").strip() not in ("", "carpeta", "instalable", "ninguno"):
        raise ValueError("publicar_tipo es carpeta, instalable o ninguno.")
    lineas = priv.ARCHIVO.read_text(encoding="utf-8").splitlines()
    inicio, fin = _bloque(lineas, nombre)
    bloque = lineas[inicio + 1:fin]
    for campo, valor in campos.items():
        valor = str(valor or "").strip()
        i = next((j for j, l in enumerate(bloque) if re.match(rf"\s+{campo}\s*:", l)), None)
        if not valor:
            if i is not None:
                bloque.pop(i)
        elif i is not None:
            bloque[i] = f"  {campo}: {_escalar(valor)}"
        else:
            bloque.append(f"  {campo}: {_escalar(valor)}")
    texto = "\n".join(lineas[:inicio + 1] + bloque + lineas[fin:]) + "\n"

    def comprobar(datos):
        if set(datos) != set(actuales) or datos[nombre].get("privacidad") != actuales[nombre].get("privacidad"):
            raise RuntimeError("proyectos.yaml quedaría mal formado; no se cambió nada.")
    _guardar(texto, comprobar)
    return listar()[nombre]


def quitar(nombre: str, desde_claude: bool = False) -> dict:
    actuales = priv.proyectos()
    if nombre not in actuales:
        raise ValueError(f"No hay un proyecto '{nombre}'.")
    if nombre in PROPIOS:
        raise ValueError(f"'{nombre}' es parte del orquestador y no se quita.")
    if desde_claude and actuales[nombre].get("privacidad") == "solo_local":
        raise priv.ErrorPrivacidad(
            f"'{nombre}' es solo_local: al quitarlo su carpeta pasaría a la privacidad por defecto. "
            "Solo el dueño lo quita, desde el panel.")

    lineas = priv.ARCHIVO.read_text(encoding="utf-8").splitlines(keepends=True)
    inicio = next(i for i, l in enumerate(lineas) if re.match(rf"{re.escape(nombre)}\s*:", l))
    # El bloque llega hasta la siguiente línea sin sangría (otro proyecto o un comentario suyo).
    fin = next((i for i in range(inicio + 1, len(lineas)) if lineas[i].strip() and not lineas[i][0].isspace()),
               len(lineas))
    texto = re.sub(r"\n{3,}", "\n\n", "".join(lineas[:inicio] + lineas[fin:])).rstrip("\n") + "\n"

    def comprobar(datos):
        if nombre in datos or len(datos) != len(actuales) - 1:
            raise RuntimeError("proyectos.yaml quedaría mal formado; no se cambió nada.")
    _guardar(texto, comprobar)
    return {"nombre": nombre, "ruta": actuales[nombre]["ruta_abs"], "privacidad": actuales[nombre].get("privacidad")}


# ---- Viaje entre equipos: cada proyecto en la carpeta de ESTE equipo ------------------------------
# La carpeta de Neutron viaja (USB, disco portátil, copia) y la letra cambia: en el portátil todo vivía en
# E: y en la oficina en D: (2026-11-05: la copia de D: seguía apuntando a E:\proyecto, y como el disco
# estaba conectado, Neutron trabajaba sobre la copia de otro equipo y git la rechazaba).

ULTIMA_RAIZ = DATOS / "ultima_raiz.txt"


def raiz_anterior() -> Path | None:
    """Dónde corría esta carpeta la última vez: lo anotado en datos\\ o, si no hay, lo que dicen sus
    worktrees (cada .git\\worktrees\\<n>\\gitdir guarda la ruta absoluta de la copia que los creó)."""
    try:
        anotada = ULTIMA_RAIZ.read_text(encoding="utf-8").strip()
        if anotada:
            return Path(anotada)
    except OSError:
        pass
    for gitdir in sorted((RAIZ / ".git" / "worktrees").glob("*/gitdir")):
        destino = Path(gitdir.read_text(encoding="utf-8", errors="replace").strip())
        if destino.name == ".git" and destino.parent.parent.name == "worktrees":  # <raíz>\worktrees\<n>\.git
            return destino.parent.parent.parent
    return None


def ruta_en_este_equipo(actual: Path, anterior: Path | None, raiz: Path, existe=os.path.isdir) -> Path | None:
    """La carpeta de un proyecto en este equipo, o None si no aparece. Si Neutron cambió de unidad y el
    proyecto estaba en la unidad vieja, se busca la misma ruta en la unidad nueva: vinieron juntos, aunque
    la vieja siga conectada. Si no está donde decía, también se busca en la unidad de Neutron."""
    unidad = raiz.drive
    candidata = Path(unidad + str(actual)[len(actual.drive):]) if actual.drive else None
    if candidata and candidata != actual and existe(str(candidata)):
        se_movio = anterior is not None and anterior.drive.lower() != unidad.lower()
        if (se_movio and actual.drive.lower() == anterior.drive.lower()) or not existe(str(actual)):
            return candidata
    return actual if existe(str(actual)) else None


def _fijar_ruta_equipo(nombre: str, ruta: str) -> None:
    """Anota la carpeta del proyecto en este equipo en equipo.yaml (`rutas_proyectos.<equipo>`), que no
    viaja: proyectos.yaml queda igual en los dos equipos. Solo se reescribe ese bloque, al final del
    archivo; lo demás y sus comentarios quedan como estaban."""
    archivo = priv.EQUIPO_YAML
    crudo = archivo.read_bytes() if archivo.is_file() else b""
    texto = crudo.decode("utf-8").replace("\r\n", "\n")
    antes = yaml.safe_load(texto) or {}
    if not isinstance(antes, dict):
        raise RuntimeError("equipo.yaml no tiene la forma esperada; no se cambió nada.")
    todas = {k: dict(v or {}) for k, v in (antes.get("rutas_proyectos") or {}).items()}
    todas.setdefault(priv.equipo(), {})[nombre] = ruta
    lineas = texto.splitlines()
    i = next((j for j, l in enumerate(lineas) if re.match(r"rutas_proyectos\s*:", l)), None)
    if i is not None:  # se quita el bloque viejo: sus líneas con sangría o en blanco
        fin = i + 1
        while fin < len(lineas) and (not lineas[fin].strip() or lineas[fin][:1] in " \t"):
            fin += 1
        lineas = lineas[:i] + lineas[fin:]
    while lineas and not lineas[-1].strip():
        lineas.pop()
    bloque = ["rutas_proyectos:  # la carpeta de cada proyecto en cada equipo (COMPUTERNAME); la anota Neutron"]
    bloque += ["  " + l for l in yaml.safe_dump(todas, allow_unicode=True, sort_keys=True).splitlines()]
    nuevo = "\n".join(lineas + ([""] if lineas else []) + bloque) + "\n"
    despues = yaml.safe_load(nuevo) or {}
    if ({k: v for k, v in despues.items() if k != "rutas_proyectos"} !=
            {k: v for k, v in antes.items() if k != "rutas_proyectos"} or despues.get("rutas_proyectos") != todas):
        raise RuntimeError("equipo.yaml quedaría mal formado; no se cambió nada.")
    fin_de_linea = "\r\n" if b"\r\n" in crudo else "\n"  # el que ya tenía
    tmp = archivo.with_name(archivo.name + ".tmp")
    tmp.write_text(nuevo, encoding="utf-8", newline=fin_de_linea)
    os.replace(tmp, archivo)


def reconectar() -> list[str]:
    """Al arrancar: cada proyecto con ruta absoluta queda en la carpeta de este equipo, y lo que cambió se
    anota en equipo.yaml para la próxima vez. Las rutas relativas viajan con la carpeta y no se tocan.
    Devuelve una línea por proyecto reconectado o perdido."""
    if not priv.equipo():
        return []
    anterior, hechos, propias = raiz_anterior(), [], priv.rutas_de_este_equipo()
    for nombre, conf in priv.proyectos().items():
        if not Path(str(conf.get("ruta", ""))).is_absolute():
            continue
        propia = priv.ruta_propia(nombre, conf, propias)
        if propia and Path(propia).is_dir():
            continue  # este equipo ya sabe dónde está
        actual = Path(str(conf["ruta"]))  # la de por defecto: la propia de este equipo no existe o no hay
        nueva = ruta_en_este_equipo(actual, anterior, RAIZ)
        if nueva is None:
            hechos.append(f"{nombre}: su carpeta no está en este equipo ({propia or actual}). Vuelve a registrarlo "
                          "con la ruta de aquí, o quítalo en Proyectos.")
        elif nueva != actual or propia:
            _fijar_ruta_equipo(nombre, str(nueva))
            hechos.append(f"{nombre}: {propia or actual} → {nueva}")
    try:
        ULTIMA_RAIZ.write_text(str(RAIZ), encoding="utf-8")
    except OSError:
        pass
    return hechos
