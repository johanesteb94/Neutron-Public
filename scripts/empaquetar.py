"""Arma los paquetes de Neutron en dist\\.

- Neutron-<fecha>-personal.zip: todo lo del dueño para llevar en la USB a su otro
  equipo: incluye .env, la historia de git, el sandbox, la bandeja y el contexto.
- Neutron-<fecha>-compartir.zip: para otra persona: sin llaves, sin historia, sin
  proyectos ni consultas del dueño; proyectos.yaml de ejemplo.

Lo que es de cada equipo no va en ninguno (lo recrea Neutron.bat): .venv, datos\\,
worktrees\\ y los entornos del sandbox.

  .venv\\Scripts\\python.exe scripts\\empaquetar.py
"""

import os
import sys
import zipfile
from datetime import date
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DIST = RAIZ / "dist"
DE_CADA_EQUIPO = {".venv", "venv", "datos", "worktrees", "dist", "build", "__pycache__", ".pytest_cache",
                  "node_modules", "cache-uv", "releases", "app"}  # app: el .exe del dueño (se construye)
PERSONAL = {".env", ".git", "bandeja", "contexto", "memorias-claude", "sandbox", "Modelo", ".claude", "mis-proyectos", "equipo.yaml",
            "PROGRESO.md", "PLAN.md", "proyectos.yaml", "historial"}
PROYECTOS_EJEMPLO = """\
# Proyectos registrados en Neutron. Lo normal es registrarlos desde Claude
# («registra mi proyecto D:\\MiProyecto en Neutron») o desde el panel (Proyectos).
# privacidad: solo_local  -> nada de su contenido sale a la nube (APIs ni IAs web)
#             permite_nube
# La ruta se compara por prefijo: cualquier archivo dentro de ella es del proyecto.

orq-sandbox:
  ruta: sandbox            # relativa a la carpeta de Neutron: para practicar
  privacidad: permite_nube
  verificacion: .venv\\Scripts\\python.exe -m pytest -q

orquestador:
  ruta: .
  privacidad: permite_nube
  verificacion: .venv\\Scripts\\python.exe -m pytest -q
"""


def archivos(compartir: bool):
    """(ruta en disco, ruta en el zip). No sigue junctions ni enlaces."""
    for carpeta, subcarpetas, nombres in os.walk(RAIZ):
        actual = Path(carpeta)
        rel = actual.relative_to(RAIZ)
        subcarpetas[:] = [d for d in subcarpetas
                          if d not in DE_CADA_EQUIPO and not d.startswith((".venv-", "app-viejo-"))  # apartados
                          and not os.path.isjunction(actual / d)
                          and not (compartir and rel == Path(".") and d in PERSONAL)]
        for n in nombres:
            if n.endswith((".pyc", ".tmp")) or (compartir and rel == Path(".") and n in PERSONAL):
                continue
            if compartir and n.endswith(".docx"):
                continue
            yield actual / n, Path("Neutron") / rel / n


def armar(compartir: bool) -> Path:
    DIST.mkdir(exist_ok=True)
    destino = DIST / f"Neutron-{date.today()}-{'compartir' if compartir else 'personal'}.zip"
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for origen, en_zip in archivos(compartir):
            z.write(origen, en_zip.as_posix())
        if compartir:
            z.writestr("Neutron/proyectos.yaml", PROYECTOS_EJEMPLO)
    return destino


def revisar_compartir(zip_: Path) -> list[str]:
    """Nada personal en el paquete para compartir. Devuelve lo que no debería estar."""
    malos = []
    llaves = [l.split("=", 1)[1].strip() for l in (RAIZ / ".env").read_text(encoding="utf-8").splitlines()
              if "=" in l and not l.startswith("#") and len(l.split("=", 1)[1].strip()) > 8] if (RAIZ / ".env").exists() else []
    with zipfile.ZipFile(zip_) as z:
        for info in z.infolist():
            nombre = info.filename
            if (nombre.endswith("/.env") or "/.git/" in nombre or "mis-plataformas.md" in nombre
                    or "/memorias-claude/" in nombre or "/contexto/" in nombre):
                malos.append(nombre)
                continue
            if info.file_size < 2_000_000:
                texto = z.read(info).decode("utf-8", errors="ignore")
                malos += [f"{nombre}: contiene una llave del .env" for llave in llaves if llave in texto]
    return malos


if __name__ == "__main__":
    personal = armar(compartir=False)
    compartir = armar(compartir=True)
    for z in (personal, compartir):
        with zipfile.ZipFile(z) as f:
            print(f"{z.name}: {len(f.infolist())} archivos, {z.stat().st_size / 1e6:.1f} MB")
    malos = revisar_compartir(compartir)
    if malos:
        compartir.unlink()
        sys.exit("ALTO: el paquete para compartir llevaba cosas personales y se borró:\n  " + "\n  ".join(malos))
    print("Revisado: el paquete para compartir no lleva .env, historia de git, llaves ni mis-plataformas.md.")
