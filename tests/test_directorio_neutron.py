"""Obra «directorio de Neutron» (obras/directorio-neutron/CONTRATO.md): cada archivo del proyecto aparece en el
documento de su área. La lista es la de directorio/archivos.txt (los archivos del 2026-11-04): un archivo nuevo
no rompe esta prueba; para ponerlo al día se regenera esa lista y se completa el documento."""

from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
CARPETA = RAIZ / "directorio"

AREAS = {
    "puente": ("puente.md", lambda r: r.startswith("puente/")),
    "scripts": ("scripts-y-pruebas.md", lambda r: r.startswith(("scripts/", "tests/"))),
    "resto": ("documentos-y-configuracion.md",
              lambda r: not r.startswith(("puente/", "scripts/", "tests/", "directorio/"))),
}


def _esperados(area):
    lista = [r for r in (CARPETA / "archivos.txt").read_text(encoding="utf-8").splitlines() if r.strip()]
    return [r for r in lista if AREAS[area][1](r)]


@pytest.mark.parametrize("area", list(AREAS))
def test_cada_archivo_esta_en_su_documento(area):
    documento = CARPETA / AREAS[area][0]
    assert documento.is_file(), f"falta {documento.name}"
    texto = documento.read_text(encoding="utf-8")
    # Un archivo de datos queda cubierto por la línea de su carpeta (`carpeta/`): directorio_doc los agrupa así
    # (2026-11-23: los CSV de ui-ux-pro-max y las fuentes de diseño no piden una línea cada uno).
    def cubierto(r):
        partes = r.split("/")
        return f"`{r}`" in texto or any(f"`{'/'.join(partes[:i])}/`" in texto for i in range(1, len(partes)))
    faltan = [r for r in _esperados(area) if not cubierto(r)]
    assert not faltan, f"{len(faltan)} archivo(s) sin línea en {documento.name}, p. ej.: {faltan[:8]}"


@pytest.mark.parametrize("area", list(AREAS))
def test_cada_linea_dice_que_hace(area):
    texto = (CARPETA / AREAS[area][0]).read_text(encoding="utf-8")
    vacias = [linea for linea in texto.splitlines()
              if linea.startswith("- `") and len(linea.split("` — ", 1)[-1].strip()) < 12]
    assert not vacias, f"líneas sin explicación: {vacias[:5]}"


def test_el_indice_enlaza_las_tres_areas():
    indice = (CARPETA / "README.md").read_text(encoding="utf-8")
    for nombre, _ in AREAS.values():
        assert nombre in indice
