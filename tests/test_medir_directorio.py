"""La medición de modelos para el directorio de código: lo que no depende de Ollama."""

import importlib.util
from pathlib import Path

RUTA = Path(__file__).resolve().parent.parent / "scripts" / "medir_directorio.py"
spec = importlib.util.spec_from_file_location("medir_directorio", RUTA)
medir_directorio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(medir_directorio)


def test_saca_los_nombres_de_python_y_de_powershell():
    assert medir_directorio.nombres_reales(Path("a.py"), "def uno(): pass\nclass Dos: pass\n") == ["uno", "Dos"]
    assert medir_directorio.nombres_reales(Path("a.ps1"), "function Hacer-Algo {\n}\n") == ["Hacer-Algo"]


def test_las_trampas_incluyen_el_ultimo_nombre_y_ningun_falso_existe():
    texto = "def uno(): pass\ndef dos(): pass\ndef exportar_pdf(): pass\n"
    verdaderos, falsos = medir_directorio.trampas(["uno", "dos", "exportar_pdf"], texto)
    assert verdaderos[-1] == "exportar_pdf"
    assert "exportar_pdf" not in falsos and all(f not in texto for f in falsos)


def test_un_archivo_sin_funciones_no_rompe_la_medicion():
    verdaderos, falsos = medir_directorio.trampas([], "Write-Host hola")
    assert verdaderos == [] and "sincronizar_todo" in falsos


def test_como_json_tolera_texto_alrededor_y_respuestas_vacias():
    assert medir_directorio.como_json('claro: {"a": 1} listo') == {"a": 1}
    assert medir_directorio.como_json("") is None
