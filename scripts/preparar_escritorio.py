"""Prepara el nivel 2 de las pruebas de flujo: una distro WSL propia con pantalla virtual (puente/flujo/escritorio.py).

Lo corre una PERSONA, a la vista: descarga e instala un sistema (~500 MB en <unidad>:\\Neutron-paquetes\\wsl).

  .venv\\Scripts\\python.exe scripts\\preparar_escritorio.py          explica qué hará y cómo está
  .venv\\Scripts\\python.exe scripts\\preparar_escritorio.py --si     lo hace
  wsl --unregister neutron-pruebas                                    lo borra entero
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from puente.flujo import escritorio  # noqa: E402


def main() -> int:
    e = escritorio.estado()
    print(escritorio.PLAN, "\n")
    print(f"Ahora: WSL {'sí' if e['wsl'] else 'NO'} · distro {'instalada' if e['distro'] else 'sin instalar'} · "
          f"{'lista' if e['lista'] and e['credenciales'] else 'sin preparar'} · carpeta {e['carpeta'] or '—'}\n")
    if "--si" not in sys.argv:
        print("Para hacerlo: agrega --si")
        return 0
    try:
        escritorio.preparar(avisar=lambda t: print(t, flush=True))
    except Exception as error:  # noqa: BLE001 — a la persona, en palabras
        print(f"\nNo se pudo: {error}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
