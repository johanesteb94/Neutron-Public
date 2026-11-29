r"""El lanzador no abre un .exe viejo: Neutron-app.bat decide entre el código y el .exe.

`Neutron-app.bat` abría `app\Neutron.exe` en cuanto existía, y ese .exe es una foto del código: los
arreglos posteriores no llegaban a la app (paso el 2026-10-28). Ahora, con .venv, el .exe solo se
abre si `app\version.txt` coincide con el commit corto actual; `construir_app.ps1` escribe ese
archivo al empaquetar. Estas pruebas no ejecutan el .bat: solo miran su contenido y el del paquete.
"""

from pathlib import Path

import puente

RAIZ = Path(__file__).resolve().parent.parent
LANZADOR = RAIZ / "Neutron-app.bat"


def _bytes() -> bytes:
    return LANZADOR.read_bytes()


def _texto() -> str:
    return LANZADOR.read_text(encoding="utf-8", errors="replace")


def test_lanzador_solo_crlf():
    """Neutron-app.bat va con finales de línea CRLF (regla del proyecto)."""
    contenido = _bytes()
    assert contenido, "Neutron-app.bat está vacío"
    assert contenido.count(b"\n") == contenido.count(b"\r\n"), "hay un salto de línea sin CR"
    assert contenido.count(b"\r") == contenido.count(b"\r\n"), "hay un CR suelto (sin LF)"


def test_lanzador_menciona_version_txt():
    """El lanzador decide con app\\version.txt (el commit con el que se empaquetó)."""
    assert "app\\version.txt" in _texto()


def test_version_del_paquete():
    assert puente.__version__ == "2.0.0"


def test_corre_la_app_de_escritorio_del_codigo():
    assert "-m puente.escritorio" in _texto()


def test_con_venv_compara_el_commit_antes_de_abrir_el_exe():
    """Con .venv, el .exe solo se abre después de comparar version.txt con el commit."""
    t = _texto()
    venv = t.index(chr(10) + ":con_venv")  # la etiqueta, no el «goto» de arriba
    assert t.index('if not "%commit%"=="%guardado%" goto :codigo', venv) < t.index(r'start "" "app\Neutron.exe"', venv)
