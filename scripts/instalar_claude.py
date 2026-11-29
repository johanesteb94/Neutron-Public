"""Conecta Neutron con Claude Code y con OpenCode en ESTE equipo (lo hace puente/instalar.py).

  .venv\\Scripts\\python.exe scripts\\instalar_claude.py

setup.ps1 lo corre; Neutron.bat y la app lo hacen solos al arrancar. Sale con 1 si no pudo
conectar con Claude Code. Si el MCP ya apunta a una app instalada (neutron-mcp.exe), Dev no lo cambia:
`--dev` lo registra con el Python de Dev a propósito (y la app instalada lo recupera al arrancar).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from puente import instalar  # noqa: E402

if __name__ == "__main__":
    lineas = instalar.todo(forzar_dev="--dev" in sys.argv[1:])
    for linea in lineas:
        print(" ", linea)
    if any(l.startswith("No se pudo conectar con Claude Code") for l in lineas):
        sys.exit(1)
