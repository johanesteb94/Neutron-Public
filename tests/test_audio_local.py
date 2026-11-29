"""Pruebas de puente/audio_local.py y del runner de ACE-Step.

Nada de red, nada de instalar y nada de GPU: los procesos se simulan con `correr` y los paquetes se
apuntan en una carpeta temporal (LOCALAPPDATA a tmp_path).
"""

import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from puente import audio_local


@pytest.fixture
def local(monkeypatch, tmp_path):
    """paquetes.json de este equipo, dentro de tmp_path: no toca el del dueño."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    return tmp_path / "local" / "Neutron" / "paquetes.json"


@pytest.fixture
def instalado(local, tmp_path):
    """Una instalación de mentira con el Python del .venv y los pesos, ya apuntada."""
    base = tmp_path / "ace"
    (base / ".venv" / "Scripts").mkdir(parents=True)
    (base / ".venv" / "Scripts" / "python.exe").write_text("", encoding="utf-8")
    (base / "checkpoints" / "acestep-v15-turbo").mkdir(parents=True)
    audio_local.guardar_paquete("audio", {"carpeta": str(base), "commit": audio_local.COMMIT})
    return base


def _disco(libre_gb):
    return SimpleNamespace(total=0, used=0, free=int(libre_gb * 1024 ** 3))


# --- archivo_local / leer_paquetes / guardar_paquete ------------------------------------------


def test_archivo_local_va_a_localappdata(local, monkeypatch, tmp_path):
    assert audio_local.archivo_local() == local
    monkeypatch.delenv("LOCALAPPDATA")
    monkeypatch.setattr(audio_local.Path, "home", classmethod(lambda cls: tmp_path))
    assert audio_local.archivo_local() == tmp_path / ".neutron" / "paquetes.json"


def test_leer_paquetes_sin_archivo_o_danado_es_vacio(local):
    assert audio_local.leer_paquetes() == {}
    local.parent.mkdir(parents=True)
    local.write_text("{esto no es json", encoding="utf-8")
    assert audio_local.leer_paquetes() == {}


def test_guardar_paquete_es_atomico_y_carpeta_solo_si_existe(local, tmp_path):
    base = tmp_path / "ace"
    audio_local.guardar_paquete("audio", {"carpeta": str(base)})
    assert json.loads(local.read_text(encoding="utf-8"))["audio"]["carpeta"] == str(base)
    assert not local.with_name(local.name + ".tmp").exists()
    assert audio_local.carpeta() is None          # apuntada pero no existe en este disco
    base.mkdir()
    assert audio_local.carpeta() == base


# --- revisar_destino --------------------------------------------------------------------------


def test_revisar_destino_relativa_es_error(local):
    with pytest.raises(ValueError, match="ruta completa"):
        audio_local.revisar_destino("musica")


def test_revisar_destino_dentro_de_neutron_es_error(local):
    with pytest.raises(ValueError, match="dentro de Neutron"):
        audio_local.revisar_destino(Path(audio_local.RAIZ) / "musica")


def test_revisar_destino_carpeta_ajena_con_cosas_es_error(local, tmp_path):
    llena = tmp_path / "otro-programa"
    llena.mkdir()
    (llena / "algo.txt").write_text("hola", encoding="utf-8")
    with pytest.raises(ValueError, match="otro programa"):
        audio_local.revisar_destino(llena)


def test_revisar_destino_carpeta_vacia_ok_segun_el_espacio(local, monkeypatch, tmp_path):
    vacia = tmp_path / "nueva"
    vacia.mkdir()
    monkeypatch.setattr(audio_local.shutil, "disk_usage", lambda ruta: _disco(100))
    info = audio_local.revisar_destino(vacia)
    assert info["destino"] == str(vacia)
    assert info["libre_gb"] == 100.0
    assert info["alcanza"] is True
    assert isinstance(info["unidad"], str) and info["unidad"]

    monkeypatch.setattr(audio_local.shutil, "disk_usage", lambda ruta: _disco(10))
    info = audio_local.revisar_destino(tmp_path / "todavia-no-existe")
    assert info["libre_gb"] == 10.0
    assert info["alcanza"] is False


def test_revisar_destino_una_instalacion_previa_se_acepta(local, monkeypatch, tmp_path):
    base = tmp_path / "ace"
    base.mkdir()
    (base / "pyproject.toml").write_text('[project]\nname = "acestep"\n', encoding="utf-8")
    monkeypatch.setattr(audio_local.shutil, "disk_usage", lambda ruta: _disco(100))
    assert audio_local.revisar_destino(base)["destino"] == str(base)


def test_revisar_destino_en_c_da_aviso_pero_no_error(local, monkeypatch, tmp_path):
    monkeypatch.setenv("SystemRoot", "C:\\Windows")
    monkeypatch.setattr(audio_local.shutil, "disk_usage", lambda ruta: _disco(100))
    info = audio_local.revisar_destino(Path("C:\\NeutronMusica"))
    assert info["unidad"] == "C:"
    assert "disco del sistema" in info["aviso"]
    info = audio_local.revisar_destino(tmp_path / "nueva")
    assert info["unidad"] != "C:" or info["aviso"]  # en un tmp_path de C: también avisa, pero nunca falla


# --- pasos_instalar / instalar ----------------------------------------------------------------


def test_pasos_instalar_en_orden_con_commit_y_hooks(local, tmp_path):
    destino = tmp_path / "ace"
    pasos = audio_local.pasos_instalar(destino)

    assert [nombre for nombre, _, _ in pasos] == [
        "descargar código", "fijar versión", "instalar dependencias", "descargar pesos",
    ]
    clone, checkout, sync, pesos = pasos
    assert clone[1][0] == "git" and audio_local.REPO in clone[1]
    assert clone[1][1:3] == ["-c", "core.symlinks=false"]
    assert checkout[1][5:7] == ["-c", "core.hooksPath=NUL"]
    assert audio_local.COMMIT in checkout[1]
    assert "core.symlinks=false" in checkout[1]
    assert sync[1] == ["uv", "sync", "--no-dev", "--python", "3.11"]
    assert pesos[1][:4] == ["uv", "run", "--no-sync", "acestep-download"]
    assert str(destino / "checkpoints") in pesos[1]
    assert Path(sync[2]["UV_CACHE_DIR"]).parent == destino
    assert sync[2]["_cwd"] == str(destino)
    assert pesos[2]["HF_HUB_DISABLE_TELEMETRY"] == "1"


def test_pasos_instalar_salta_git_si_ya_esta_el_commit(local, monkeypatch, tmp_path):
    monkeypatch.setattr(audio_local, "_commit_actual", lambda destino: audio_local.COMMIT)
    pasos = audio_local.pasos_instalar(tmp_path / "ace")
    assert [nombre for nombre, _, _ in pasos] == ["instalar dependencias", "descargar pesos"]


class Proceso:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


def test_instalar_corre_los_cuatro_pasos_y_guarda(local, monkeypatch, tmp_path):
    monkeypatch.setattr(audio_local.shutil, "disk_usage", lambda ruta: _disco(100))
    monkeypatch.setattr(audio_local, "_commit_actual", lambda destino: None)
    destino = tmp_path / "ace"
    llamadas, avisos = [], []

    def falso(argv, **opciones):
        llamadas.append((argv, opciones))
        destino.mkdir(exist_ok=True)          # git clone la crearía
        return Proceso()

    resultado = audio_local.instalar(destino, avance=avisos.append, correr=falso)

    assert resultado["ok"] is True
    assert resultado["carpeta"] == str(destino)
    assert isinstance(resultado["segundos"], float)
    assert [c[0][0] for c in llamadas] == ["git", "git", "uv", "uv"]
    assert avisos == ["descargar código", "fijar versión", "instalar dependencias", "descargar pesos"]
    assert llamadas[2][1]["cwd"] == str(destino)          # uv sync dentro de la carpeta
    assert llamadas[2][1]["timeout"] == 3600
    assert llamadas[3][1]["timeout"] == 7200
    assert audio_local.leer_paquetes()["audio"]["commit"] == audio_local.COMMIT
    assert audio_local.carpeta() == destino


def test_instalar_si_un_paso_falla_no_guarda_nada(local, monkeypatch, tmp_path):
    monkeypatch.setattr(audio_local.shutil, "disk_usage", lambda ruta: _disco(100))
    monkeypatch.setattr(audio_local, "_commit_actual", lambda destino: None)
    destino = tmp_path / "ace"

    def falso(argv, **opciones):
        if argv[0] == "uv" and argv[1] == "sync":
            destino.mkdir(exist_ok=True)
            return Proceso(returncode=1, stderr="no se pudo instalar torch")
        destino.mkdir(exist_ok=True)
        return Proceso()

    resultado = audio_local.instalar(destino, correr=falso)

    assert resultado["ok"] is False
    assert resultado["paso"] == "instalar dependencias"
    assert "torch" in resultado["error"]
    assert "audio" not in audio_local.leer_paquetes()


def test_instalar_sin_espacio_no_corre_nada(local, monkeypatch, tmp_path):
    monkeypatch.setattr(audio_local.shutil, "disk_usage", lambda ruta: _disco(5))

    def falso(argv, **opciones):
        raise AssertionError("no se tenía que correr nada sin espacio")

    resultado = audio_local.instalar(tmp_path / "ace", correr=falso)

    assert resultado["ok"] is False
    assert "espacio" in resultado["error"]


# --- argv_musica / generar_musica -------------------------------------------------------------


def test_argv_musica_sin_instalar_es_runtime_error(local, tmp_path):
    with pytest.raises(RuntimeError, match="no está instalada"):
        audio_local.argv_musica("rock suave", tmp_path / "m.wav")


@pytest.mark.parametrize(
    "cambios",
    [
        {"duracion": 4},
        {"duracion": 181},
        {"duracion": "30"},
        {"semilla": -2},
        {"bpm": 20},
        {"salida": "m.txt"},
        {"descripcion": ""},
        {"descripcion": "rock\ncon orden"},
        {"letra": "x" * 4001},
    ],
)
def test_argv_musica_valida_los_rangos(instalado, tmp_path, cambios):
    datos = {"descripcion": "rock suave", "salida": str(tmp_path / "m.mp3")}
    datos.update(cambios)
    with pytest.raises(ValueError):
        audio_local.argv_musica(**datos)


def test_argv_musica_arma_el_comando_y_la_letra_va_a_archivo(instalado, tmp_path):
    salida = tmp_path / "cancion" / "m.mp3"
    argv = audio_local.argv_musica("pop alegre", salida, 45, "la la la\nna na", 7, 120)

    assert argv[0] == str(instalado / ".venv" / "Scripts" / "python.exe")
    assert argv[1] == str(audio_local.RUNNER)
    pares = dict(zip(argv[2::2], argv[3::2]))
    assert pares["--carpeta"] == str(instalado)
    assert pares["--descripcion"] == "pop alegre"
    assert pares["--duracion"] == "45"
    assert pares["--semilla"] == "7"
    assert pares["--bpm"] == "120"
    letra = Path(pares["--letra-archivo"])
    assert letra == Path(str(salida) + ".letra.txt")
    assert letra.read_text(encoding="utf-8") == "la la la\nna na"
    assert all("la la la" not in trozo for trozo in argv)


def test_argv_musica_sin_letra_no_lleva_archivo(instalado, tmp_path):
    argv = audio_local.argv_musica("solo piano", tmp_path / "m.wav")
    assert "--letra-archivo" not in argv
    assert not (tmp_path / "m.wav.letra.txt").exists()


def test_generar_musica_lee_el_aviso_del_runner(instalado, tmp_path):
    salida = tmp_path / "m.wav"
    salida.write_bytes(b"RIFF falso")
    llamadas = []

    def falso(argv, **opciones):
        llamadas.append((argv, opciones))
        aviso = json.dumps({"ok": True, "salida": str(salida), "error": ""})
        return Proceso(stdout="cargando...\nNEUTRON_RESULTADO " + aviso + "\n")

    resultado = audio_local.generar_musica("ambient", salida, correr=falso)

    assert resultado["ok"] is True
    assert resultado["salida"] == str(salida)
    _, opciones = llamadas[0]
    assert opciones["env"]["HF_HUB_OFFLINE"] == "1"
    assert opciones["env"]["ACESTEP_CHECKPOINTS_DIR"] == str(instalado / "checkpoints")
    assert opciones["cwd"] == str(instalado)
    assert opciones["timeout"] == 1200


def test_generar_musica_si_el_runner_falla_lo_dice(instalado, tmp_path):
    def falso(argv, **opciones):
        return Proceso(returncode=1, stderr='NEUTRON_RESULTADO {"ok": false, "salida": "", "error": "sin VRAM"}')

    resultado = audio_local.generar_musica("ambient", tmp_path / "m.wav", correr=falso)

    assert resultado["ok"] is False
    assert resultado["error"] == "sin VRAM"


# --- argv_mezclar -----------------------------------------------------------------------------


@pytest.fixture
def medios(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"audio")
    return video, audio


def test_argv_mezclar_es_el_comando_fijo(medios, tmp_path):
    video, audio = medios
    argv = audio_local.argv_mezclar(video, audio, tmp_path / "final.mp4")

    assert Path(argv[0]).stem == "ffmpeg" and argv[1:4] == ["-y", "-i", str(video)]
    assert argv[4:6] == ["-i", str(audio)]
    juntos = " ".join(argv)
    assert " ".join(argv[6:12]) == "-map 0:v -map 1:a -c:v copy"
    assert "-shortest" in argv
    assert "afade=t=in:d=0.5" in juntos
    assert "afade=t=out" not in juntos          # sin la duración del video no se puede
    assert argv[-1] == str(tmp_path / "final.mp4")


def test_argv_mezclar_con_duracion_pone_el_fundido_de_salida(medios, tmp_path):
    video, audio = medios
    argv = audio_local.argv_mezclar(video, audio, tmp_path / "final.mp4", 0.8, 2.0, duracion_video=10)
    filtro = argv[argv.index("-af") + 1]
    assert filtro == "volume=0.8,afade=t=in:d=0.5,afade=t=out:st=8:d=2"


@pytest.mark.parametrize(
    "cambios",
    [
        {"volumen": 3},
        {"volumen": -0.1},
        {"fundido_s": 11},
        {"salida": "final.avi"},
        {"audio": "a.txt"},
        {"video": "v.gif"},
    ],
)
def test_argv_mezclar_rechaza_lo_invalido(medios, tmp_path, cambios):
    video, audio = medios
    datos = {"video": video, "audio": audio, "salida": tmp_path / "final.mp4"}
    datos.update(cambios)
    if datos["audio"] == "a.txt":
        (tmp_path / "a.txt").write_text("x", encoding="utf-8")
    if datos["video"] == "v.gif":
        (tmp_path / "v.gif").write_bytes(b"gif")
    with pytest.raises(ValueError):
        audio_local.argv_mezclar(**datos)


# --- abrir / reproductor ----------------------------------------------------------------------


def test_abrir_rechaza_lo_que_no_es_medio(local, tmp_path):
    guion = tmp_path / "tarea.bat"
    guion.write_text("echo hola", encoding="utf-8")
    assert audio_local.abrir(guion)["ok"] is False


def test_abrir_con_vlc_no_espera(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    monkeypatch.setattr(audio_local, "reproductor", lambda: r"C:\VLC\vlc.exe")
    llamadas = []

    def popen_falso(argv, **opciones):
        llamadas.append((argv, opciones))
        return object()

    resultado = audio_local.abrir(video, correr_popen=popen_falso)

    assert resultado == {"ok": True, "con": "vlc"}
    assert llamadas[0][0] == [r"C:\VLC\vlc.exe", str(video)]


def test_abrir_sin_vlc_usa_el_programa_por_defecto(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"video")
    monkeypatch.setattr(audio_local, "reproductor", lambda: None)
    abiertos = []

    resultado = audio_local.abrir(video, abrir_defecto=abiertos.append)

    assert resultado == {"ok": True, "con": "windows"}
    assert abiertos == [str(video)]


def test_reproductor_busca_vlc_en_program_files(monkeypatch, tmp_path):
    monkeypatch.delenv("ProgramFiles", raising=False)
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    monkeypatch.setattr(audio_local.shutil, "which", lambda nombre: None)
    assert audio_local.reproductor() is None

    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    exe = tmp_path / "VideoLAN" / "VLC" / "vlc.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    assert audio_local.reproductor() == str(exe)


# --- el runner --------------------------------------------------------------------------------


def test_el_runner_parsea_sus_argumentos():
    ruta = Path(__file__).parent.parent / "puente" / "paquetes" / "acestep_runner.py"
    especificacion = importlib.util.spec_from_file_location("acestep_runner", ruta)
    modulo = importlib.util.module_from_spec(especificacion)
    especificacion.loader.exec_module(modulo)

    args = modulo.leer_args([
        "--carpeta", "C:\\ace", "--descripcion", "rock", "--duracion", "60",
        "--salida", "m.mp3", "--semilla", "3", "--bpm", "100", "--letra-archivo", "l.txt",
    ])
    assert (args.carpeta, args.descripcion, args.duracion) == ("C:\\ace", "rock", 60)
    assert (args.salida, args.semilla, args.bpm) == ("m.mp3", 3, 100)
    assert args.letra_archivo == "l.txt"

    por_defecto = modulo.leer_args(["--carpeta", "C:\\ace", "--descripcion", "rock", "--salida", "m.wav"])
    assert (por_defecto.duracion, por_defecto.semilla, por_defecto.bpm) == (30, -1, 0)
    assert por_defecto.letra_archivo is None
