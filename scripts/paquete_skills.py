"""Poner el paquete de skills de un encargo en una copia de trabajo, para cualquier ejecutor (Codex, otra IA).

OpenCode lo recibe solo (laboratorio._skills_de_tarea). Para Codex u otra IA:
    python scripts/paquete_skills.py <carpeta de trabajo> <encargo.md> [paquete]
Copia las skills a <carpeta>/.neutron/skills/ e imprime el índice para pegar al final del encargo.
paquete: video, interfaz, documentos, codigo o ninguno (vacío: se reconoce por las palabras del encargo).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from puente import skills_tarea  # noqa: E402


def main(argv: list[str]) -> int:
    for flujo in (sys.stdout, sys.stderr):  # la consola de Windows no es UTF-8 y el índice lleva «→»
        flujo.reconfigure(encoding="utf-8", errors="replace")
    if len(argv) not in (2, 3):
        print(__doc__)
        return 2
    carpeta, encargo = Path(argv[0]), Path(argv[1])
    if not carpeta.is_dir() or not encargo.is_file():
        print("La carpeta de trabajo y el archivo del encargo deben existir.", file=sys.stderr)
        return 2
    texto = skills_tarea.con_paquete(encargo.read_text(encoding="utf-8"), argv[2] if len(argv) == 3 else "")
    indice, elegidas = skills_tarea.preparar(carpeta, texto)
    for e in elegidas:
        print(f"# {e['nombre']}: {e['motivo']}", file=sys.stderr)
    print(indice.strip() or "(ninguna skill para este encargo)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
