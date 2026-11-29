"""rutas.CONOCIDOS nombra todos los módulos de puente/rutas (el .exe no los ve con pkgutil)."""

from pathlib import Path

from puente import rutas


def test_conocidos_nombra_cada_modulo_de_rutas():
    carpeta = Path(rutas.__file__).parent
    modulos = {m.stem for m in carpeta.glob("*.py") if m.stem != "__init__"}
    assert set(rutas.CONOCIDOS) == modulos
