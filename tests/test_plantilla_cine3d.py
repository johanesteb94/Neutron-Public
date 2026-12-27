"""El kit de cine 3D (plantillas/cine3d): lo que se puede comprobar sin tarjeta de video ni descargas."""
import copy
import importlib.util
import json
import re
from pathlib import Path

import pytest

KIT = Path(__file__).resolve().parent.parent / "plantillas" / "cine3d"


def _modulo(nombre):
    spec = importlib.util.spec_from_file_location("cine3d_" + nombre, KIT / f"{nombre}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


cine, motor = _modulo("cine"), _modulo("motor")
EJEMPLO = json.loads((KIT / "ejemplo" / "pelicula.json").read_text(encoding="utf-8"))


def test_el_ejemplo_es_valido_y_sus_planos_existen():
    assert cine.validar(EJEMPLO) == []
    escenas = (KIT / "ejemplo" / "escenas.mjs").read_text(encoding="utf-8")
    exportadas = re.search(r"export const ESCENAS = \{([^}]*)\}", escenas).group(1)
    assert set(EJEMPLO["planos"]) == {x.split(":")[0].strip() for x in exportadas.split(",")}
    assert (KIT / "ejemplo" / "app.png").is_file()


@pytest.mark.parametrize("cambio, dice", [
    (lambda p: p["planos"]["app"].update(desde=7), "no hay ningún plano"),
    (lambda p: p["planos"]["app"].update(entra=4, sale=4), "duran más que el plano"),
    (lambda p: p["textos"][0].update(hasta=1.5), "no da tiempo de leerlo"),
    (lambda p: p["textos"][0].update(tono="neon"), "tono claro, oro o frio"),
    (lambda p: p["textos"][1].update(hasta=12), "termina después"),
    (lambda p: p.update(ancho=1081), "tiene que ser par"),
    (lambda p: p.update(planos={}), "al menos uno"),
])
def test_validar_explica_el_error(cambio, dice):
    peli = copy.deepcopy(EJEMPLO)
    cambio(peli)
    assert any(dice in e for e in cine.validar(peli)), cine.validar(peli)


def test_solo_se_talla_lo_que_nombra_la_escena():
    p, t, c = cine.usadas("s.pon('farol'); s.pon('oro_monte', {}, 'oro'); escena('alba') // roca", ["farol", "roca"], ["monte", "suelo"])
    assert (p, t, c) == (["farol"], ["monte"], ["alba"])


def test_nuevo_no_pisa_una_carpeta_con_archivos(tmp_path):
    (tmp_path / "mio.txt").write_text("importante", encoding="utf-8")
    with pytest.raises(SystemExit):
        cine.main(["nuevo", str(tmp_path)])
    assert [f.name for f in tmp_path.iterdir()] == ["mio.txt"]


def test_cada_version_sale_de_los_cuadros_y_nunca_de_un_mp4(tmp_path):
    peli = {**EJEMPLO, "audio": "mezcla.wav"}
    for v in cine.VERSIONES:
        a = cine.argv_entregar("ffmpeg", tmp_path, peli, v)
        entradas = [a[i + 1] for i, x in enumerate(a) if x == "-i"]
        assert entradas[0].endswith("f_%04d.png") and entradas[1].endswith("mezcla.wav") and len(entradas) == 2
        assert "bt709" in a[a.index("-vf") + 1] and a[a.index("-t") + 1] == "10"
    assert "-c:a" not in cine.argv_entregar("ffmpeg", tmp_path, EJEMPLO, "redes")


def test_el_motor_se_detiene_si_hve_cambio(tmp_path):
    for f in {a for a, _, _ in motor.ARREGLOS}:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("otra version", encoding="utf-8")
    with pytest.raises(SystemExit, match="HVE cambió"):
        motor.arreglar(tmp_path)


def test_los_arreglos_encajan_en_el_hve_instalado(tmp_path):
    try:
        motor.buscar_hve()
    except SystemExit:
        pytest.skip("HVE no está instalado en este equipo")
    motor.preparar(tmp_path)
    assert (tmp_path / "motor" / "listo.txt").is_file() and "opts.hf" in (tmp_path / "motor" / "src" / "host.mjs").read_text(encoding="utf-8")


def test_nada_depende_del_azar_ni_del_reloj():
    for f in ("lib.mjs", "ejemplo/escenas.mjs"):
        t = (KIT / f).read_text(encoding="utf-8")
        assert not re.search(r"Math\.random\(|Date\.now\(|new Date", t), f


def test_la_skill_y_el_leeme_nombran_solo_piezas_que_existen():
    piezas = set(re.findall(r'^    "(\w+)": \(\w+,', (KIT / "tallar.py").read_text(encoding="utf-8"), re.M))
    ficha = (KIT.parents[1] / "skill" / "estilos-visuales" / "estilos" / "talla-madera.md").read_text(encoding="utf-8")
    linea = ficha.split("## Piezas del kit")[1].split("##")[0]
    nombradas = set(re.findall(r"`(\w+)`", linea))
    assert nombradas and nombradas <= piezas, nombradas - piezas


def test_el_render_sobrevive_a_quien_lo_pidio(tmp_path):
    """2026-12-23: OpenCode mata su árbol y los clientes MCP de Python su grupo (job) entero; el render moría en silencio."""
    import os
    import subprocess
    import sys
    import time
    import psutil
    if os.name != "nt":
        pytest.skip("solo Windows")
    kit = tmp_path / "kit"
    kit.mkdir()
    # el cine.py de verdad, con un trabajo de mentira que tarda y deja constancia
    codigo = (KIT / "cine.py").read_text(encoding="utf-8").replace(
        '    if len(a) < 2: sys.exit(__doc__)\n',
        '    import time; print("empecé", os.environ.get("CINE_SEGURO"), flush=True); time.sleep(6); print("terminé", flush=True); return\n', 1)
    (kit / "cine.py").write_text(codigo, encoding="utf-8")
    c = tmp_path / "peli"
    c.mkdir()
    # quien lo pide vive en un job que mata a todos al cerrarse, como el de un cliente MCP
    pide = f"""
import ctypes, subprocess, sys
from ctypes import wintypes as w
k = ctypes.WinDLL('kernel32'); k.CreateJobObjectW.restype = w.HANDLE; k.GetCurrentProcess.restype = w.HANDLE
class B(ctypes.Structure): _fields_ = [('a', ctypes.c_int64), ('b', ctypes.c_int64), ('f', w.DWORD), ('m', ctypes.c_size_t), ('n', ctypes.c_size_t), ('p', w.DWORD), ('q', ctypes.c_size_t), ('r', w.DWORD), ('s', w.DWORD)]
class E(ctypes.Structure): _fields_ = [('b', B), ('io', ctypes.c_uint64 * 6), ('x', ctypes.c_size_t * 4)]
e = E(); e.b.f = 0x2000; j = w.HANDLE(k.CreateJobObjectW(None, None))
assert k.SetInformationJobObject(j, 9, ctypes.byref(e), ctypes.sizeof(e)) and k.AssignProcessToJobObject(j, w.HANDLE(k.GetCurrentProcess()))
subprocess.run([sys.executable, {str(kit / 'cine.py')!r}, 'soltar', 'todo', {str(c)!r}])
"""
    subprocess.run([sys.executable, "-c", pide], env={**os.environ, "CINE_SEGURO": "1"}, timeout=60)
    assert psutil.pid_exists(int((c / "pid.txt").read_text()))
    for _ in range(40):
        if "terminé" in (c / "registro.txt").read_text(encoding="utf-8"):
            break
        time.sleep(.5)
    assert (c / "registro.txt").read_text(encoding="utf-8").split() == ["empecé", "1", "terminé"]
    assert not (c / "entorno.json").exists()
