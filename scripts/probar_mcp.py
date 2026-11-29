"""Arranca orq-puente por stdio, como lo hace Claude Code, y llama herramientas.

  .venv\\Scripts\\python.exe scripts\\probar_mcp.py                  # lista herramientas
  .venv\\Scripts\\python.exe scripts\\probar_mcp.py memoria_listar   # llama una (argumentos JSON opcionales)
  .venv\\Scripts\\python.exe scripts\\probar_mcp.py ollama_resumir @args.json   (JSON en archivo: las rutas con barras sobreviven)
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

RAIZ = Path(__file__).resolve().parent.parent


async def main() -> None:
    # El cliente MCP solo pasa unas pocas variables: las de Neutron (NEUTRON_CLIENTE, NEUTRON_EJECUTOR)
    # se pasan a propósito para poder probar cómo responde a OpenCode o dentro de una tarea.
    from mcp.client.stdio import get_default_environment
    env = get_default_environment() | {k: v for k, v in os.environ.items() if k.startswith("NEUTRON_")}
    params = StdioServerParameters(command=sys.executable, args=[str(RAIZ / "servidor_mcp.py")], env=env)
    async with stdio_client(params) as (leer, escribir), ClientSession(leer, escribir) as sesion:
        await sesion.initialize()
        if len(sys.argv) < 2:
            for h in (await sesion.list_tools()).tools:
                print(f"- {h.name}: {(h.description or '').splitlines()[0][:90]}")
            return
        crudo = sys.argv[2] if len(sys.argv) > 2 else "{}"
        if crudo.startswith("@"):  # @archivo.json: evita que la consola se coma las barras de las rutas
            crudo = Path(crudo[1:]).read_text(encoding="utf-8")
        args = json.loads(crudo)
        r = await sesion.call_tool(sys.argv[1], args)
        for c in r.content:
            print(getattr(c, "text", c))
        return r.is_error


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(main()) else 0)
