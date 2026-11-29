"""Colibri se adapta a la tarjeta de cada equipo (2026-11-10).

En la oficina (T1000, «compute capability» 7.5) se arrancaba con CUDA a la fuerza: Colibri reservaba 4,9 GB de
VRAM, cada operación fallaba («no kernel image is available», 1.707 veces en el registro) y todo se calculaba
en CPU. Su CUDA solo corre en tarjetas 8.0 o más; las anteriores van por Vulkan (medido aquí: 37 s contra 52 s
en CPU). Y empaquetado en el .exe, sys.executable es Neutron.exe: el lanzador de Colibri necesita un Python."""

from types import SimpleNamespace

from puente import colibri


def _smi(monkeypatch, salida, hay=True):
    monkeypatch.setattr(colibri.shutil, "which", lambda n: "nvidia-smi.exe" if hay and n == "nvidia-smi" else None)
    monkeypatch.setattr(colibri.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=salida, returncode=0))


def test_la_tarjeta_se_lee_de_nvidia_smi_y_con_varias_gana_la_mas_capaz(monkeypatch):
    _smi(monkeypatch, "NVIDIA T1000 8GB, 7.5, 8192\nNVIDIA GeForce RTX 3050 Laptop GPU, 8.6, 4096\nbasura\n")
    assert colibri.tarjeta() == {"nombre": "NVIDIA GeForce RTX 3050 Laptop GPU", "capacidad": 8.6, "vram_mb": 4096}
    _smi(monkeypatch, "", hay=False)
    assert colibri.tarjeta() == {}


def test_cada_equipo_usa_el_motor_que_su_tarjeta_soporta():
    assert colibri.motor_grafico({"nombre": "RTX 3050", "capacidad": 8.6, "vram_mb": 4096}) == "cuda"
    assert colibri.motor_grafico({"nombre": "T1000", "capacidad": 7.5, "vram_mb": 8192}) == "vulkan"
    assert colibri.motor_grafico({}) == "cpu"  # sin NVIDIA no se usa la gráfica integrada


def test_los_argumentos_de_cada_motor(tmp_path):
    (tmp_path / "shaders").mkdir()
    args, env = colibri._como_arrancar(tmp_path, "cuda")
    assert args == ["--gpu", "auto", "--auto-tier"] and env == {"COLI_VULKAN": "0"}
    args, env = colibri._como_arrancar(tmp_path, "vulkan")
    assert "--gpu" not in args and "--auto-tier" in args  # --gpu exige el CUDA que esa tarjeta no corre
    assert env["COLI_VULKAN"] == "1" and env["COLI_CUDA"] == "0" and env["COLI_VK_SHADERS"] == str(tmp_path / "shaders")
    args, env = colibri._como_arrancar(tmp_path, "cpu")
    assert args[:2] == ["--gpu", "none"]


def test_empaquetado_se_busca_el_python_del_equipo(monkeypatch):
    assert colibri._python() == [colibri.sys.executable]  # desde el código, el de Neutron
    monkeypatch.setattr(colibri.sys, "frozen", True, raising=False)
    rutas = {"py": r"C:\Windows\py.exe", "python": r"C:\Users\x\AppData\Local\Microsoft\WindowsApps\python.exe"}
    monkeypatch.setattr(colibri.shutil, "which", lambda n: rutas.get(n))
    assert colibri._python() == [r"C:\Windows\py.exe", "-3"]
    rutas.pop("py")  # solo queda el «python» de la Tienda, que no es un Python
    assert colibri._python() is None


def test_sin_python_no_lanza_nada_y_dice_que_hacer(monkeypatch, tmp_path):
    motor = tmp_path / "v9"
    (tmp_path / "modelos" / "m").mkdir(parents=True)
    motor.mkdir()
    (motor / "coli").write_text("", encoding="utf-8")
    monkeypatch.setattr(colibri, "CARPETA", tmp_path)
    monkeypatch.setattr(colibri, "corriendo", lambda: False)
    monkeypatch.setattr(colibri, "_python", lambda: None)
    lanzados = []
    monkeypatch.setattr(colibri.subprocess, "Popen", lambda *a, **k: lanzados.append(a))
    assert "Python 3" in colibri.arrancar() and lanzados == []


def test_arranca_con_vulkan_en_una_tarjeta_anterior(monkeypatch, tmp_path):
    motor = tmp_path / "v9"
    (tmp_path / "modelos" / "m").mkdir(parents=True)
    motor.mkdir()
    (motor / "coli").write_text("", encoding="utf-8")
    monkeypatch.setattr(colibri, "CARPETA", tmp_path)
    monkeypatch.setattr(colibri, "corriendo", lambda: False)
    monkeypatch.setattr(colibri, "tarjeta", lambda: {"nombre": "NVIDIA T1000 8GB", "capacidad": 7.5, "vram_mb": 8192})
    lanzados = []
    monkeypatch.setattr(colibri.subprocess, "Popen", lambda args, **k: lanzados.append((args, k["env"])))
    mensaje = colibri.arrancar()
    assert "Vulkan en NVIDIA T1000 8GB" in mensaje
    args, env = lanzados[0]
    assert "--gpu" not in args and env["COLI_VULKAN"] == "1"
