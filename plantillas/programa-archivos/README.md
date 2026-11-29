# Programa que procesa archivos

Este programa lee los archivos `.txt` y `.csv` de una carpeta y escribe un
resumen con cuántas líneas, palabras y caracteres tiene cada uno.

## Cómo usarlo

Con la carpeta de ejemplo que ya trae:

```
python procesar.py --entrada ejemplo/entrada --salida salida
```

El resultado queda en `salida/resumen.csv`, con una fila por archivo, ordenados
por nombre.

- `--entrada`: carpeta con los archivos a procesar (por defecto `ejemplo/entrada`).
- `--salida`: carpeta donde se escribe el resumen (por defecto `salida`).

## Cómo probarlo

```
python -m pytest -q
```
