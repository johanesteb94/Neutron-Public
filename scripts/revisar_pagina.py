r"""Revisa una página HTML con el Edge del equipo, sin red: errores, captura y, con --temas, en día y en noche.

  .venv\Scripts\python.exe scripts\revisar_pagina.py <pagina.html> [--temas] [--describir "qué debía hacer"]

Las capturas quedan en datos\revisiones\<nombre>\. Sirve para revisar un diseño antes de integrarlo.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from puente import revisor_web  # noqa: E402


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("pagina")
    a.add_argument("--temas", action="store_true", help="capturar en día y en noche")
    a.add_argument("--movil", action="store_true", help="revisar con una ventana de celular")
    a.add_argument("--describir", default="", help="pedir a bonsai que describa la captura según este pedido")
    args = a.parse_args()
    html = Path(args.pagina).resolve()
    resultados = revisor_web.revisar_archivo(html, temas=args.temas, movil=args.movil, describir=args.describir)
    for nombre, r in resultados.items():
        print(f"== {nombre}: {'bien' if r['ok'] else 'revisar' if r['ok'] is False else 'sin revisar'}")
        print(json.dumps({k: v for k, v in r.items() if v not in ("", [], 0)}, ensure_ascii=False, indent=2))
    return 0 if all(r["ok"] for r in resultados.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
