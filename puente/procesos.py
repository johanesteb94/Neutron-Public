"""Lanzar procesos hijos sin que se abra una ventana de consola.

En modo app (Neutron-app.bat) el proceso de Neutron no tiene consola: cualquier
`git`, `python` o `pytest` que se lance sin `CREATE_NO_WINDOW` hace que Windows le
cree una consola nueva, que aparece un instante y se cierra. El 2026-10-28 el dueño
lo reportó como «abre muchas ventanas de cmd» y no pudo usar la app.

Aquí están los dos envoltorios que usa el resto del código: `correr()` (espera) y
`lanzar()` (no espera). Siempre ponen CREATE_NO_WINDOW en Windows; si quien llama
ya pasó `creationflags`, se respeta el suyo.
"""

import os
import subprocess

SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0


def correr(args, **kw):
    """Igual que subprocess.run, sin ventana de consola."""
    kw.setdefault("creationflags", SIN_VENTANA)
    return subprocess.run(args, **kw)


def lanzar(args, **kw):
    """Igual que subprocess.Popen, sin ventana de consola."""
    kw.setdefault("creationflags", SIN_VENTANA)
    return subprocess.Popen(args, **kw)
