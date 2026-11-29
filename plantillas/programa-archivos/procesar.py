"""Programa que procesa archivos: cuenta líneas, palabras y caracteres.

Es la plantilla «programa que procesa archivos» de Neutron v2. Hace algo pequeño
pero que ya funciona: lee los archivos .txt y .csv de una carpeta y escribe un
resumen en CSV con una fila por archivo. Sobre este esqueleto se piden cambios.

Para probarlo:
    python procesar.py --entrada ejemplo/entrada --salida salida
"""

import argparse
import csv
import sys
from pathlib import Path

# Extensiones que se procesan. Para contar otros tipos de archivo, añade aquí la
# extensión (con el punto, por ejemplo ".json").
EXTENSIONES = (".txt", ".csv")

# Columnas del resumen. Si quieres contar algo más (párrafos, vocales...), añade
# la columna aquí y devuelve su valor en _contar().
COLUMNAS = ["archivo", "lineas", "palabras", "caracteres"]


def _contar(texto: str) -> dict[str, int]:
    """Cuenta líneas, palabras y caracteres de un texto.

    AQUÍ SE CAMBIA QUÉ SE CUENTA: para contar otra cosa (vocales, párrafos,
    signos de puntuación...), cambia lo que devuelve este diccionario y añade la
    columna correspondiente en COLUMNAS.
    """
    lineas = len(texto.splitlines())
    palabras = len(texto.split())
    caracteres = len(texto)
    return {"lineas": lineas, "palabras": palabras, "caracteres": caracteres}


def _archivos(entrada: Path) -> list[Path]:
    """Devuelve los archivos a procesar (según EXTENSIONES), ordenados por nombre."""
    return sorted(
        (p for p in entrada.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONES),
        key=lambda p: p.name,
    )


def procesar(entrada: Path, salida: Path) -> Path:
    """Procesa la carpeta `entrada` y escribe el resumen en `salida`/resumen.csv.

    Es una función pura: no imprime nada ni lee la línea de comandos; recibe las
    rutas, escribe el archivo de salida y devuelve su ruta. Crea la carpeta de
    salida si no existe.
    """
    salida.mkdir(parents=True, exist_ok=True)
    resumen = salida / "resumen.csv"

    filas = [COLUMNAS]
    for archivo in _archivos(entrada):
        texto = archivo.read_text(encoding="utf-8")
        cuenta = _contar(texto)
        filas.append([archivo.name, cuenta["lineas"], cuenta["palabras"], cuenta["caracteres"]])

    with resumen.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(filas)

    return resumen


def main(argv: list[str] | None = None) -> int:
    """Punto de entrada de la línea de comandos. Devuelve el código de salida."""
    parser = argparse.ArgumentParser(
        description="Cuenta líneas, palabras y caracteres de los archivos .txt y .csv de una carpeta."
    )
    parser.add_argument("--entrada", default="ejemplo/entrada",
                        help="Carpeta con los archivos a procesar (por defecto: ejemplo/entrada).")
    parser.add_argument("--salida", default="salida",
                        help="Carpeta donde se escribe el resumen (por defecto: salida; se crea si falta).")
    args = parser.parse_args(argv)

    entrada = Path(args.entrada)

    if not entrada.is_dir():
        print(f"No existe la carpeta de entrada: {entrada}", file=sys.stderr)
        return 1
    if not _archivos(entrada):
        print(f"No hay archivos .txt ni .csv en: {entrada}", file=sys.stderr)
        return 1

    resumen = procesar(entrada, Path(args.salida))
    print(f"Resumen escrito en: {resumen}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
