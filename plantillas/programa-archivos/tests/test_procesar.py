"""Pruebas de procesar.py: conteos, orden, carpeta de salida y error con carpeta vacía."""

from pathlib import Path

import procesar


def _escribir(carpeta: Path, nombre: str, texto: str) -> None:
    (carpeta / nombre).write_text(texto, encoding="utf-8")


def test_procesar_cuenta_lineas_palabras_y_caracteres(tmp_path):
    entrada = tmp_path / "entrada"
    entrada.mkdir()
    _escribir(entrada, "saludo.txt", "hola mundo\nadiós\n")

    resumen = procesar.procesar(entrada, tmp_path / "salida")

    lineas = resumen.read_text(encoding="utf-8").splitlines()
    assert lineas[0] == "archivo,lineas,palabras,caracteres"
    # "hola mundo\nadiós\n": 2 líneas, 3 palabras y 17 caracteres.
    assert lineas[1] == "saludo.txt,2,3,17"


def test_procesar_ordena_por_nombre(tmp_path):
    entrada = tmp_path / "entrada"
    entrada.mkdir()
    _escribir(entrada, "b.txt", "uno\n")
    _escribir(entrada, "a.csv", "dos\n")
    _escribir(entrada, "ignorar.md", "esto no se cuenta\n")

    resumen = procesar.procesar(entrada, tmp_path / "salida")

    nombres = [fila.split(",")[0] for fila in resumen.read_text(encoding="utf-8").splitlines()]
    assert nombres == ["archivo", "a.csv", "b.txt"]


def test_procesar_crea_la_carpeta_de_salida(tmp_path):
    entrada = tmp_path / "entrada"
    entrada.mkdir()
    _escribir(entrada, "x.txt", "hola\n")
    salida = tmp_path / "no" / "existe" / "aun"

    resumen = procesar.procesar(entrada, salida)

    assert resumen == salida / "resumen.csv"
    assert resumen.is_file()


def test_main_carpeta_vacia_devuelve_1(tmp_path):
    vacia = tmp_path / "vacia"
    vacia.mkdir()

    codigo = procesar.main(["--entrada", str(vacia), "--salida", str(tmp_path / "salida")])

    assert codigo == 1


def test_main_carpeta_que_no_existe_devuelve_1(tmp_path):
    codigo = procesar.main(
        ["--entrada", str(tmp_path / "no-existe"), "--salida", str(tmp_path / "salida")]
    )

    assert codigo == 1
