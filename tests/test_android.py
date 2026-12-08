"""puente/android.py: Java, SDK, Android CLI y adb en <unidad>:\\Neutron-paquetes\\android (tablero #166)."""

import json
import os
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from puente import android, jaula
from puente.config import CONFIG


@pytest.fixture(autouse=True)
def sin_equipo_real(monkeypatch):
    """Ninguna prueba debe mirar el Android real de este equipo."""
    monkeypatch.setattr(android, "_unidades", lambda: [])


def _base(tmp_path, piezas=("cli", "java", "adb", "gradle")):
    base = tmp_path / "Neutron-paquetes" / "android"
    base.mkdir(parents=True, exist_ok=True)
    if "cli" in piezas:
        (base / "cli").mkdir(exist_ok=True)
        (base / "cli" / "android.exe").write_bytes(b"MZ")
    if "java" in piezas:
        (base / "jdk" / "bin").mkdir(parents=True, exist_ok=True)
        (base / "jdk" / "bin" / "java.exe").write_bytes(b"MZ")
    if "adb" in piezas:
        (base / "sdk" / "platform-tools").mkdir(parents=True, exist_ok=True)
        (base / "sdk" / "platform-tools" / "adb.exe").write_bytes(b"MZ")
    if "gradle" in piezas:
        (base / "gradle-home").mkdir(exist_ok=True)
    return base


def _apuntar(monkeypatch, base):
    monkeypatch.setitem(CONFIG.setdefault("android", {}), "base", str(base))


def _falso(resultado):
    llamadas = []

    def correr(argv, **kw):
        llamadas.append((argv, kw))
        return resultado

    return correr, llamadas


def test_base_configurada_y_rutas(tmp_path, monkeypatch):
    base = _base(tmp_path)
    _apuntar(monkeypatch, base)
    assert android.base() == base
    r = android.rutas()
    assert r["base"] == str(base)
    assert r["java"] == str(base / "jdk" / "bin" / "java.exe")
    assert r["adb"] == str(base / "sdk" / "platform-tools" / "adb.exe")
    assert r["cli"] == str(base / "cli")
    assert r["gradle_home"] == str(base / "gradle-home")
    assert r["usuario"] == str(base / "usuario") and (base / "usuario").is_dir()
    assert android.faltantes() == []


def test_base_busca_en_neutron_paquetes(tmp_path, monkeypatch):
    base = _base(tmp_path)
    _apuntar(monkeypatch, tmp_path / "no-existe")
    monkeypatch.setattr(android, "_unidades", lambda: [tmp_path])
    assert android.base() == base


def test_sin_base(tmp_path, monkeypatch):
    _apuntar(monkeypatch, tmp_path / "no-existe")
    assert android.base() is None
    assert android.rutas() == {clave: "" for clave in android._CLAVES}
    assert android.variables() == {}
    assert android.entorno({"PATH": "C:/otro"})["PATH"] == "C:/otro"
    falta = android.faltantes()
    assert len(falta) == 1 and "Neutron-paquetes" in falta[0] and "Java" in falta[0]


def test_faltantes_por_pieza(tmp_path, monkeypatch):
    base = _base(tmp_path, piezas=("java",))
    _apuntar(monkeypatch, base)
    falta = android.faltantes()
    assert any("SDK" in f for f in falta) and any("CLI" in f for f in falta)
    assert not any("Java" in f for f in falta)


def test_variables_y_entorno(tmp_path, monkeypatch):
    base = _base(tmp_path)
    _apuntar(monkeypatch, base)
    v = android.variables()
    assert v["JAVA_HOME"] == str(base / "jdk")
    assert v["ANDROID_HOME"] == v["ANDROID_SDK_ROOT"] == str(base / "sdk")
    assert v["GRADLE_USER_HOME"] == str(base / "gradle-home")
    assert v["ANDROID_USER_HOME"] == str(base / "usuario")
    assert v["PATH_DELANTE"].split(os.pathsep) == [
        str(base / "jdk" / "bin"), str(base / "sdk" / "platform-tools"), str(base / "cli")]
    env = android.entorno({"PATH": "C:/otro", "X": "1"})
    assert env["PATH"].split(os.pathsep)[0] == str(base / "jdk" / "bin")
    assert env["PATH"].endswith(os.pathsep + "C:/otro")
    assert "PATH_DELANTE" not in env and env["X"] == "1"
    assert env["JAVA_HOME"] == str(base / "jdk")


SALIDA_ADB = """List of devices attached
R58M12ABCDE            device usb:1-1 product:beyond1 model:SM_G973F device:beyond1 transport_id:1
emulator-5554          unauthorized
* daemon not running; starting now at tcp:5037
"""


def test_dispositivos(tmp_path, monkeypatch):
    base = _base(tmp_path)
    _apuntar(monkeypatch, base)
    correr, llamadas = _falso(SimpleNamespace(returncode=0, stdout=SALIDA_ADB, stderr=""))
    assert android.dispositivos(correr=correr) == [
        {"serial": "R58M12ABCDE", "estado": "device", "modelo": "SM_G973F"},
        {"serial": "emulator-5554", "estado": "unauthorized", "modelo": ""},
    ]
    argv, kw = llamadas[0]
    assert argv == [str(base / "sdk" / "platform-tools" / "adb.exe"), "devices", "-l"]
    assert kw["timeout"] == 20 and kw["text"] is True


def test_dispositivos_sin_adb(tmp_path, monkeypatch):
    _apuntar(monkeypatch, _base(tmp_path, piezas=("java",)))

    def no_llamar(*a, **k):
        raise AssertionError("no debe correr adb")

    assert android.dispositivos(correr=no_llamar) == []


def test_instalar_rechaza_txt_sin_correr(tmp_path, monkeypatch):
    _apuntar(monkeypatch, _base(tmp_path))
    archivo = tmp_path / "nota.txt"
    archivo.write_text("hola", encoding="utf-8")

    def no_llamar(*a, **k):
        raise AssertionError("no debe correr adb")

    r = android.instalar(archivo, correr=no_llamar)
    assert r["ok"] is False and ".apk" in r["detalle"]


def test_instalar_arma_argv_con_serial(tmp_path, monkeypatch):
    base = _base(tmp_path)
    _apuntar(monkeypatch, base)
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"PK")
    correr, llamadas = _falso(SimpleNamespace(returncode=0, stdout="Success\n", stderr=""))
    assert android.instalar(apk, serial="R58M12ABCDE", correr=correr)["ok"] is True
    argv, kw = llamadas[0]
    assert argv == [str(base / "sdk" / "platform-tools" / "adb.exe"), "-s", "R58M12ABCDE",
                    "install", "-r", str(apk)]
    assert kw["timeout"] == 180 and kw["text"] is True


def test_captura_rechaza_no_png(tmp_path, monkeypatch):
    _apuntar(monkeypatch, _base(tmp_path))
    destino = tmp_path / "pantalla.png"
    correr, _ = _falso(SimpleNamespace(returncode=0, stdout=b"no soy png", stderr=b"error de adb"))
    r = android.captura(destino, correr=correr)
    assert r["ok"] is False and not destino.exists() and "error de adb" in r["detalle"]


def test_captura_escribe_png(tmp_path, monkeypatch):
    base = _base(tmp_path)
    _apuntar(monkeypatch, base)
    destino = tmp_path / "capturas" / "pantalla.png"
    png = b"\x89PNG\r\n\x1a\n" + b"datos"
    correr, llamadas = _falso(SimpleNamespace(returncode=0, stdout=png, stderr=b""))
    r = android.captura(destino, serial="emulator-5554", correr=correr)
    assert r["ok"] is True and destino.read_bytes() == png
    argv, kw = llamadas[0]
    assert argv == [str(base / "sdk" / "platform-tools" / "adb.exe"), "-s", "emulator-5554",
                    "exec-out", "screencap", "-p"]
    assert kw["timeout"] == 30 and "text" not in kw


@pytest.mark.parametrize("serial", ["con espacio", "a;b", "x" * 65, "ñ"])
def test_serial_invalido(tmp_path, monkeypatch, serial):
    _apuntar(monkeypatch, _base(tmp_path))
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"PK")
    with pytest.raises(ValueError):
        android.instalar(apk, serial=serial, correr=lambda *a, **k: None)
    with pytest.raises(ValueError):
        android.captura(tmp_path / "x.png", serial=serial, correr=lambda *a, **k: None)


def test_jaula_entorno_con_android(tmp_path, monkeypatch):
    monkeypatch.setattr(jaula, "DATOS", tmp_path / "datos")
    base = _base(tmp_path)
    _apuntar(monkeypatch, base)
    monkeypatch.delenv("JAVA_HOME", raising=False)
    # La jaula de siempre NO recibe Android (Python, Rust y los demás quedan igual): solo se agrega para un
    # proyecto Android (laboratorio.correr y ecosistemas/android.preparar llaman android.entorno).
    assert "JAVA_HOME" not in jaula.entorno("prueba")
    env = android.entorno(jaula.entorno("prueba"))
    assert env["JAVA_HOME"] == str(base / "jdk")
    assert env["GRADLE_USER_HOME"] == str(base / "gradle-home")
    assert env["ANDROID_USER_HOME"] == str(base / "usuario")
    assert env["NEUTRON_EJECUTOR"] == "1"
    assert env["PATH"].split(os.pathsep)[0] == str(base / "jdk" / "bin")


def test_jaula_entorno_sin_android(tmp_path, monkeypatch):
    monkeypatch.setattr(jaula, "DATOS", tmp_path / "datos")
    monkeypatch.delenv("JAVA_HOME", raising=False)
    _apuntar(monkeypatch, tmp_path / "no-existe")
    env = jaula.entorno("prueba")
    assert "JAVA_HOME" not in env and "ANDROID_HOME" not in env and "GRADLE_USER_HOME" not in env
    assert env["NEUTRON_EJECUTOR"] == "1"


def test_apk_de_tarea_elige_el_mas_reciente(tmp_path):
    viejo = tmp_path / "app" / "build" / "outputs" / "apk" / "debug" / "app-debug.apk"
    nuevo = tmp_path / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk"
    for ruta in (viejo, nuevo):
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_bytes(b"PK")
    os.utime(viejo, (1_000_000, 1_000_000))
    os.utime(nuevo, (2_000_000, 2_000_000))
    assert Path(android.apk_de_tarea(tmp_path)).resolve() == nuevo.resolve()


def test_apk_de_tarea_sin_apk(tmp_path):
    assert android.apk_de_tarea(tmp_path) == ""
    assert android.apk_de_tarea(tmp_path / "no-existe") == ""


SALIDA_LAYOUT = """Installing layout instrumentation server...
[
  {"package": "com.android.systemui", "window-title": "Notificaciones", "type": "window",
   "bounds": [0, 0, 1080, 2400],
   "content": [{"class": "android.widget.TextView", "text": "RedSocial: te etiquetaron en una foto",
                "content-desc": "", "resource-id": "id/aviso", "bounds": [0, 0, 10, 10],
                "center": [5, 5], "interactions": []}]},
  {"package": "com.transsion.hilauncher", "window-title": "Inicio", "type": "window",
   "bounds": [0, 0, 1080, 2400],
   "content": [{"class": "android.widget.TextView", "text": "Idiomas: practica hoy",
                "content-desc": "", "resource-id": "id/icono", "bounds": [0, 0, 10, 10],
                "center": [5, 5], "interactions": []}]},
  {"package": "com.neutron.hola", "window-title": "Hola", "type": "window",
   "bounds": [0, 0, 1080, 2400],
   "content": [{"class": "android.widget.Button", "text": "Saludar",
                "content-desc": "botón saludar", "resource-id": "com.neutron.hola:id/saludar",
                "bounds": [0, 0, 10, 10], "center": [5, 5], "interactions": ["clickable"]}]}
]
"""


def test_layout_filtra_solo_el_paquete(tmp_path, monkeypatch):
    base = _base(tmp_path)
    _apuntar(monkeypatch, base)
    correr, llamadas = _falso(SimpleNamespace(returncode=0, stdout=SALIDA_LAYOUT, stderr=""))
    r = android.layout("com.neutron.hola", correr=correr)
    assert r["ok"] is True and len(r["ventanas"]) == 1
    assert r["ventanas"][0]["package"] == "com.neutron.hola"
    texto = json.dumps(r, ensure_ascii=False)
    for ajeno in ("RedSocial", "Idiomas", "systemui", "hilauncher"):
        assert ajeno not in texto
    argv, kw = llamadas[0]
    assert argv == [str(base / "cli" / "android.exe"), "--no-metrics", "layout"]
    assert kw["timeout"] == 120 and kw["text"] is True
    assert kw["encoding"] == "utf-8" and kw["errors"] == "replace" and kw["capture_output"] is True


def test_layout_con_serial_agrega_device(tmp_path, monkeypatch):
    base = _base(tmp_path)
    _apuntar(monkeypatch, base)
    correr, llamadas = _falso(SimpleNamespace(returncode=0, stdout=SALIDA_LAYOUT, stderr=""))
    assert android.layout("com.neutron.hola", serial="R58M12ABCDE", correr=correr)["ok"] is True
    argv, _ = llamadas[0]
    assert argv == [str(base / "cli" / "android.exe"), "--no-metrics", "layout",
                    "--device", "R58M12ABCDE"]


@pytest.mark.parametrize("paquete", ["", "hola", "com", "com.1x", "com..x", "com.x;rm", "com.x y"])
def test_layout_paquete_invalido(tmp_path, monkeypatch, paquete):
    _apuntar(monkeypatch, _base(tmp_path))

    def no_llamar(*a, **k):
        raise AssertionError("no debe correr la Android CLI")

    with pytest.raises(ValueError):
        android.layout(paquete, correr=no_llamar)


def test_layout_json_roto(tmp_path, monkeypatch):
    _apuntar(monkeypatch, _base(tmp_path))
    roto = 'Installing layout instrumentation server...\n[{"package": "com.neutron.hola",'
    correr, _ = _falso(SimpleNamespace(returncode=0, stdout=roto, stderr=""))
    r = android.layout("com.neutron.hola", correr=correr)
    assert r["ok"] is False and r["ventanas"] == [] and r["detalle"]


def test_layout_timeout(tmp_path, monkeypatch):
    _apuntar(monkeypatch, _base(tmp_path))

    def correr(argv, **kw):
        raise subprocess.TimeoutExpired(argv, 120)

    r = android.layout("com.neutron.hola", correr=correr)
    assert r["ok"] is False and r["ventanas"] == [] and "120" in r["detalle"]


def test_layout_app_fuera_de_pantalla(tmp_path, monkeypatch):
    _apuntar(monkeypatch, _base(tmp_path))
    correr, _ = _falso(SimpleNamespace(returncode=0, stdout=SALIDA_LAYOUT, stderr=""))
    r = android.layout("com.otra.app", correr=correr)
    assert r["ok"] is False and r["ventanas"] == [] and "no está en pantalla" in r["detalle"]


def test_adaptador_apk():
    from puente import artefactos
    assert "apk" in artefactos.ADAPTADORES
    assert artefactos.detectar_tipo(Path("x.apk")) == "apk"


def test_herramienta_android_existe():
    import servidor_mcp
    assert callable(getattr(servidor_mcp, "android", None))


def test_adb_que_se_cuelga_no_rompe(tmp_path, monkeypatch):
    import subprocess as sp
    from puente import android
    adb = tmp_path / "sdk" / "platform-tools" / "adb.exe"
    adb.parent.mkdir(parents=True)
    adb.write_bytes(b"")
    (tmp_path / "jdk" / "bin").mkdir(parents=True)
    (tmp_path / "jdk" / "bin" / "java.exe").write_bytes(b"")
    monkeypatch.setitem(android.CONFIG, "android", {"base": str(tmp_path)})
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"x")

    def colgado(argv, **kw):
        raise sp.TimeoutExpired(argv, 1)

    assert android.dispositivos(correr=colgado) == []
    r = android.instalar(apk, correr=colgado)
    assert r["ok"] is False and "a tiempo" in r["detalle"]
    r = android.captura(tmp_path / "c.png", correr=colgado)
    assert r["ok"] is False and "a tiempo" in r["detalle"]


def test_instalar_con_otra_llave_lo_explica_y_no_desinstala(tmp_path, monkeypatch):
    from puente import android
    adb = tmp_path / "sdk" / "platform-tools" / "adb.exe"
    adb.parent.mkdir(parents=True)
    adb.write_bytes(b"")
    monkeypatch.setitem(android.CONFIG, "android", {"base": str(tmp_path)})
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"x")
    llamadas = []

    class R:
        returncode = 1
        stdout = "Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match]"
        stderr = ""

    def correr(argv, **kw):
        llamadas.append(argv)
        return R()

    r = android.instalar(apk, correr=correr)
    assert r["ok"] is False and "otra llave" in r["detalle"]
    assert len(llamadas) == 1 and "uninstall" not in llamadas[0]
