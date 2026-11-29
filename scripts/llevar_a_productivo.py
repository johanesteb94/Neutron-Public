"""Llevar a productivo una app que corre desde una carpeta (línea de comandos).

Uso:
  python scripts\\llevar_a_productivo.py <proyecto> [--aplicar] [--borrar] [--pisar] [--deshacer]

Sin --aplicar solo muestra la vista previa (no copia nada). Con --aplicar publica de
verdad; --borrar permite eliminar archivos que la versión anterior publicó y ya no
están en el commit; --pisar permite sobrescribir conflictos (cambiados a mano en
producción). --deshacer vuelve atrás la versión actual.

Código de salida 1 si falla.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from puente import config, publicar_carpeta


def _linea(titulo: str, valor) -> None:
    print(f"{titulo}: {valor}")


def _respaldo(proyecto: str, version: str) -> Path:
    return config.RELEASES / proyecto / version / "respaldo"


def _imprimir_vista_previa(v: dict) -> None:
    print("=" * 64)
    print("VISTA PREVIA: no se copió nada. Para publicar: --aplicar")
    print("=" * 64)
    _linea("Proyecto", v["proyecto"])
    _linea("Commit", v["commit"])
    _linea("Destino", v["destino"])
    _linea("Agregados", len(v["agregados"]))
    for r in v["agregados"]:
        print("   + " + r)
    _linea("Modificados", len(v["modificados"]))
    for r in v["modificados"]:
        print("   ~ " + r)
    _linea("Eliminados", len(v["eliminados"]))
    for r in v["eliminados"]:
        print("   - " + r)
    _linea("Conflictos", len(v["conflictos"]))
    for r in v["conflictos"]:
        print("   ! " + r)
    _linea("Iguales", v["iguales"])
    _linea("Dependencias nuevas", ", ".join(v["dependencias_nuevas"]) or "(ninguna)")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="llevar_a_productivo",
                                     description="Publica una app de carpeta desde el último commit.")
    parser.add_argument("proyecto", help="nombre del proyecto (proyectos.yaml)")
    parser.add_argument("--aplicar", action="store_true", help="publicar de verdad")
    parser.add_argument("--borrar", action="store_true", help="permitir borrar archivos eliminados")
    parser.add_argument("--pisar", action="store_true", help="permitir sobrescribir conflictos")
    parser.add_argument("--deshacer", action="store_true", help="deshacer la última publicación")
    args = parser.parse_args(argv)

    try:
        if args.deshacer:
            r = publicar_carpeta.deshacer_ultima(args.proyecto)
            print(f"Deshecha la versión {r['version']} de «{args.proyecto}». "
                  "Producción quedó como estaba.")
            return 0
        if args.aplicar:
            r = publicar_carpeta.publicar(args.proyecto, permitir_borrar=args.borrar,
                                          permitir_pisar=args.pisar)
            _linea("Publicada", r["version"])
            _linea("Salud", r["salud"])
            _linea("Respaldo", _respaldo(args.proyecto, r["version"]))
            return 0
        _imprimir_vista_previa(publicar_carpeta.vista_previa(args.proyecto))
        return 0
    except (ValueError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
