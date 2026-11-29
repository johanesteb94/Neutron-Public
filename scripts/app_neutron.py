"""Entrada de la app de escritorio empaquetada (PyInstaller).

Es la misma que `python -m puente.escritorio`; existe aparte porque PyInstaller necesita
un script de arranque. Sin empaquetar también sirve:

  .venv\\Scripts\\python.exe scripts\\app_neutron.py
"""

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

if getattr(sys, "frozen", False):
    # App sin consola: sys.stdout/stderr son None y uvicorn falla al escribir en ellos.
    # Todo lo que se imprima queda en datos\\app.log de la carpeta de Neutron: la del .exe al
    # repartir, o la de arriba de app\\ en el uso diario (la misma regla que puente/config.raiz).
    exe = Path(sys.executable).resolve().parent
    carpeta = (exe.parent if not (exe / "config").is_dir() and (exe.parent / "config").is_dir() else exe) / "datos"
    carpeta.mkdir(exist_ok=True)
    flujo = open(carpeta / "app.log", "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or flujo
    sys.stderr = sys.stderr or flujo


def avisar(texto: str) -> None:
    """El dueño no ve una consola: si algo falla, se le dice en una ventana."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, texto, "NEUTRON", 0x10)  # 0x10 = icono de error
    else:
        print(texto, file=sys.stderr)


def main() -> None:
    from puente import escritorio
    from puente.config import DATOS

    try:
        escritorio.main()
    except SystemExit:
        raise
    except Exception as e:  # sin consola, un error se perdería
        avisar(f"Neutron no pudo arrancar: {e}\n\nMira {DATOS / 'arranque.log'} y {DATOS / 'app.log'}.")
        raise


if __name__ == "__main__":
    main()
