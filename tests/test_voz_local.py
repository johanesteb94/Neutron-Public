"""Pruebas de puente/voz_local.py.

Nada de red y nada de piper: las descargas pasan por un httpx.MockTransport y los procesos con un
`correr` falso. paquetes.json vive en tmp_path (LOCALAPPDATA).
"""

import hashlib
import io
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from puente import audio_local, voz_local


@pytest.fixture
def local(monkeypatch, tmp_path):
    """paquetes.json de este equipo, dentro de tmp_path: no toca el del dueño."""
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    return tmp_path / "local" / "Neutron" / "paquetes.json"


@pytest.fixture
def voz_instalada(local, monkeypatch, tmp_path):
    """Una instalación de mentira con piper.exe y las voces, ya apuntada por carpeta()."""
    base = tmp_path / "voz"
    (base / "piper").mkdir(parents=True)
    (base / "piper" / "piper.exe").write_bytes(b"")
    (base / "voces").mkdir()
    for v in voz_local.VOCES:
        onnx, json_ = voz_local._voz_archivos(base, v)
        onnx.write_bytes(b"")
        json_.write_bytes(b"")
    monkeypatch.setattr(voz_local, "carpeta", lambda: base)
    return base


def _disco(libre_gb):
    return SimpleNamespace(total=0, used=0, free=int(libre_gb * 1024 ** 3))


def _cliente(contenido):
    def handler(request):
        return httpx.Response(200, content=contenido)

    return httpx.Client(transport=httpx.MockTransport(handler))


def _escribir_wav(ruta, segundos=1.0):
    """Un .wav mono de 22050 Hz de la duración pedida, escrito con el módulo wave."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(ruta), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"\x00\x00" * int(22050 * segundos))


# --- descargar --------------------------------------------------------------------------------


def test_descargar_huella_correcta_deja_el_archivo(tmp_path):
    contenido = b"hola piper"
    destino = tmp_path / "piper.zip"
    voz_local.descargar(voz_local.PIPER_ZIP[0], hashlib.sha256(contenido).hexdigest(),
                        destino, cliente=_cliente(contenido))
    assert destino.read_bytes() == contenido
    assert not destino.with_name(destino.name + ".part").exists()


def test_descargar_huella_mala_no_deja_nada(tmp_path):
    contenido = b"hola piper"
    destino = tmp_path / "piper.zip"
    with pytest.raises(RuntimeError, match="huella"):
        voz_local.descargar(voz_local.PIPER_ZIP[0], "0" * 64, destino, cliente=_cliente(contenido))
    assert not destino.exists()
    assert not destino.with_name(destino.name + ".part").exists()


def test_descargar_otro_sitio_es_value_error(tmp_path):
    with pytest.raises(ValueError):
        voz_local.descargar("https://ejemplo.com/x.zip", "0" * 64, tmp_path / "x.zip",
                            cliente=_cliente(b""))


# --- extraer_zip ------------------------------------------------------------------------------


def test_extraer_zip_rechaza_miembro_que_sale(tmp_path):
    zip_ruta = tmp_path / "malo.zip"
    with zipfile.ZipFile(zip_ruta, "w") as z:
        z.writestr("../x.txt", "fuera")
    with pytest.raises(ValueError, match="insegura"):
        voz_local.extraer_zip(zip_ruta, tmp_path / "destino")
    assert not (tmp_path / "x.txt").exists()


def test_extraer_zip_descomprime_dentro_de_la_carpeta(tmp_path):
    zip_ruta = tmp_path / "bueno.zip"
    with zipfile.ZipFile(zip_ruta, "w") as z:
        z.writestr("piper/piper.exe", b"exe")
    destino = tmp_path / "destino"
    voz_local.extraer_zip(zip_ruta, destino)
    assert (destino / "piper" / "piper.exe").read_bytes() == b"exe"


# --- instalar / estado ------------------------------------------------------------------------


def test_instalar_con_cliente_falso_queda_instalado(local, monkeypatch, tmp_path):
    monkeypatch.setattr(audio_local.shutil, "disk_usage", lambda ruta: _disco(100))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("piper/piper.exe", b"exe falso")
    zip_bytes = buffer.getvalue()

    onnx = b"modelo onnx falso"
    json_ = b'{"phoneme_type": "espeak"}'

    def handler(request):
        url = str(request.url)
        if url == voz_local.PIPER_ZIP[0]:
            return httpx.Response(200, content=zip_bytes)
        if url.endswith(".onnx.json"):
            return httpx.Response(200, content=json_)
        if url.endswith(".onnx"):
            return httpx.Response(200, content=onnx)
        raise AssertionError(f"url inesperada: {url}")

    cliente = httpx.Client(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(voz_local, "PIPER_ZIP",
                        (voz_local.PIPER_ZIP[0], hashlib.sha256(zip_bytes).hexdigest()))
    for v in voz_local.VOCES:
        monkeypatch.setitem(voz_local.VOCES[v], "onnx",
                            (voz_local.VOCES[v]["onnx"][0], hashlib.sha256(onnx).hexdigest()))
        monkeypatch.setitem(voz_local.VOCES[v], "json",
                            (voz_local.VOCES[v]["json"][0], hashlib.sha256(json_).hexdigest()))

    destino = tmp_path / "voz"
    avisos = []
    resultado = voz_local.instalar(destino, avance=avisos.append, cliente=cliente)

    assert resultado["ok"] is True
    assert resultado["carpeta"] == str(destino)
    assert "descargar piper" in avisos and "descomprimir" in avisos
    assert "voz claude" in avisos and "voz ald" in avisos

    estado = voz_local.estado()
    assert estado["instalado"] is True
    assert estado["voces"] == ["claude", "ald"]
    assert estado["piper"] == str(destino / "piper" / "piper.exe")
    assert voz_local.carpeta() == destino
    assert voz_local.leer_paquetes()["voz"]["voces"] == ["claude", "ald"]


def test_instalar_sin_espacio_no_corre_nada(local, monkeypatch, tmp_path):
    monkeypatch.setattr(audio_local.shutil, "disk_usage", lambda ruta: _disco(0.5))

    def falso(*a, **kw):
        raise AssertionError("no se tenía que correr nada sin espacio")

    resultado = voz_local.instalar(tmp_path / "voz", cliente=falso)
    assert resultado["ok"] is False
    assert "espacio" in resultado["error"]


def test_estado_sin_instalar(local, tmp_path):
    assert voz_local.estado() == {"instalado": False, "carpeta": None, "piper": None, "voces": [],
                                  "kokoro": {"instalado": False}, "qwen": {"instalado": False}, "por_omision": "claude"}


# --- argv_hablar / hablar ---------------------------------------------------------------------


def test_argv_hablar_arma_el_comando_sin_texto(voz_instalada, tmp_path):
    salida = tmp_path / "s.wav"
    argv = voz_local.argv_hablar(salida, voz="claude", velocidad=2.0, silencio_s=0.3)

    assert argv[0] == str(voz_instalada / "piper" / "piper.exe")
    assert argv[1] == "--model"
    assert argv[2] == str(voz_instalada / "voces" / "es_MX-claude-high.onnx")
    assert argv[3] == "--output_file"
    assert argv[4] == str(salida)
    assert argv[argv.index("--length_scale") + 1] == "0.500"
    assert "--sentence_silence" in argv
    # El texto nunca viaja en el argv.
    assert "Hola, soy Neutron." not in argv


def test_argv_hablar_velocidad_fuera_de_rango(voz_instalada, tmp_path):
    with pytest.raises(ValueError):
        voz_local.argv_hablar(tmp_path / "s.wav", velocidad=2.5)


def test_argv_hablar_voz_desconocida(voz_instalada, tmp_path):
    with pytest.raises(ValueError):
        voz_local.argv_hablar(tmp_path / "s.wav", voz="otra")


def test_argv_hablar_sin_instalar(local, tmp_path):
    with pytest.raises(RuntimeError):
        voz_local.argv_hablar(tmp_path / "s.wav")


def test_hablar_corre_con_el_texto_por_stdin(voz_instalada, tmp_path):
    salida = tmp_path / "s.wav"
    llamadas = []

    def falso(argv, **opciones):
        llamadas.append((argv, opciones))
        _escribir_wav(salida)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    resultado = voz_local.hablar("Hola, soy Neutron.", salida, correr=falso)

    assert resultado["ok"] is True
    assert resultado["duracion_s"] > 0
    _, opciones = llamadas[0]
    assert opciones["input"] == "Hola, soy Neutron."
    assert opciones["cwd"] == str(voz_instalada / "piper")
    assert opciones["encoding"] == "utf-8"


def test_hablar_texto_demasiado_largo(voz_instalada, tmp_path):
    resultado = voz_local.hablar("x" * 5001, tmp_path / "s.wav")
    assert resultado["ok"] is False
    assert "5000" in resultado["error"]


# --- narrar -----------------------------------------------------------------------------------


def test_narrar_linea_de_tiempo_y_total(voz_instalada, tmp_path):
    carpeta = tmp_path / "salida"

    def falso(argv, **opciones):
        idx = argv.index("--output_file")
        _escribir_wav(Path(argv[idx + 1]))  # 1 segundo cada trozo
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    trozos = [{"id": "a", "texto": "Hola"}, {"id": "b", "texto": "soy"}, {"id": "c", "texto": "Neutron"}]
    resultado = voz_local.narrar(trozos, carpeta, pausa_s=0.5, correr=falso)

    assert resultado["ok"] is True
    assert [t["inicio"] for t in resultado["trozos"]] == [0.0, 1.5, 3.0]
    assert resultado["total_s"] == 4.0
    assert [t["archivo"] for t in resultado["trozos"]] == [
        str(carpeta / "voz_a.wav"), str(carpeta / "voz_b.wav"), str(carpeta / "voz_c.wav"),
    ]


# --- unir_voz ---------------------------------------------------------------------------------


def test_unir_voz_pone_un_adelay_por_trozo(tmp_path):
    trozos = [
        {"archivo": str(tmp_path / "a.wav"), "inicio": 0.0},
        {"archivo": str(tmp_path / "b.wav"), "inicio": 1.5},
        {"archivo": str(tmp_path / "c.wav"), "inicio": 3.0},
    ]
    argv = voz_local.unir_voz(trozos, tmp_path / "todo.wav")

    filtro = argv[argv.index("-filter_complex") + 1]
    assert "adelay=0:all=1" in filtro
    assert "adelay=1500:all=1" in filtro
    assert "adelay=3000:all=1" in filtro
    assert "amix=inputs=3:normalize=0" in filtro
    assert argv[-1] == str(tmp_path / "todo.wav")


# --- srt --------------------------------------------------------------------------------------


def test_srt_parte_trozo_largo_en_bloques():
    trozos = [{
        "inicio": 0.0,
        "fin": 4.0,
        "texto": "Hola soy Neutron y esta es una narración de prueba para tus videos en español mexicano",
    }]
    texto = voz_local.srt(trozos)
    bloques = texto.split("\n\n")

    assert len(bloques) >= 2
    inicios = []
    for i, bloque in enumerate(bloques, 1):
        lineas = bloque.splitlines()
        assert lineas[0] == str(i)
        assert " --> " in lineas[1]
        inicios.append(lineas[1].split(" --> ")[0])
        contenido = lineas[2:]
        assert 1 <= len(contenido) <= 2
        assert all(len(l) <= 42 for l in contenido)
    assert inicios == sorted(inicios)
    assert all(t.count(":") == 2 and "," in t for t in inicios)


def test_srt_formato_hora_correcto():
    assert voz_local._tiempo(0.0) == "00:00:00,000"
    assert voz_local._tiempo(3661.5) == "01:01:01,500"



def _kokoro_falso(base):
    k = base / "kokoro"
    (k / "venv" / "Scripts").mkdir(parents=True)
    (k / "venv" / "Scripts" / "python.exe").write_bytes(b"")
    (k / "venv" / "bin").mkdir(parents=True)
    (k / "venv" / "bin" / "python").write_bytes(b"")
    (k / "hablar_kokoro.py").write_text("", encoding="utf-8")
    for nombre in voz_local.KOKORO_ARCHIVOS:
        (k / nombre).write_bytes(b"")
    return k


def test_kokoro_instalado_da_sus_voces_y_dora_por_omision(voz_instalada):
    _kokoro_falso(voz_instalada)
    e = voz_local.estado()
    assert {"dora", "alex", "santa"} <= set(e["voces"]) and e["kokoro"]["instalado"] and e["por_omision"] == "dora"


def test_kokoro_arma_su_comando_fijo_sin_el_texto(voz_instalada, tmp_path):
    k = _kokoro_falso(voz_instalada)
    salida = tmp_path / "s.wav"
    argv = voz_local.argv_hablar(salida, "alex", velocidad=1.1)
    assert argv[1] == str(k / "hablar_kokoro.py") and argv[argv.index("--voz") + 1] == "em_alex"
    assert argv[argv.index("--salida") + 1] == str(salida) and "--velocidad" in argv


def test_kokoro_hablar_manda_el_texto_por_stdin_en_su_carpeta(voz_instalada, tmp_path):
    k = _kokoro_falso(voz_instalada)
    vistos = {}

    def correr(argv, **opciones):
        vistos.update(opciones, argv=argv)
        Path(argv[argv.index("--salida") + 1]).write_bytes(b"")
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    r = voz_local.hablar("Hola, soy Neutron.", tmp_path / "v.wav", voz=None, correr=correr)
    assert r["ok"] and vistos["input"] == "Hola, soy Neutron." and vistos["cwd"] == str(k)
    assert "ef_dora" in vistos["argv"]   # sin voz: la de por omisión (Dora)


def test_kokoro_usa_un_python_propio_y_comprueba_onnxruntime(tmp_path, monkeypatch):
    """2026-11-29: con el Python de Anaconda, onnxruntime se caía al importarse (0xC0000005)."""
    from puente import voz_local
    vistos = []

    class R:
        returncode, stdout, stderr = 0, "", ""

    def correr(argv, **kw):
        vistos.append((argv, kw.get("env", {})))
        return R()
    monkeypatch.setattr(voz_local, "_uv", lambda: "uv")
    monkeypatch.setattr(voz_local, "KOKORO_ARCHIVOS", {})
    r = voz_local.instalar_kokoro(tmp_path, correr=correr)
    assert r["ok"]
    venv, _, chequeo = [a for a, _ in vistos]
    assert "--python-preference" in venv and "only-managed" in venv
    assert chequeo[-2:] == ["-c", "import onnxruntime"]
    assert vistos[0][1]["UV_PYTHON_INSTALL_DIR"].startswith(str(tmp_path))


# --- Lola (Qwen3-TTS, 2026-12-07: ganó la prueba a ciegas) ---------------------------------------------------------

def _qwen_falso(base):
    q = base / "qwen3"
    for sub in ("venv/Scripts", "venv/bin", "modelo", "voces"):
        (q / sub).mkdir(parents=True, exist_ok=True)
    (q / "venv" / "Scripts" / "python.exe").write_bytes(b"")
    (q / "venv" / "bin" / "python").write_bytes(b"")
    (q / "hablar_qwen.py").write_text("", encoding="utf-8")
    (q / "modelo" / "config.json").write_text("{}", encoding="utf-8")
    (q / "voces" / "lola.wav").write_bytes(b"")
    (q / "voces" / "lola.txt").write_text("texto", encoding="utf-8")
    return q


def _correr_ok(vistos):
    def correr(argv, **opciones):
        vistos.update(opciones, argv=argv)
        Path(argv[argv.index("--salida") + 1]).write_bytes(b"")
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    return correr


def test_lola_instalada_es_la_voz_por_omision(voz_instalada):
    _kokoro_falso(voz_instalada)
    _qwen_falso(voz_instalada)
    e = voz_local.estado()
    assert "lola" in e["voces"] and e["qwen"]["instalado"] and e["por_omision"] == "lola"


def test_lola_arma_su_comando_con_el_modelo_local_y_la_referencia(voz_instalada, tmp_path):
    q = _qwen_falso(voz_instalada)
    argv = voz_local.argv_hablar(tmp_path / "s.wav", "lola")
    assert argv[1] == str(q / "hablar_qwen.py") and argv[argv.index("--modelo") + 1] == str(q / "modelo")
    assert argv[argv.index("--referencia") + 1] == str(q / "voces" / "lola.wav") and "--velocidad" not in argv


def test_lola_habla_si_la_tarjeta_tiene_memoria(voz_instalada, tmp_path, monkeypatch):
    _kokoro_falso(voz_instalada)
    q = _qwen_falso(voz_instalada)
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: 3.7)
    vistos = {}
    r = voz_local.hablar("Hola.", tmp_path / "v.wav", correr=_correr_ok(vistos))
    assert r["ok"] and r["voz"] == "lola" and vistos["cwd"] == str(q) and vistos["timeout"] == 900
    assert not r.get("aviso")


def test_si_la_tarjeta_esta_ocupada_habla_dora_y_se_dice(voz_instalada, tmp_path, monkeypatch):
    _kokoro_falso(voz_instalada)
    _qwen_falso(voz_instalada)
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: 0.4)
    vistos = {}
    r = voz_local.hablar("Hola.", tmp_path / "v.wav", voz="lola", correr=_correr_ok(vistos))
    assert r["ok"] and r["voz"] == "dora" and "ef_dora" in vistos["argv"]
    assert "Dora" in r["aviso"] and "0.4 GB" in r["aviso"]


def test_sin_tarjeta_tambien_habla_dora(voz_instalada, tmp_path, monkeypatch):
    _kokoro_falso(voz_instalada)
    _qwen_falso(voz_instalada)
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: None)
    r = voz_local.hablar("Hola.", tmp_path / "v.wav", voz="lola", correr=_correr_ok({}))
    assert r["voz"] == "dora" and "sin tarjeta" in r["aviso"]


def test_instalar_lola_sin_tarjeta_no_corre_nada(voz_instalada, monkeypatch):
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: None)
    corridas = []
    r = voz_local.instalar_qwen(correr=lambda *a, **k: corridas.append(a))
    assert not r["ok"] and "NVIDIA" in r["error"] and corridas == []


def test_instalar_lola_pasos_y_certificados_de_windows(voz_instalada, monkeypatch):
    """Tablero #164: uv con los certificados de Windows y la descarga del modelo con truststore."""
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: 3.7)
    monkeypatch.setattr(voz_local, "_uv", lambda: "uv")
    vistos = []

    def correr(argv, **kw):
        vistos.append((argv, kw.get("env", {})))
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    r = voz_local.instalar_qwen(correr=correr)
    q = voz_instalada / "qwen3"
    assert r["ok"] and (q / "hablar_qwen.py").is_file() and (q / "voces" / "lola.wav").is_file()
    assert all(env.get("UV_NATIVE_TLS") == "1" for _, env in vistos)
    torch = next(a for a, _ in vistos if "--index-url" in a)
    assert torch[torch.index("--index-url") + 1] == voz_local.QWEN_INDICE_TORCH
    descarga = next(a for a, _ in vistos if "snapshot_download" in " ".join(a))
    assert "truststore.inject_into_ssl()" in descarga[-1] and voz_local.QWEN_REVISION in descarga[-1]


def test_narrar_con_lola_carga_el_modelo_una_sola_vez(voz_instalada, tmp_path, monkeypatch):
    """Cada carga de Qwen3 son ~20 s: los trozos de un video van en un solo lote."""
    _kokoro_falso(voz_instalada)
    q = _qwen_falso(voz_instalada)
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: 3.7)
    llamadas = []

    def correr(argv, **opciones):
        import json
        llamadas.append(argv)
        for pedido in json.loads(opciones["input"]):
            _escribir_wav(Path(pedido["salida"]), 1.0)
        return type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    trozos = [{"id": "a", "texto": "Uno."}, {"id": "b", "texto": "Dos."}, {"id": "c", "texto": "Tres."}]
    r = voz_local.narrar(trozos, tmp_path / "voz", pausa_s=0.5, correr=correr)
    assert r["ok"] and len(llamadas) == 1 and "--lote" in llamadas[0]
    assert [t["inicio"] for t in r["trozos"]] == [0.0, 1.5, 3.0]
    assert (q / "hablar_qwen.py").read_text(encoding="utf-8") == voz_local.SCRIPT_QWEN   # el script, al día


# --- Narrador (Qwen3 imitando a Kokoro Santa + tratamiento de ffmpeg, 2026-12-13) ----------------------------------

def _narrador_falso(base):
    q = _qwen_falso(base)
    (q / "voces" / "narrador.wav").write_bytes(b"")
    (q / "voces" / "narrador.txt").write_text("texto", encoding="utf-8")
    return q


def _correr_con_ffmpeg(llamadas):
    """Escribe el .wav que pide cada programa: la voz (--salida / lote) o ffmpeg (el último argumento)."""
    import json

    def correr(argv, **opciones):
        llamadas.append((argv, opciones))
        if "-af" in argv:
            _escribir_wav(Path(argv[-1]), 1.0)
        elif "--lote" in argv:
            for pedido in json.loads(opciones["input"]):
                _escribir_wav(Path(pedido["salida"]), 1.0)
        else:
            _escribir_wav(Path(argv[argv.index("--salida") + 1]), 1.0)
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    return correr


def test_narrador_aparece_en_las_voces(voz_instalada):
    assert "narrador" in voz_local.todas_las_voces()
    _kokoro_falso(voz_instalada)
    _qwen_falso(voz_instalada)
    assert "narrador" not in voz_local.estado()["voces"]   # sin su voz de referencia no se ofrece
    _narrador_falso(voz_instalada)
    assert {"lola", "narrador"} <= set(voz_local.estado()["voces"])


def test_narrador_imita_su_referencia_y_pasa_por_el_tratamiento(voz_instalada, tmp_path, monkeypatch):
    _kokoro_falso(voz_instalada)
    q = _narrador_falso(voz_instalada)
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: 3.7)
    llamadas = []
    salida = tmp_path / "v.wav"
    texto = "Hubo una vez una noche... tan larga que parecía no tener fin."
    r = voz_local.hablar(texto, salida, voz="narrador", correr=_correr_con_ffmpeg(llamadas))
    assert r["ok"] and r["voz"] == "narrador" and not r.get("aviso")
    (qwen, op_qwen), (ffmpeg, _) = llamadas
    assert qwen[qwen.index("--referencia") + 1] == str(q / "voces" / "narrador.wav")
    assert qwen[qwen.index("--referencia-texto") + 1] == str(q / "voces" / "narrador.txt")
    assert op_qwen["input"] == texto and texto not in qwen and texto not in ffmpeg   # entero, y nunca en el argv
    crudo = Path(qwen[qwen.index("--salida") + 1])
    assert crudo != salida and ffmpeg[ffmpeg.index("-i") + 1] == str(crudo)
    assert ffmpeg[ffmpeg.index("-af") + 1] == voz_local.FILTRO_NARRADOR
    assert ffmpeg[ffmpeg.index("-ac") + 1] == "2" and ffmpeg[ffmpeg.index("-ar") + 1] == "48000"
    assert ffmpeg[-1] == str(salida.resolve()) and salida.is_file() and not crudo.exists()


def test_narrador_con_la_tarjeta_ocupada_habla_santa_con_el_mismo_tratamiento(voz_instalada, tmp_path, monkeypatch):
    _kokoro_falso(voz_instalada)
    _narrador_falso(voz_instalada)
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: 0.4)
    llamadas = []
    r = voz_local.hablar("Hola.", tmp_path / "v.wav", voz="narrador", correr=_correr_con_ffmpeg(llamadas))
    assert r["ok"] and r["voz"] == "santa" and "Santa" in r["aviso"] and "Narrador" in r["aviso"]
    (kokoro, _), (ffmpeg, _) = llamadas
    assert "em_santa" in kokoro and kokoro[kokoro.index("--velocidad") + 1] == "0.9"
    assert ffmpeg[ffmpeg.index("-af") + 1] == voz_local.FILTRO_NARRADOR


def test_narrador_si_ffmpeg_falla_lo_dice(voz_instalada, tmp_path, monkeypatch):
    _narrador_falso(voz_instalada)
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: 3.7)

    def correr(argv, **opciones):
        if "-af" in argv:
            return SimpleNamespace(returncode=1, stdout="", stderr="filtro roto")
        _escribir_wav(Path(argv[argv.index("--salida") + 1]))
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    r = voz_local.hablar("Hola.", tmp_path / "v.wav", voz="narrador", correr=correr)
    assert not r["ok"] and "filtro roto" in r["error"]


def test_narrar_con_el_narrador_en_lote_y_tratado(voz_instalada, tmp_path, monkeypatch):
    _kokoro_falso(voz_instalada)
    q = _narrador_falso(voz_instalada)
    monkeypatch.setattr(voz_local, "memoria_video_libre_gb", lambda: 3.7)
    llamadas = []
    trozos = [{"id": "a", "texto": "Uno."}, {"id": "b", "texto": "Dos."}]
    r = voz_local.narrar(trozos, tmp_path / "voz", voz="narrador", pausa_s=0.5, correr=_correr_con_ffmpeg(llamadas))
    assert r["ok"] and [t["inicio"] for t in r["trozos"]] == [0.0, 1.5]
    lote = [a for a, _ in llamadas if "--lote" in a]
    assert len(lote) == 1 and lote[0][lote[0].index("--referencia") + 1] == str(q / "voces" / "narrador.wav")
    assert sum("-af" in a for a, _ in llamadas) == 2
    assert all((tmp_path / "voz" / f"voz_{i}.wav").is_file() for i in "ab")
    assert not list((tmp_path / "voz").glob("*.crudo.wav"))


# --- Piper «ald»: su .json es de Piper 1.5 y el piper.exe de 2023 no lo lee (2026-12-13) -----------------------------

def test_ald_usa_una_copia_del_json_sin_diptongos(voz_instalada, tmp_path):
    import json
    onnx, json_ = voz_local._voz_archivos(voz_instalada, "ald")
    original = {"phoneme_id_map": {"a": [14], "ɪ": [30], "aɪ": [161], "oʊ": [165]}, "espeak": {"voice": "es-419"}}
    json_.write_text(json.dumps(original, ensure_ascii=False), encoding="utf-8")
    argv = voz_local.argv_hablar(tmp_path / "s.wav", voz="ald")
    config = Path(argv[argv.index("--config") + 1])
    assert config != json_ and config.name == "es_MX-ald-medium.onnx.compat.json"
    assert json.loads(config.read_text(encoding="utf-8"))["phoneme_id_map"] == {"a": [14], "ɪ": [30]}
    assert json.loads(json_.read_text(encoding="utf-8")) == original   # el original (y su huella) intacto


def test_claude_usa_su_json_tal_cual(voz_instalada, tmp_path):
    _, json_ = voz_local._voz_archivos(voz_instalada, "claude")
    json_.write_text('{"phoneme_id_map": {"a": [14]}}', encoding="utf-8")
    argv = voz_local.argv_hablar(tmp_path / "s.wav", voz="claude")
    assert argv[argv.index("--config") + 1] == str(json_)
