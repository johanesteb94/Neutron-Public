"""Adaptador de Android (puente/ecosistemas/android.py): detectar por settings + gradlew + un build de Android,
preparar con el wrapper fijado por sha256 (con red, una vez), probar con --offline y vigilar libs.versions.toml."""

import subprocess

from puente import android, aislamiento, ecosistemas, jaula, laboratorio, procesos
from puente.ecosistemas import android as adaptador


class _Proc:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def _git(carpeta, *args):
    subprocess.run(["git", "-C", str(carpeta), *args], check=True, capture_output=True)


def _repo(tmp_path):
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "base")
    return tmp_path


def _proyecto(carpeta, build='plugins { alias(libs.plugins.android.application) }\n'):
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / "settings.gradle.kts").write_text('rootProject.name = "app"\n', encoding="utf-8")
    (carpeta / "gradlew.bat").write_text("", encoding="utf-8")
    (carpeta / "app").mkdir(exist_ok=True)
    (carpeta / "app" / "build.gradle.kts").write_text(build, encoding="utf-8")
    return carpeta


def _wrapper(destino, con_sha=True):
    (destino / "gradle" / "wrapper").mkdir(parents=True, exist_ok=True)
    sha = "distributionSha256Sum=abc123\n" if con_sha else ""
    (destino / "gradle" / "wrapper" / "gradle-wrapper.properties").write_text(
        "distributionUrl=https://services.gradle.org/distributions/gradle-9.1-bin.zip\n" + sha, encoding="utf-8")


def _escapado(ruta):
    return ruta.replace("\\", "\\\\").replace(":", "\\:")


def test_detectar_sin_gradlew(tmp_path):
    _proyecto(tmp_path)
    (tmp_path / "gradlew.bat").unlink()
    assert adaptador.detectar(tmp_path) is None


def test_detectar_si_los_build_no_son_de_android(tmp_path):
    _proyecto(tmp_path, build='plugins { id("java") }\n')
    assert adaptador.detectar(tmp_path) is None


def test_detectar_con_alias_y_lockfile(tmp_path):
    _proyecto(tmp_path, build="plugins { alias(libs.plugins.android.application) }\n")
    (tmp_path / "gradle").mkdir()
    (tmp_path / "gradle" / "libs.versions.toml").write_text("", encoding="utf-8")
    d = adaptador.detectar(tmp_path)
    assert d.ecosistema == "android" and d.gestor == "gradle"
    assert d.manifiestos == ["settings.gradle.kts", "app/build.gradle.kts"]
    assert d.lockfile == "gradle/libs.versions.toml"


def test_detectar_sin_lockfile(tmp_path):
    _proyecto(tmp_path)
    assert adaptador.detectar(tmp_path).lockfile == ""


def test_preparar_sin_sha_no_corre_nada(tmp_path, monkeypatch):
    llamadas = []
    monkeypatch.setattr(procesos, "correr", lambda *a, **k: llamadas.append(a) or _Proc())
    _wrapper(tmp_path, con_sha=False)
    r = adaptador.preparar(tmp_path, tmp_path)
    assert r["modo"] == "fallo" and "distributionSha256Sum" in r["detalle"]
    assert llamadas == []


def test_preparar_sin_android(tmp_path, monkeypatch):
    monkeypatch.setattr(android, "base", lambda: None)
    _wrapper(tmp_path)
    assert adaptador.preparar(tmp_path, tmp_path)["modo"] == "sin_herramienta"


def test_preparar_escribe_local_properties_y_corre_el_wrapper(tmp_path, monkeypatch):
    base = tmp_path / "Neutron-paquetes" / "android"
    base.mkdir(parents=True)
    destino = tmp_path / "tarea-1"
    destino.mkdir()
    _wrapper(destino)
    llamadas, ignorados = [], []
    monkeypatch.setattr(android, "base", lambda: base)
    monkeypatch.setattr(jaula, "entorno", lambda nombre, red=False: {"ENV": nombre, "RED": red})
    monkeypatch.setattr(aislamiento, "_ignorar", lambda carpeta, nombre: ignorados.append(nombre))
    monkeypatch.setattr(procesos, "correr", lambda args, **kw: llamadas.append((args, kw)) or _Proc(0))
    r = adaptador.preparar(tmp_path, destino)
    assert r["modo"] == "propio"
    assert (destino / "local.properties").read_text(encoding="utf-8").strip() == \
        "sdk.dir=" + _escapado(str(base / "sdk"))
    assert ignorados == ["local.properties", ".gradle", "build"]
    args, kw = llamadas[0]
    assert args == [str(destino / "gradlew.bat"), "--no-daemon", "--max-workers=2", "assembleDebug",
                    "testDebugUnitTest"]
    assert kw["cwd"] == destino and kw["timeout"] == 1800
    # El entorno de la jaula (sin llaves, con red) más lo de Android: solo este ecosistema lo recibe.
    assert kw["env"]["ENV"] == "preparar-tarea-1" and kw["env"]["RED"] is True


def test_preparar_fallo(tmp_path, monkeypatch):
    base = tmp_path / "android"
    base.mkdir()
    monkeypatch.setattr(android, "base", lambda: base)
    monkeypatch.setattr(jaula, "entorno", lambda nombre, red=False: {})
    monkeypatch.setattr(aislamiento, "_ignorar", lambda carpeta, nombre: None)
    monkeypatch.setattr(procesos, "correr", lambda args, **kw: _Proc(1, stdout="", stderr="falló la compilación"))
    _wrapper(tmp_path)
    r = adaptador.preparar(tmp_path, tmp_path)
    assert r["modo"] == "fallo" and "falló la compilación" in r["detalle"]


def test_comando_pruebas_con_offline(tmp_path):
    _proyecto(tmp_path)
    assert adaptador.comando_pruebas(tmp_path) == [".\\gradlew.bat", "--offline", "--no-daemon", "--max-workers=2",
                                                   "testDebugUnitTest", "assembleDebug"]


def test_comando_pruebas_sin_gradlew_bat(tmp_path):
    _proyecto(tmp_path)
    (tmp_path / "gradlew.bat").unlink()
    (tmp_path / "gradlew").write_text("", encoding="utf-8")
    assert adaptador.comando_pruebas(tmp_path) is None


def test_dependencias_nuevas_de_toml_y_build(tmp_path):
    repo = _repo(tmp_path)
    (repo / "gradle").mkdir()
    toml = repo / "gradle" / "libs.versions.toml"
    toml.write_text(
        "[versions]\ncoreKtx = \"1.17.0\"\n\n"
        "[libraries]\n"
        "androidx-core-ktx = { module = \"androidx.core:core-ktx\", version.ref = \"coreKtx\" }\n\n"
        "[plugins]\n"
        "android-application = { id = \"com.android.application\", version = \"9.0.0\" }\n",
        encoding="utf-8")
    (repo / "build.gradle.kts").write_text('id("com.example.viejo") version "1.0.0"\n', encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    base = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    toml.write_text(
        "[versions]\ncoreKtx = \"1.18.0\"\n\n"
        "[libraries]\n"
        "androidx-core-ktx = { module = \"androidx.core:core-ktx\", version.ref = \"coreKtx\" }\n"
        "androidx-lifecycle = { group = \"androidx.lifecycle\", name = \"lifecycle-runtime\", "
        "version = \"2.8.0\" }\n\n"
        "[plugins]\n"
        "android-application = { id = \"com.android.application\", version = \"9.0.0\" }\n"
        "kotlin-android = { id = \"org.jetbrains.kotlin.android\", version = { ref = \"coreKtx\" } }\n",
        encoding="utf-8")
    (repo / "build.gradle.kts").write_text(
        'id("com.example.viejo") version "1.0.0"\nimplementation("com.example:nueva:2.0")\n', encoding="utf-8")
    assert adaptador.dependencias_nuevas(repo, base) == [
        "gradle: androidx.core:core-ktx 1.18.0",
        "gradle: androidx.lifecycle:lifecycle-runtime 2.8.0",
        "gradle: org.jetbrains.kotlin.android 1.18.0",
        "gradle: com.example:nueva:2.0",
    ]
    assert adaptador.dependencias_nuevas(repo, "") == []


def test_ecosistemas_detecta_android_y_no_estatico(tmp_path):
    _proyecto(tmp_path)
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
    assert [d.ecosistema for d in ecosistemas.detectar(tmp_path)] == ["android"]


def test_memoria_de_android_y_vacia(tmp_path):
    _proyecto(tmp_path / "and")
    assert laboratorio._memoria_de(tmp_path / "and") == 3584
    (tmp_path / "vacia").mkdir()
    assert laboratorio._memoria_de(tmp_path / "vacia") is None
