"""La CLI de Neutron (2026-12-03): las mismas herramientas del MCP, desde una terminal.

Es una fachada: no hay lógica propia. Cada comando llama a la MISMA función que llama un cliente MCP, con su
privacidad, sus rechazos y su anotación en usos_mcp. Sirve para:
- las IAs que corren comandos pero no tienen el MCP conectado (Codex CLI, Gemini CLI, un harness de DeepSeek):
  `neutron-mcp.exe encolar_tarea ...` en vez de configurar nada;
- probar o automatizar sin abrir Claude Code (un .bat, una tarea programada);
- la persona técnica que prefiere la terminal.

  neutron-mcp.exe herramientas [--todas]        el perfil corto (el circuito); --todas: las ~100
  neutron-mcp.exe ayuda <herramienta>           qué hace y qué parámetros lleva
  neutron-mcp.exe <herramienta> [clave=valor ...] [--como codex]

Valores: `clave=@archivo.md` lee el valor de un archivo (encargos largos, rutas con barras); los números y sí/no se
convierten según la firma. `--como <ia>` dice quién llama (queda en el panel como «pidió …»); sin él, NEUTRON_CLIENTE
o «terminal». Sin empaquetar: `.venv\\Scripts\\python.exe scripts\\mcp_neutron.py <comando>`.
"""

import inspect
import os
import sys
import typing
from pathlib import Path

USO = __doc__.split("\n\n", 2)[2].split("Valores:")[0].strip()

_SI = {"1", "true", "si", "sí", "yes", "s", "y", "verdadero"}
_NO = {"0", "false", "no", "n", "falso", ""}


class ErrorCli(ValueError):
    """Un comando mal escrito: se explica y sale con código 2."""


def _servidor():
    import servidor_mcp
    return servidor_mcp


def _herramientas(todas: bool) -> dict:
    """{nombre: función} de las herramientas del MCP (las del perfil corto, salvo --todas)."""
    from . import perfil
    s = _servidor()
    return {n: f for n, f in sorted(vars(s).items())
            if getattr(f, "es_herramienta", False) and (todas or perfil.incluye(n, "corto"))}


def _parametros(func) -> dict:
    firma = inspect.signature(func)
    return {n: p for n, p in firma.parameters.items() if n != "ctx_neutron"}


def _tipo(anotacion):
    if isinstance(anotacion, str):
        return {"int": int, "float": float, "bool": bool}.get(anotacion, str)
    origen = typing.get_origin(anotacion)
    if origen is typing.Union or str(origen) == "types.UnionType":
        resto = [a for a in typing.get_args(anotacion) if a is not type(None)]
        return _tipo(resto[0]) if resto else str
    return anotacion if anotacion in (int, float, bool) else str


def convertir(valor: str, anotacion):
    """El texto de la terminal al tipo que pide la firma; `@archivo` lee el archivo."""
    if valor.startswith("@") and len(valor) > 1:
        ruta = Path(valor[1:])
        if not ruta.is_file():
            raise ErrorCli(f"No encuentro el archivo {ruta}.")
        valor = ruta.read_text(encoding="utf-8", errors="replace")
    tipo = _tipo(anotacion)
    if tipo is bool:
        bajo = valor.strip().lower()
        if bajo in _SI:
            return True
        if bajo in _NO:
            return False
        raise ErrorCli(f"«{valor}» no es sí ni no.")
    if tipo in (int, float):
        try:
            return tipo(valor.strip())
        except ValueError:
            raise ErrorCli(f"«{valor}» no es un número.") from None
    return valor


def argumentos(func, pares: list[str]) -> dict:
    """clave=valor (o valores sueltos, en el orden de la firma) → kwargs de la herramienta."""
    params = _parametros(func)
    kwargs, posicion = {}, 0
    orden = list(params)
    for par in pares:
        clave, igual, valor = par.partition("=")
        if igual and clave in params:
            kwargs[clave] = convertir(valor, params[clave].annotation)
            continue
        while posicion < len(orden) and orden[posicion] in kwargs:
            posicion += 1
        if posicion >= len(orden):
            raise ErrorCli(f"Sobra «{par}». Parámetros: {', '.join(orden) or 'ninguno'}.")
        kwargs[orden[posicion]] = convertir(par, params[orden[posicion]].annotation)
        posicion += 1
    faltan = [n for n, p in params.items() if p.default is inspect.Parameter.empty and n not in kwargs]
    if faltan:
        raise ErrorCli(f"Falta {', '.join(faltan)}. Mira: ayuda {func.__name__}")
    return kwargs


def ayuda(func) -> str:
    lineas = [func.__name__, ""]
    for n, p in _parametros(func).items():
        tipo = _tipo(p.annotation).__name__
        defecto = "obligatorio" if p.default is inspect.Parameter.empty else f"por omisión {p.default!r}"
        lineas.append(f"  {n} ({tipo}, {defecto})")
    doc = inspect.getdoc(func) or ""
    return "\n".join(lineas + (["", doc] if doc else []))


def listado(todas: bool = False) -> str:
    hs = _herramientas(todas)
    titulo = "Todas las herramientas" if todas else "El circuito (perfil corto; --todas para ver las demás)"
    filas = [f"  {n:<22} {((inspect.getdoc(f) or '').splitlines() or [''])[0][:90]}" for n, f in hs.items()]
    return "\n".join([f"{titulo}: {len(hs)}", *filas, "", "Ayuda de una: ayuda <herramienta>"])


def _quitar_como(argv: list[str]) -> tuple[list[str], str]:
    resto, como = [], ""
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--como" and i + 1 < len(argv):
            como, i = argv[i + 1], i + 2
            continue
        if a.startswith("--como="):
            como = a.split("=", 1)[1]
        else:
            resto.append(a)
        i += 1
    return resto, como


def correr(argv: list[str]) -> int:
    """Corre un comando; devuelve el código de salida (0 bien, 1 rechazado, 2 mal escrito)."""
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    argv, como = _quitar_como(argv)
    # Quién llama: se fija ANTES de cargar el servidor (llamados.fijar_origen corre al importarlo).
    os.environ["NEUTRON_CLIENTE"] = como or os.environ.get("NEUTRON_CLIENTE") or "terminal"
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(USO)
        return 0
    comando, resto = argv[0], argv[1:]
    if comando == "analitica" and (not resto or "=" not in resto[0]):
        # `analitica cargar archivo.csv ...`: la CLI para analistas (sin cargar el servidor MCP). La forma de
        # siempre, `analitica accion=cargar ...`, sigue yendo por la herramienta MCP.
        from . import cli_analitica
        return cli_analitica.correr(resto)
    try:
        if comando == "herramientas":
            print(listado(todas="--todas" in resto))
            return 0
        todas = _herramientas(True)
        if comando == "ayuda":
            if not resto or resto[0] not in todas:
                raise ErrorCli("Di cuál: ayuda <herramienta> (la lista: herramientas --todas).")
            print(ayuda(todas[resto[0]]))
            return 0
        if comando not in todas:
            raise ErrorCli(f"No hay una herramienta «{comando}». La lista: herramientas --todas.")
        func = todas[comando]
        kwargs = argumentos(func, resto)
    except ErrorCli as e:
        print(f"neutron: {e}", file=sys.stderr)
        return 2
    import anyio
    salida = anyio.run(lambda: func(**kwargs))
    texto = salida if isinstance(salida, str) else str(salida)
    print(texto)
    return 1 if texto.startswith("RECHAZADO") else 0
