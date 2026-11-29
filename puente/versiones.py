"""Versiones que funcionan (Neutron v2, sección 5.5 del diseño).

Cada «Aceptar» es un punto de guardado en git con la marca «funciona»; «Volver atrás»
regresa al último punto con esa marca. Por debajo es git, pero la persona nunca lo ve:

  aceptar      → commit «Neutron: <título>» y etiqueta ligera neutron/funciona/<n>.
  historial    → las versiones aceptadas, de la más nueva a la más vieja.
  ultima       → la más nueva (o None si todavía no hay ninguna).
  volver_atras → deja la carpeta como esa versión; lo que se descartaría (cambios sin
                 guardar, archivos nuevos o commits posteriores) se guarda antes en una
                 rama neutron/descartado/<AAAAMMDD-HHMMSS>, para que nada se pierda.
"""

import time
from . import procesos

PREFIJO = "neutron/funciona"
DESCARTADO = "neutron/descartado"
AUTOR = ("-c", "user.name=Neutron", "-c", "user.email=neutron@localhost")


def _git(carpeta, *args, revisar: bool = True) -> str:
    r = procesos.correr(["git", "-C", str(carpeta), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if revisar and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])}: {(r.stderr or r.stdout).strip()[:400]}")
    return r.stdout


def _repositorio(carpeta) -> str:
    """Exige que la carpeta sea un repositorio git, con un error claro si no lo es."""
    r = procesos.correr(["git", "-C", str(carpeta), "rev-parse", "--is-inside-work-tree"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0 or r.stdout.strip() != "true":
        raise ValueError(f"«{carpeta}» no es un repositorio de git: inicialízalo con git init.")
    return str(carpeta)


def _cambios(carpeta) -> list[str]:
    return [l for l in _git(carpeta, "status", "--porcelain", "--untracked-files=all").splitlines() if l]


def _tags(carpeta) -> list[str]:
    return [l.strip() for l in _git(carpeta, "tag", "-l", f"{PREFIJO}/*").splitlines() if l.strip()]


def _numero(etiqueta: str) -> int | None:
    try:
        return int(etiqueta.rsplit("/", 1)[1])
    except (ValueError, IndexError):
        return None


def _siguiente(carpeta) -> int:
    numeros = [n for n in (_numero(t) for t in _tags(carpeta)) if n is not None]
    return max(numeros, default=0) + 1


def _titulo_de(carpeta, sha: str) -> str:
    asunto = _git(carpeta, "log", "-1", "--format=%s", sha).strip()
    prefijo = "Neutron: "
    return asunto[len(prefijo):] if asunto.startswith(prefijo) else asunto


def aceptar(carpeta, titulo) -> dict:
    """Guarda el estado actual como una versión que funciona. Si no hay cambios, no
    falla: marca el commit actual con la etiqueta siguiente."""
    carpeta = _repositorio(carpeta)
    if _cambios(carpeta):
        _git(carpeta, "add", "-A")
        _git(carpeta, *AUTOR, "commit", "-q", "-m", f"Neutron: {titulo}")
    sha = _git(carpeta, "rev-parse", "HEAD").strip()
    n = _siguiente(carpeta)
    _git(carpeta, "tag", f"{PREFIJO}/{n}", sha)
    return {"version": n, "commit": sha, "titulo": titulo}


def historial(carpeta) -> list[dict]:
    """Las versiones aceptadas, de la más nueva a la más vieja."""
    carpeta = _repositorio(carpeta)
    salida = []
    for etiqueta in _tags(carpeta):
        n = _numero(etiqueta)
        if n is None:
            continue
        sha = _git(carpeta, "rev-parse", f"{etiqueta}^{{commit}}").strip()
        salida.append({"version": n, "commit": sha,
                       "fecha": _git(carpeta, "log", "-1", "--format=%cI", sha).strip(),
                       "titulo": _titulo_de(carpeta, sha)})
    salida.sort(key=lambda v: v["version"], reverse=True)
    return salida


def ultima(carpeta) -> dict | None:
    h = historial(carpeta)
    return h[0] if h else None


def volver_atras(carpeta, a: int | None = None) -> dict:
    """Deja la carpeta como la versión `a` (o la última). Lo que se descartaría se guarda
    antes en una rama neutron/descartado/<fecha>: nada se pierde."""
    carpeta = _repositorio(carpeta)
    if a is None:
        v = ultima(carpeta)
        if v is None:
            raise ValueError("No hay versiones aceptadas todavía: acepta una para poder volver atrás.")
        n = v["version"]
    else:
        n = a
        if f"{PREFIJO}/{n}" not in _tags(carpeta):
            raise ValueError(f"No existe la versión {n}: primero acéptala para poder volver a ella.")
    etiqueta = f"{PREFIJO}/{n}"
    sucio = bool(_cambios(carpeta))  # cambios sin guardar o archivos nuevos
    adelante = _git(carpeta, "rev-list", "--count", f"{etiqueta}..HEAD").strip() != "0"  # commits posteriores
    guardado_en = None
    if sucio or adelante:
        guardado_en = f"{DESCARTADO}/{time.strftime('%Y%m%d-%H%M%S')}"
        rama = _git(carpeta, "rev-parse", "--abbrev-ref", "HEAD").strip()
        _git(carpeta, "checkout", "-q", "-b", guardado_en)
        if sucio:
            _git(carpeta, "add", "-A")
            _git(carpeta, *AUTOR, "commit", "-q", "-m", "Descartado al volver atrás")
        if rama != "HEAD":
            _git(carpeta, "checkout", "-q", rama)
        else:
            _git(carpeta, "checkout", "-q", "--detach")
    _git(carpeta, "reset", "--hard", etiqueta)
    _git(carpeta, "clean", "-fd")  # sin -x: .venv/ y salida/ (ignorados) se quedan
    return {"version": n, "guardado_en": guardado_en}
