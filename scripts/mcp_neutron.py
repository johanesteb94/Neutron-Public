"""Entrada de neutron-mcp.exe (de consola, junto a Neutron.exe): el servidor MCP para Claude Code y
OpenCode, y las piezas que Neutron lanza como proceso aparte cuando corre empaquetado (el .exe no es
intérprete, así que no hay «python -m puente.broker»).

  neutron-mcp.exe              el servidor MCP orq-puente, por stdio (lo arranca Claude Code u OpenCode)
  neutron-mcp.exe --broker     el broker de llaves (lo lanza Neutron solo: config.comando_neutron)
  neutron-mcp.exe --instalar   conectar con Claude Code y OpenCode
  neutron-mcp.exe --doctor     el diagnóstico (--llaves para probarlas)
  neutron-mcp.exe herramientas la CLI: las mismas herramientas del MCP desde la terminal (puente/cli.py)
  neutron-mcp.exe <herramienta> clave=valor ... [--como codex]
  neutron-mcp.exe analitica cargar encuesta.csv ...   la CLI para analistas (puente/cli_analitica.py)

Sin empaquetar también sirve: .venv\\Scripts\\python.exe scripts\\mcp_neutron.py --doctor
"""

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if argv and not argv[0].startswith("--") or argv[:1] in (["-h"], ["--help"]):
        from puente import cli
        raise SystemExit(cli.correr(argv))
    if "--broker" in argv:
        import uvicorn

        from puente import broker
        uvicorn.run(broker.app, host="127.0.0.1", port=broker.puerto(), log_level="warning")
    elif "--instalar" in argv:
        from puente import instalar
        for linea in instalar.todo():
            print(" ", linea)
    elif "--doctor" in argv:
        from puente import doctor
        print(doctor.informe(doctor.revisar(probar_llaves="--llaves" in argv)))
    else:
        import servidor_mcp
        servidor_mcp.main()


if __name__ == "__main__":
    main()
