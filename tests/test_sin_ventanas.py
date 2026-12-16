"""Ningún subproceso de Neutron abre una ventana de consola.

La app (Neutron.exe) no tiene consola: un `git` o `python` lanzado sin CREATE_NO_WINDOW hace que Windows le
cree una, que aparece un instante y se cierra (el dueño lo reportó el 2026-10-28 y otra vez el 2026-12-15).
Lo correcto es `procesos.correr/lanzar` o pasar `creationflags`; esta prueba encuentra lo que se escape.
"""

import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]

# Los que no necesitan la bandera, con el porqué.
PERMITIDOS = {
    ("puente/rutas/estudio.py", "Popen"),  # abre el Explorador: es un programa con ventana propia, no de consola
    ("puente/paquetes/acestep_runner.py", "run"),  # corre dentro de un proceso que ya se lanzó sin ventana
}


def _llamadas_sin_bandera():
    archivos = list((RAIZ / "puente").rglob("*.py")) + [RAIZ / "servidor_mcp.py"]
    for ruta in archivos:
        arbol = ast.parse(ruta.read_text(encoding="utf-8"))
        for nodo in ast.walk(arbol):
            if not (isinstance(nodo, ast.Call) and isinstance(nodo.func, ast.Attribute)
                    and isinstance(nodo.func.value, ast.Name) and nodo.func.value.id == "subprocess"
                    and nodo.func.attr in ("run", "Popen", "check_output", "call", "check_call")):
                continue
            claves = {k.arg for k in nodo.keywords}
            if "creationflags" in claves or None in claves:  # None: **kw, que decide quien llama
                continue
            relativa = ruta.relative_to(RAIZ).as_posix()
            if (relativa, nodo.func.attr) not in PERMITIDOS:
                yield f"{relativa}:{nodo.lineno}"


def test_ningun_subproceso_abre_ventana_de_consola():
    assert list(_llamadas_sin_bandera()) == [], "usa procesos.correr/lanzar o pasa creationflags=CREATE_NO_WINDOW"
