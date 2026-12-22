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


def _regla(n: ast.Call) -> tuple[str, str, str, str] | None:
    """(tipo, severidad, por qué, arreglo)"""
    f = _nombre(n.func)
    ultimo = n.func.attr if isinstance(n.func, ast.Attribute) else f
    kw = {k.arg: k.value for k in n.keywords if k.arg}
    es = lambda k, v: isinstance(kw.get(k), ast.Constant) and kw[k].value is v  # noqa: E731
    primero = n.args[0] if n.args else None
    if ultimo in ("execute", "executemany", "executescript", "read_sql", "read_sql_query") and primero is not None \
            and _armado(primero):
        return ("sql", "alta", "La consulta SQL se arma pegando texto: un dato con comillas puede cambiarla.",
                "Pasar los datos como parámetros (?, %s o :nombre), no dentro del texto.")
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
        lineas = texto.splitlines()
        for n in ast.walk(arbol):
            r = _regla(n) if isinstance(n, ast.Call) else None
            if r:
                salida.append({"tipo": r[0], "severidad": r[1], "estado": "abierta",
                               "titulo": f"Patrón peligroso en el código ({r[0]})",
                               "donde": f"{rel.as_posix()}:{n.lineno}", "prueba": lineas[n.lineno - 1].strip()[:160],
                               "por_que": r[2], "arreglo": r[3], "repetir": ""})
    return salida
