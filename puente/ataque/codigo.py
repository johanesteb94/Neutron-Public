"""Lo que se ve sin correr la app: patrones peligrosos en Python (con `ast`) y secretos escritos.

Un patrón NO es una falla demostrada: queda «por revisar» con su archivo y su línea. Sirve sobre todo para los
proyectos que no son una web (un script, un programa de escritorio), donde no hay a quién mandarle peticiones.
"""

from __future__ import annotations

import ast
from pathlib import Path

from .. import auditoria

_EJEMPLOS = {"tests", "test", "docs", "examples", "ejemplos"}


def _nombre(n: ast.AST) -> str:
    partes = []
    while isinstance(n, ast.Attribute):
        partes.append(n.attr)
        n = n.value
    if isinstance(n, ast.Name):
        partes.append(n.id)
    return ".".join(reversed(partes))


def _armado(n: ast.AST) -> bool:
    """¿Es un texto armado con datos? (f-string con huecos, suma, % o .format)"""
    if isinstance(n, ast.JoinedStr):
        return any(isinstance(v, ast.FormattedValue) for v in n.values)
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Mod)):
        return not (isinstance(n.left, ast.Constant) and isinstance(n.right, ast.Constant))
    return isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "format"


def _seguros_sql(arbol: ast.AST) -> set[str]:
    """Nombres que guardan marcadores armados con join («?,?,?» para un IN): interpolarlos es el patrón CORRECTO."""
    seguros = set()
    for n in ast.walk(arbol):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute) \
                and n.value.func.attr == "join" and any(isinstance(c, ast.Constant) and c.value in ("?", "%s")
                                                         for c in ast.walk(n.value)):
            seguros |= {o.id for o in n.targets if isinstance(o, ast.Name)}
    return seguros


def _sql_armado(n: ast.AST, seguros: set[str]) -> str:
    """'' si no hay riesgo; «alta» si se pega un dato; «baja» si solo se pegan nombres de tabla o columna.
    Medido con un proyecto real el 2026-12-23: 6 de 6 avisos eran falsas alarmas (constantes, marcadores «?» de un
    IN y nombres de tabla leídos de la propia base). Ruido así enseña a ignorar el informe."""
    if not isinstance(n, ast.JoinedStr):
        return "alta" if _armado(n) else ""
    partes = n.values
    peor = ""
    for i, v in enumerate(partes):
        if not isinstance(v, ast.FormattedValue):
            continue
        x = v.value
        if isinstance(x, ast.Name) and (x.id.isupper() or x.id in seguros):
            continue   # una CONSTANTE o los marcadores «?»: no entra nada del usuario
        antes = partes[i - 1].value if i and isinstance(partes[i - 1], ast.Constant) else ""
        despues = partes[i + 1].value if i + 1 < len(partes) and isinstance(partes[i + 1], ast.Constant) else ""
        if str(antes).endswith(('"', "`", "[")) and str(despues).startswith(('"', "`", "]")):
            peor = peor or "baja"   # un nombre de tabla o columna: no se puede pasar como parámetro
            continue
        return "alta"
    return peor


def _regla(n: ast.Call, seguros: set[str] | None = None) -> tuple[str, str, str, str] | None:
    """(tipo, severidad, por qué, arreglo)"""
    f = _nombre(n.func)
    ultimo = n.func.attr if isinstance(n.func, ast.Attribute) else f
    kw = {k.arg: k.value for k in n.keywords if k.arg}
    es = lambda k, v: isinstance(kw.get(k), ast.Constant) and kw[k].value is v  # noqa: E731
    primero = n.args[0] if n.args else None
    if ultimo in ("execute", "executemany", "executescript", "read_sql", "read_sql_query") and primero is not None:
        nivel = _sql_armado(primero, seguros or set())
        if nivel == "alta":
            return ("sql", "alta", "La consulta SQL se arma pegando texto: un dato con comillas puede cambiarla.",
                    "Pasar los datos como parámetros (?, %s o :nombre), no dentro del texto.")
        if nivel == "baja":
            return ("sql", "baja", "La consulta pega un nombre de tabla o de columna (eso no se puede pasar como "
                    "parámetro). Es seguro si el nombre sale del propio programa, no de lo que escribe el usuario.",
                    "Comprobar que el nombre venga de una lista fija o de la propia base, nunca del usuario.")
    if (es("shell", True) or f in ("os.system", "os.popen")) and primero is not None and _armado(primero):
        return ("comando", "alta", "El comando se arma pegando texto: un dato con & o | puede ejecutar otra cosa.",
                "Usar una lista de argumentos y shell=False.")
    if f in ("eval", "exec") and primero is not None and not isinstance(primero, ast.Constant):
        return ("codigo", "alta", f"{f}() ejecuta como código lo que reciba.",
                "Leer el dato con json.loads o ast.literal_eval, o elegir entre opciones fijas.")
    if f in ("pickle.load", "pickle.loads", "joblib.load", "dill.load", "dill.loads"):
        return ("pickle", "media", "Abrir un pickle ejecuta el código que traiga dentro.",
                "Usar JSON, CSV o Parquet para archivos que vengan de otra persona.")
    if f == "yaml.load" and "SafeLoader" not in ast.dump(n):
        return ("yaml", "media", "yaml.load puede crear objetos de Python desde el archivo.", "Usar yaml.safe_load.")
    if es("verify", False):
        return ("tls", "media", "Con verify=False cualquiera en la red puede hacerse pasar por el otro servidor.",
                "Quitar verify=False y, si hace falta, dar el certificado correcto.")
    if ultimo == "run" and es("debug", True):
        return ("depuracion", "media", "La app arranca en modo depuración: un error muestra el código por dentro.",
                "Leer debug de una variable de entorno, apagada por omisión.")
    return None


def revisar(carpeta: Path, archivos: list[Path]) -> list[dict]:
    salida = []
    for f in archivos:
        rel = f.relative_to(carpeta)
        if set(rel.parts[:-1]) & _EJEMPLOS or rel.name.startswith("test_"):
            continue
        texto = f.read_text(encoding="utf-8", errors="replace")
        for s in auditoria.buscar_secretos(texto, rel.as_posix()):
            salida.append({"tipo": "secreto", "severidad": "alta", "estado": "abierta", "titulo": s["tipo"],
                           "donde": f"{s['archivo']}:{s['linea']}", "prueba": s["evidencia"],
                           "por_que": s["explicacion"], "arreglo": s["arreglo"], "repetir": ""})
        if f.suffix.lower() != ".py":
            continue
        try:
            arbol = ast.parse(texto)
        except (SyntaxError, ValueError):
            continue
        lineas, seguros = texto.splitlines(), _seguros_sql(arbol)
        for n in ast.walk(arbol):
            r = _regla(n, seguros) if isinstance(n, ast.Call) else None
            if r:
                salida.append({"tipo": r[0], "severidad": r[1], "estado": "abierta",
                               "titulo": f"Patrón peligroso en el código ({r[0]})",
                               "donde": f"{rel.as_posix()}:{n.lineno}", "prueba": lineas[n.lineno - 1].strip()[:160],
                               "por_que": r[2], "arreglo": r[3], "repetir": ""})
    return salida
