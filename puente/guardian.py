"""El guardián de Neutron v2: comprobaciones protegidas y revisión sin opiniones
(DISENO_NEUTRON_V2.md, secciones 5.3 y 5.4).

Ningún modelo decide aquí: solo reglas deterministas. El guardián carga el
`checks.yaml` de una plantilla, sella con sha256 las rutas protegidas, y al
terminar una tarea comprueba que:

- solo se tocaron los archivos permitidos (alcance);
- los archivos protegidos no cambiaron (sus huellas o el git diff contra la base);
- no hay secretos en lo que se añadió;
- las comprobaciones de `checks.yaml` pasan (o quedan pendientes, como el
  navegador, que probará la sala de pruebas).

Todo devuelve problemas en español para una persona no técnica: lista vacía
cuando está bien, y nunca el valor completo de un secreto.
"""

import fnmatch
import hashlib
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

import yaml
from . import procesos

# Patrones de secreto que no pueden aparecer en lo añadido. El nombre de cada
# uno es lo que se muestra: nunca el valor que casó.
_SECRETOS = (
    ("una llave «sk-…»", re.compile(r"sk-[A-Za-z0-9]{20,}")),
    ("una llave «nvapi-…» de NVIDIA", re.compile(r"nvapi-[A-Za-z0-9_-]{20,}")),
    ("una llave de AWS «AKIA…»", re.compile(r"AKIA[0-9A-Z]{16}")),
    ("una clave privada", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("una contraseña o token escrito en el código",
     re.compile(r"(?i)(password|contraseña|api_key|apikey|token)\s*[:=]\s*['\"][^'\"]{8,}['\"]")),
)


def leer_checks(carpeta) -> dict:
    """Carga `checks.yaml` de la carpeta. Si falta o está mal escrito, lanza un
    ValueError con un mensaje claro en español."""
    ruta = Path(carpeta) / "checks.yaml"
    if not ruta.is_file():
        raise ValueError(f"No se encontró checks.yaml en {carpeta}: sin comprobaciones no se puede revisar nada.")
    try:
        with ruta.open("r", encoding="utf-8") as f:
            datos = yaml.safe_load(f)
    except yaml.YAMLError as e:
        raise ValueError(f"checks.yaml está mal escrito: {e}") from e
    if not isinstance(datos, dict):
        raise ValueError("checks.yaml debe ser un mapa con «checks» y «protegidos».")
    return datos


def _sha256(archivo: Path) -> str:
    return hashlib.sha256(archivo.read_bytes()).hexdigest()


def huellas(carpeta, protegidos) -> dict[str, str]:
    """El sha256 de cada archivo bajo cada ruta protegida. Una ruta que es una
    carpeta incluye todo lo de dentro. Las claves son rutas relativas con «/»."""
    base = Path(carpeta)
    resultado: dict[str, str] = {}
    for ruta in protegidos:
        destino = base / ruta
        if destino.is_dir():
            for f in sorted(destino.rglob("*")):
                if f.is_file():
                    resultado[f.relative_to(base).as_posix()] = _sha256(f)
        elif destino.is_file():
            resultado[destino.relative_to(base).as_posix()] = _sha256(destino)
        # si no existe, no hay nada que sellar
    return resultado


def _git(carpeta, *args) -> subprocess.CompletedProcess:
    return procesos.correr(["git", "-C", str(carpeta), *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")


def _estado_git(carpeta: Path, base: str) -> tuple[list[str], list[str]]:
    """(archivos seguidos cambiados desde base, archivos nuevos sin seguimiento
    y no ignorados)."""
    seguidos = [l.strip() for l in _git(carpeta, "diff", "--name-only", base).stdout.splitlines() if l.strip()]
    nuevos = [l.strip() for l in _git(carpeta, "ls-files", "--others", "--exclude-standard").stdout.splitlines()
              if l.strip()]
    return seguidos, nuevos


def _lineas_anadidas_tracked(carpeta: Path, base: str) -> dict[str, list[str]]:
    """Las líneas «+» del git diff contra base, agrupadas por archivo."""
    por_archivo: dict[str, list[str]] = {}
    actual = None
    for linea in _git(carpeta, "diff", "--no-color", base).stdout.splitlines():
        if linea.startswith("+++ b/"):
            actual = linea[len("+++ b/"):]
        elif linea.startswith("+") and not linea.startswith("+++") and actual:
            por_archivo.setdefault(actual, []).append(linea[1:])
    return por_archivo


def _secreto_en_linea(archivo: str, linea: str) -> list[str]:
    """Los problemas (uno por línea) que casan con los patrones de secreto."""
    for tipo, patron in _SECRETOS:
        if patron.search(linea):
            return [f"secreto en {archivo}: {tipo}"]
    return []


def _es_protegido(archivo: str, protegidos) -> bool:
    """True si el archivo está bajo alguna ruta protegida (carpeta o archivo)."""
    a = archivo.replace("\\", "/")
    for ruta in protegidos:
        ruta = str(ruta).replace("\\", "/").rstrip("/")
        if a == ruta or a.startswith(ruta + "/"):
            return True
    return False


def revisar(carpeta, base, permitidos=None, protegidos=None, huellas_base=None) -> list[str]:
    """Revisa la carpeta contra el commit `base` y devuelve los problemas en
    español (lista vacía si todo está bien):

    1. archivos cambiados fuera de `permitidos` (patrones fnmatch), solo si se da;
    2. archivos protegidos que cambiaron (huellas_base o git diff);
    3. secretos en lo añadido (líneas «+» del diff y archivos nuevos).
    """
    carpeta = Path(carpeta)
    seguidos, nuevos = _estado_git(carpeta, base)
    cambiados = list(dict.fromkeys(seguidos + nuevos))
    problemas: list[str] = []

    # 1. Alcance: nada fuera de lo permitido.
    if permitidos is not None:
        for archivo in cambiados:
            if not any(fnmatch.fnmatch(archivo, patron) for patron in permitidos):
                problemas.append(f"archivo fuera de lo permitido: {archivo}")

    # 2. Protegidos: no pueden cambiar.
    if protegidos:
        if huellas_base is not None:
            actuales = huellas(carpeta, protegidos)
            for archivo, huella in huellas_base.items():
                actual = actuales.get(archivo)
                if actual is None:
                    problemas.append(f"desapareció un archivo protegido: {archivo}")
                elif actual != huella:
                    problemas.append(f"cambió un archivo protegido: {archivo}")
            for archivo in actuales:
                if archivo not in huellas_base:
                    problemas.append(f"apareció un archivo protegido nuevo: {archivo}")
        else:
            for archivo in cambiados:
                if _es_protegido(archivo, protegidos):
                    problemas.append(f"cambió un archivo protegido: {archivo}")

    # 3. Secretos en lo añadido.
    for archivo, lineas in _lineas_anadidas_tracked(carpeta, base).items():
        for linea in lineas:
            problemas += _secreto_en_linea(archivo, linea)
    for archivo in nuevos:
        destino = carpeta / archivo
        if destino.is_file():
            for linea in destino.read_text(encoding="utf-8", errors="replace").splitlines():
                problemas += _secreto_en_linea(archivo, linea)

    return problemas


def _comando(check: dict, carpeta: Path, python: str, tiempo_s: int, nombre: str, critico: bool) -> dict:
    comando = str(check.get("comando") or "").strip()
    if not comando:
        return {"nombre": nombre, "tipo": "comando", "critico": critico, "estado": "fallo",
                "salida": "la comprobación no dice qué comando ejecutar.", "segundos": 0.0}
    partes = shlex.split(comando, posix=False)
    if partes and partes[0].startswith("python"):  # «python», «python3», «python.exe»…
        partes[0] = python
    inicio = time.time()
    try:
        r = procesos.correr(partes, cwd=str(carpeta), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=tiempo_s)
    except subprocess.TimeoutExpired:
        return {"nombre": nombre, "tipo": "comando", "critico": critico, "estado": "fallo",
                "salida": f"se pasó del tiempo límite de {tiempo_s} segundos.",
                "segundos": round(time.time() - inicio, 2)}
    except OSError as e:
        return {"nombre": nombre, "tipo": "comando", "critico": critico, "estado": "fallo",
                "salida": f"no se pudo ejecutar: {e}", "segundos": round(time.time() - inicio, 2)}
    salida = ((r.stdout or "") + (r.stderr or ""))[-2000:]
    return {"nombre": nombre, "tipo": "comando", "critico": critico,
            "estado": "paso" if r.returncode == 0 else "fallo",
            "salida": salida, "segundos": round(time.time() - inicio, 2)}


def _archivo(check: dict, carpeta: Path, nombre: str, critico: bool) -> dict:
    ruta = str(check.get("ruta") or "").strip()
    if not ruta:
        return {"nombre": nombre, "tipo": "archivo", "critico": critico, "estado": "fallo",
                "salida": "la comprobación no dice qué archivo mirar (ruta).", "segundos": 0.0}
    destino = carpeta / ruta
    if not destino.is_file():
        return {"nombre": nombre, "tipo": "archivo", "critico": critico, "estado": "fallo",
                "salida": f"no existe el archivo: {ruta}", "segundos": 0.0}
    if destino.stat().st_size == 0:
        return {"nombre": nombre, "tipo": "archivo", "critico": critico, "estado": "fallo",
                "salida": f"el archivo está vacío: {ruta}", "segundos": 0.0}
    return {"nombre": nombre, "tipo": "archivo", "critico": critico, "estado": "paso",
            "salida": f"el archivo existe y no está vacío: {ruta}", "segundos": 0.0}


def _python_del_proyecto(carpeta: Path) -> str:
    """El python del `.venv` de la carpeta (si lo hay); si no, el de este proceso."""
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python"):
        venv = carpeta / rel
        if venv.is_file():
            return str(venv)
    return sys.executable


def comprobar(carpeta, python=None, tiempo_s=120) -> list[dict]:
    """Corre en orden los checks de `checks.yaml` y devuelve un resultado por
    check: {nombre, tipo, critico, estado, salida, segundos}. Un «navegador» no
    se corre: queda «pendiente» (lo hará la sala de pruebas).

    Si no se pasa un `python`, se usa el del `.venv` de la carpeta (si existe);
    si no hay, el de este proceso. Nunca falla por no haber `.venv`."""
    datos = leer_checks(carpeta)
    checks = datos.get("checks")
    if not isinstance(checks, list):
        checks = []
    carpeta = Path(carpeta)
    if python is None:
        python = _python_del_proyecto(carpeta)
    resultados: list[dict] = []
    for check in checks:
        if not isinstance(check, dict):
            resultados.append({"nombre": "comprobación inválida", "tipo": "?",
                               "critico": False, "estado": "fallo",
                               "salida": "la comprobación no es un objeto válido.", "segundos": 0.0})
            continue
        nombre = check.get("nombre") or "comprobación"
        tipo = str(check.get("tipo") or "").strip().lower()
        critico = bool(check.get("critico", False))
        if tipo == "comando":
            resultados.append(_comando(check, carpeta, python, tiempo_s, nombre, critico))
        elif tipo == "archivo":
            resultados.append(_archivo(check, carpeta, nombre, critico))
        elif tipo == "navegador":
            resultados.append({"nombre": nombre, "tipo": tipo, "critico": critico,
                               "estado": "pendiente",
                               "salida": "pendiente: lo probará la sala de pruebas.",
                               "segundos": 0.0})
        else:
            resultados.append({"nombre": nombre, "tipo": tipo, "critico": critico,
                               "estado": "fallo",
                               "salida": f"tipo de comprobación desconocido: «{tipo}».",
                               "segundos": 0.0})
    return resultados


def aprobado(resultados) -> bool:
    """True si ningún check crítico quedó en «fallo», «pendiente» o «no_comprobado».
    Los no críticos en esos estados no impiden aprobar."""
    _NO_APRUEBA = ("fallo", "pendiente", "no_comprobado")
    return not any(r.get("estado") in _NO_APRUEBA and r.get("critico") for r in resultados)
