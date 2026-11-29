"""Arma la guía de teléfono de un repositorio."""

import argparse
import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from puente import guia  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo", type=Path, help="Ruta del repositorio")
    parser.add_argument("--sin-modelo", action="store_true", help="Usa solo código y caché")
    args = parser.parse_args()

    def avance(hechos, total, ruta):
        if hechos % 10 == 0 or hechos == total:
            print(f"[{hechos}/{total}] {ruta}")

    resultado = guia.armar(args.repo.resolve(), escribir=not args.sin_modelo, al_avanzar=avance)
    print(resultado)


if __name__ == "__main__":
    main()
