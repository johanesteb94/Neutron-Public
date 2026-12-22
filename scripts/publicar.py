"""Arma una copia limpia de Neutron lista para publicar en GitHub.

Destino por defecto: publicacion\\neutron (se borra y se rehace). Copia solo los
archivos versionados que devuelve `git ls-files`, sin la documentación ni las
carpetas internas. Escribe un `proyectos.yaml` de ejemplo y copia la documentación
de `publicacion/plantilla/` a la raíz (el README reemplaza al interno y
gitignore.txt pasa a ser .gitignore).

Al final revisa la copia: devuelve bloqueantes (cosas personales que no pueden
quedar) y avisos (cosas para que el dueño revise). Con bloqueantes, borra la copia.

  .venv\\Scripts\\python.exe scripts\\publicar.py            solo arma y revisa la copia
  .venv\\Scripts\\python.exe scripts\\publicar.py --repo     además la lleva al repo público

El repo público (2026-11-29: «que se publique la versión limpia y mi versión») es una carpeta APARTE con su propio git
y SIN el historial del privado (que tuvo proyectos.yaml y TABLERO.md): por omisión <carpeta de arriba>\\Neutron-publico.
Cada --repo deja ahí un commit con la versión limpia del commit privado actual. Nunca sube nada: subir es del dueño
(`git -C <repo> push`, cuando tenga su remoto). Su versión sigue en el repo privado de siempre.
"""

import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path


RAIZ = Path(__file__).resolve().parent.parent
PLANTILLA = RAIZ / "publicacion" / "plantilla"
PALABRAS_PERSONALES = RAIZ / "publicacion" / "palabras-personales.txt"
DESTINO_POR_DEFECTO = RAIZ / "publicacion" / "neutron"
REPO_PUBLICO = RAIZ.parent / "Neutron-publico"
# Datos de terceros con nombres propios que no son del dueño (autores de tipografías de Google).
EXENTOS = ("skill/ui-ux-pro-max/data/",)
EQUIPO_YAML = RAIZ / "equipo.yaml"


def autor_publico(archivo: Path | None = None) -> tuple[str, ...]:
    """Con qué se firman los commits públicos: `publicar: {nombre, correo}` de equipo.yaml (no viaja por git). El
    correo debe ser el noreply de la cuenta del dueño, «<id>+<usuario>@users.noreply.github.com»: GitHub atribuye
    «<usuario>@users.noreply.github.com» a la cuenta que se llame así (2026-11-29: «neutron@…» puso de contribuidor a
    un desconocido, la cuenta «Neutron»). Sin configurar, no se firma nada."""
    import yaml
    try:
        datos = yaml.safe_load((archivo or EQUIPO_YAML).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        datos = {}
    conf = datos.get("publicar") or {} if isinstance(datos, dict) else {}
    nombre, correo = str(conf.get("nombre") or "").strip(), str(conf.get("correo") or "").strip()
    if not nombre or not re.fullmatch(r"\d+\+[A-Za-z0-9-]+@users\.noreply\.github\.com", correo):
        raise RuntimeError("Falta con qué firmar la versión pública: en equipo.yaml, «publicar: {nombre: …, correo: "
                           "<id>+<usuario>@users.noreply.github.com}» (el noreply de TU cuenta; lo ves en GitHub → "
                           "Settings → Emails).")
    return ("-c", f"user.name={nombre}", "-c", f"user.email={correo}")

# Documentación que va a la raíz de la copia (README reemplaza al interno).
DOCS = ("README.md", "ALCANCE.md", "INSTALAR.md", "USO.md", "SEGURIDAD.md", "CONTRIBUIR.md", "LICENSE")

# El nombre del autor se permite SOLO en la licencia (la firma legal). En cualquier
# otro archivo una palabra personal es bloqueante (no un aviso): si se cuela, no se publica.
FIRMA = {"LICENSE"}

# Archivos internos que no van a la raíz de la copia.
INTERNOS = {
    "PLAN.md", "PROGRESO.md", "PLAN_LABORATORIO.md", "CLAUDE.md", "AGENTS.md",
    "TABLERO.md", "COLABORAR.md", "DISENO_NEUTRON_V2.md", "OBJETIVO.md", "proyectos.yaml",
}
CARPETAS_INTERNAS = {"publicacion", "historial", "Modelo", ".claude", "mis-proyectos", "sandbox",
                     # 2026-11-29, revisión del dueño: bocetos, decisiones, obras y el directorio son del trabajo de
                     # este equipo, no de quien descarga Neutron.
                     "borradores", "decisiones", "obras", "directorio",
                     # 2026-12-21: las memorias de Claude respaldadas en el privado (personales).
                     "respaldo-memorias"}
# Rutas que tampoco van: el disco del encuentro (dos equipos de una misma persona) y .env.ejemplo (setup.ps1 crea el
# .env solo; las llaves se ponen en el panel). proyectos.yaml lo crea Neutron desde proyectos.ejemplo.yaml.
RUTAS_INTERNAS = ("plantillas/encuentro/", "Sincronizar.bat", ".env.ejemplo",
                  # 2026-12-22, decisión del dueño: el seguimiento de su repositorio es solo de su versión.
                  "puente/estadisticas_publicas.py", "puente/rutas/repositorio.py", "tests/test_estadisticas_publicas.py", "scripts/instalador_publico.ps1",
                  # Pruebas de los documentos internos que no van (directorio/ y obras/).
                  "tests/test_directorio_neutron.py", "tests/test_obra_ayuda.py")
# Lo que la copia pública trae aparte de los archivos versionados (README con GIF, imágenes): publicacion/plantilla/medios.
MEDIOS = "medios"

# Lo que solo lleva la versión del dueño dentro de un archivo que sí se publica: un bloque entre líneas con
# la marca más «inicio» y la marca más «fin», o una línea suelta con la marca más «linea».
MARCA = "solo-" + "privado:"
CON_MARCAS = {".py", ".html", ".md"}

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Una o dos barras: dentro del código Python las rutas van escapadas; con una sola barra
# en la expresión, la revisión daba «0 avisos» habiendo una ruta personal en aislamiento.py.
RUTA_USUARIO = re.compile(r"(?i)[A-Za-z]:\\{1,2}Users\\{1,2}[^\s\\\"']+")
TOPE_ARCHIVO = 2_000_000


def _git_ls_files() -> list[Path]:
    """Rutas versionadas relativas a RAIZ; nunca recurre a recorrer la carpeta."""
    try:
        resultado = subprocess.run(
            ["git", "ls-files", "-z"], cwd=RAIZ, check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
    except (OSError, subprocess.CalledProcessError) as e:
        raise RuntimeError(
            f"No se pudo ejecutar `git ls-files` en {RAIZ}: {e}. "
            "No se publica una copia sin la lista de archivos versionados."
        ) from e
    return [Path(os.fsdecode(nombre)) for nombre in resultado.stdout.split(b"\0") if nombre]


def _borrar(destino: Path) -> None:
    """Borra también copias con objetos de .git u otros archivos de solo lectura."""
    def reintentar(func, ruta, _):
        os.chmod(ruta, stat.S_IWRITE)
        func(ruta)

    shutil.rmtree(destino, onerror=reintentar)


def sin_lo_privado(texto: str, nombre: str = "") -> str:
    """Quita los bloques y líneas marcados. Una marca sin cerrar es un error: no se publica a medias."""
    salida, dentro = [], False
    for linea in texto.splitlines(keepends=True):
        if MARCA + "inicio" in linea or MARCA + "fin" in linea:
            abre = MARCA + "inicio" in linea
            if abre == dentro:
                raise ValueError(f"{nombre}: marca «{MARCA}» sin su pareja")
            dentro = abre
        elif not dentro and MARCA + "linea" not in linea:
            salida.append(linea)
    if dentro:
        raise ValueError(f"{nombre}: falta «{MARCA}fin»")
    return "".join(salida)


def _copiar(destino: Path) -> None:
    for rel in _git_ls_files():
        if not rel.parts:
            continue
        if rel.parts[0] in CARPETAS_INTERNAS:
            continue
        if rel.as_posix().startswith(RUTAS_INTERNAS):
            continue
        if len(rel.parts) == 1 and (rel.name in INTERNOS or rel.name.startswith("DISENO_")
                                   or rel.suffix.lower() == ".docx"):
            continue
        if "mis-plataformas.md" in rel.name:
            continue
        final = destino / rel
        final.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(RAIZ / rel, final)
        if rel.suffix.lower() in CON_MARCAS:
            datos = final.read_bytes()
            if MARCA.encode() in datos:
                final.write_bytes(sin_lo_privado(datos.decode("utf-8"), rel.as_posix()).encode("utf-8"))
    if (PLANTILLA / MEDIOS).is_dir():
        shutil.copytree(PLANTILLA / MEDIOS, destino / MEDIOS)
    for nombre in DOCS:
        shutil.copy2(PLANTILLA / nombre, destino / nombre)
    shutil.copy2(PLANTILLA / "gitignore.txt", destino / ".gitignore")


def _llaves() -> list[str]:
    """Las llaves del .env real, igual que empaquetar.revisar_compartir."""
    env = RAIZ / ".env"
    if not env.exists():
        return []
    return [l.split("=", 1)[1].strip() for l in env.read_text(encoding="utf-8").splitlines()
            if "=" in l and not l.startswith("#") and len(l.split("=", 1)[1].strip()) > 8]


def _palabras() -> list[tuple[str, bool]]:
    """(palabra, es_firma) de publicacion/palabras-personales.txt, una por línea.

    Las que empiezan con «=» son el nombre del autor: solo se permiten en LICENSE.
    Las demás bloquean en cualquier archivo. Las líneas con «#» son comentarios.
    """
    if not PALABRAS_PERSONALES.exists():
        return []
    salida = []
    for linea in PALABRAS_PERSONALES.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#"):
            continue
        salida.append((linea[1:].strip(), True) if linea.startswith("=") else (linea, False))
    return salida


def _patron(palabra: str) -> re.Pattern:
    """Coincidencia por palabra completa cuando la palabra es alfanumérica: así una
    palabra no cuenta si está pegada a otras letras (por ejemplo, dentro del nombre de
    una librería). El guion bajo separa: «nombre_config» sí cuenta (así se coló un nombre
    de proyecto en un comentario, 2026-11-30). Los símbolos van tal cual."""
    if palabra.isalnum():
        return re.compile(rf"(?<![^\W_]){re.escape(palabra)}(?![^\W_])", re.IGNORECASE)
    return re.compile(re.escape(palabra), re.IGNORECASE)


def _texto_wav(datos: bytes) -> str:
    """Lo que puede traer texto en un .wav: todo menos las muestras (`data`). Leídas como letras, las muestras de una voz
    formaron por azar una palabra personal (2026-12-22). Si no es un RIFF bien formado, se revisa entero."""
    if datos[:4] != b"RIFF" or datos[8:12] != b"WAVE":
        return datos.decode("utf-8", errors="ignore")
    partes, i = [], 12
    while i + 8 <= len(datos):
        tipo, largo = datos[i:i + 4], int.from_bytes(datos[i + 4:i + 8], "little")
        if tipo != b"data":
            partes.append(datos[i:i + 8 + largo])
        i += 8 + largo + largo % 2
    partes.append(datos[i:])   # lo que venga pegado después del último bloque
    return "\n".join(x.decode("utf-8", errors="ignore") for x in partes)


def _revisar(destino: Path) -> tuple[list[str], list[str]]:
    """(bloqueantes, avisos) de la copia. Bloqueantes: cosas personales que no pueden
    quedar (llaves, .env, memorias, palabras personales; el nombre solo en LICENSE).
    Avisos: correos y rutas de usuario, para que el dueño los revise."""
    bloqueantes: list[str] = []
    avisos: list[str] = []
    llaves = _llaves()
    patrones = [(_patron(palabra), palabra, firma) for palabra, firma in _palabras()]
    for actual, subcarpetas, nombres in os.walk(destino):
        actual = Path(actual)
        for d in list(subcarpetas):
            r = (actual / d).relative_to(destino).as_posix()
            if d == ".git":
                bloqueantes.append(f"{r}: carpeta .git")
            elif d in ("memorias-claude", "contexto"):
                bloqueantes.append(f"{r}: carpeta {d}")
        for nombre in nombres:
            p = actual / nombre
            r = p.relative_to(destino).as_posix()
            if nombre == ".env":
                bloqueantes.append(f"{r}: archivo .env")
                continue
            if "mis-plataformas.md" in nombre:
                bloqueantes.append(f"{r}: mis-plataformas.md")
                continue
            if p.stat().st_size >= TOPE_ARCHIVO:
                continue
            try:
                texto = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for llave in llaves:
                if llave in texto:
                    bloqueantes.append(f"{r}: contiene una llave del .env")
                    break
            if p.suffix.lower() == ".wav":
                texto = _texto_wav(p.read_bytes())
            for i, linea in enumerate(texto.splitlines(), 1):
                for m in EMAIL.finditer(linea):
                    avisos.append(f"{r}:{i}: correo {m.group(0)}")
                for m in RUTA_USUARIO.finditer(linea):
                    avisos.append(f"{r}:{i}: ruta {m.group(0)}")
                for patron, palabra, firma in patrones:
                    if r.startswith(EXENTOS):
                        break
                    if patron.search(linea):
                        # La firma del autor solo vale en LICENSE; en el resto, bloquea.
                        if firma and r in FIRMA:
                            continue
                        bloqueantes.append(f"{r}:{i}: palabra personal «{palabra}»")
    return bloqueantes, avisos


def publicar(destino: Path | None = None) -> dict:
    """Arma la copia limpia, la revisa y devuelve {'destino', 'archivos', 'bloqueantes',
    'avisos'}. Con bloqueantes, borra la copia (la salida con código 1 la decide quien llama)."""
    destino = (destino or DESTINO_POR_DEFECTO).resolve()
    if destino.exists():
        _borrar(destino)
    destino.mkdir(parents=True)
    _copiar(destino)
    bloqueantes, avisos = _revisar(destino)
    archivos = sum(1 for p in destino.rglob("*") if p.is_file())
    resultado = {"destino": destino, "archivos": archivos, "bloqueantes": bloqueantes, "avisos": avisos}
    if bloqueantes:
        _borrar(destino)
    return resultado


def _git_pub(repo: Path, *args) -> str:
    r = subprocess.run(["git", "-C", str(repo), *autor_publico(), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])}: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def llevar_al_repo(copia: Path, repo: Path | None = None) -> dict:
    """Pone la copia limpia en el repo público (su propio git, sin el historial del privado) y hace un commit si
    cambió algo. Lo que ya no está en la copia se borra del repo; .git no se toca. No sube nada."""
    repo = Path(repo or REPO_PUBLICO).resolve()
    repo.mkdir(parents=True, exist_ok=True)
    if not (repo / ".git").exists():
        _git_pub(repo, "init", "-q", "-b", "main")
    for p in list(repo.iterdir()):
        if p.name != ".git":
            _borrar(p) if p.is_dir() else p.unlink()
    for p in Path(copia).iterdir():
        shutil.copytree(p, repo / p.name) if p.is_dir() else shutil.copy2(p, repo / p.name)
    _git_pub(repo, "add", "-A")
    estado = _git_pub(repo, "status", "--porcelain")
    if not estado.strip():
        return {"repo": repo, "commit": "", "cambios": 0}
    privado = subprocess.run(["git", "-C", str(RAIZ), "rev-parse", "--short", "HEAD"], capture_output=True,
                             text=True).stdout.strip() or "?"
    _git_pub(repo, "commit", "-q", "-m", f"Neutron {time.strftime('%Y.%m.%d')} (versión limpia de {privado})")
    return {"repo": repo, "commit": _git_pub(repo, "rev-parse", "--short", "HEAD").strip(),
            "cambios": len(estado.splitlines())}


def _main() -> None:
    al_repo = "--repo" in sys.argv[1:]
    if [a for a in sys.argv[1:] if a != "--repo"]:
        print("Uso: .venv\\Scripts\\python.exe scripts\\publicar.py [--repo]")
        sys.exit(0)
    r = publicar()
    print(f"Destino: {r['destino']}")
    print(f"Archivos: {r['archivos']}")
    if r["bloqueantes"]:
        print("BLOQUEANTES (se borró la copia):")
        for b in r["bloqueantes"]:
            print("  " + b)
        sys.exit(1)
    print("Avisos (revisar antes de publicar):")
    for a in r["avisos"]:
        print("  " + a)
    print("Listo. La copia está en", r["destino"])
    if al_repo:
        l = llevar_al_repo(r["destino"])
        if l["commit"]:
            print(f"Repo público: {l['repo']} · commit {l['commit']} ({l['cambios']} archivo(s)). "
                  f"Para subirlo: git -C \"{l['repo']}\" push (cuando tenga su remoto).")
        else:
            print(f"Repo público: {l['repo']} · sin cambios desde la última versión.")


if __name__ == "__main__":
    _main()
