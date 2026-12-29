"""La app de escritorio: el panel en un hilo, la ventana nativa encima y la vuelta al
navegador cuando no hay WebView2. No se abre ninguna ventana de verdad."""

import socket

from puente import escritorio


def puerto_libre() -> int:
    """Un puerto que nadie está usando ahora mismo."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_url_y_panel_arriba_sin_servidor():
    puerto = puerto_libre()
    assert escritorio.url(puerto) == f"http://127.0.0.1:{puerto}"
    assert not escritorio.panel_arriba(puerto)


def test_el_panel_arranca_en_un_hilo_y_se_detiene():
    """La ventana nativa necesita el hilo principal: el panel va aparte y debe apagarse
    al cerrarla."""
    puerto = puerto_libre()
    servidor = escritorio.crear_servidor(puerto)
    hilo = escritorio.arrancar_servidor(servidor)
    try:
        assert hilo.daemon
        assert escritorio.panel_arriba(puerto)
    finally:
        escritorio.detener_servidor(servidor, hilo)
    assert not hilo.is_alive()
    assert not escritorio.panel_arriba(puerto)


def test_si_ya_hay_panel_no_arranca_otro(monkeypatch):
    """Con Neutron.bat abierto, la app se engancha al panel que ya corre: no pelea por
    el puerto ni lo apaga al cerrar la ventana."""
    llamadas = []
    monkeypatch.setattr(escritorio, "panel_arriba", lambda puerto: True)
    monkeypatch.setattr(escritorio, "abrir_ventana", lambda direccion: True)
    monkeypatch.setattr(escritorio.arranque, "preparar", lambda: llamadas.append("preparar"))

    escritorio.main([])

    assert llamadas == []


def test_sin_ventana_nativa_abre_el_navegador(monkeypatch):
    abiertos = []
    monkeypatch.setattr(escritorio.webbrowser, "open", abiertos.append)

    escritorio.en_navegador("http://127.0.0.1:8757", None)

    assert abiertos == ["http://127.0.0.1:8757"]


def test_webview2_responde_si_o_no():
    assert isinstance(escritorio.webview2(), bool)


def test_revisar_no_abre_ventana(capsys, monkeypatch):
    monkeypatch.setattr(escritorio, "webview2", lambda: True)

    assert escritorio.revisar() == 0
    assert "pywebview" in capsys.readouterr().out


def test_probar_sirve_el_panel_de_verdad(capsys):
    """La comprobación de la copia empaquetada: arranca, pide la página y apaga."""
    assert escritorio.probar() == 0
    assert "Panel: OK" in capsys.readouterr().out


def test_el_doctor_avisa_si_falta_la_ventana(monkeypatch):
    """Sin pywebview se puede seguir usando Neutron en el navegador: aviso, no error."""
    from puente import doctor

    real = doctor.metadata.version

    def version(paquete):
        if paquete == "pywebview":
            raise doctor.metadata.PackageNotFoundError(paquete)
        return real(paquete)

    monkeypatch.setattr(doctor.metadata, "version", version)
    filas = {f["nombre"]: f for f in doctor.python()}

    assert filas["Ventana de app"]["estado"] == "aviso"
    assert "pywebview" in filas["Ventana de app"]["detalle"]


def test_la_raiz_empaquetada_es_la_del_exe(monkeypatch):
    from puente import config

    monkeypatch.setattr(config.sys, "frozen", True, raising=False)
    assert config.raiz(r"D:\Apps\Neutron\Neutron.exe") == config.Path(r"D:\Apps\Neutron").resolve()
    assert config.raiz(r"D:\Apps\Neutron\Neutron.exe").name == "Neutron"
    assert config.raiz() == config.Path(config.sys.executable).resolve().parent


def test_python_de_scripts(monkeypatch, tmp_path):
    """El .exe no es intérprete: usa el .venv de la carpeta y, si no está, no corre scripts."""
    from puente import config

    assert config.python_scripts() == config.sys.executable

    monkeypatch.setattr(config.sys, "frozen", True, raising=False)
    monkeypatch.setattr(config, "RAIZ", tmp_path)
    assert config.python_scripts() is None

    exe = tmp_path / ".venv" / "Scripts" / "python.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("", encoding="utf-8")
    assert config.python_scripts() == str(exe)


def test_doctor_conecta_claude_sin_python(monkeypatch, tmp_path):
    """En la app empaquetada sin .venv, «Reinstalar la conexión» corre en el mismo proceso (2026-10-28):
    antes decía «usa Neutron.bat» porque necesitaba un Python para el script."""
    from puente import config, doctor, instalar

    monkeypatch.setattr(config.sys, "frozen", True, raising=False)
    monkeypatch.setattr(config, "RAIZ", tmp_path)  # sin setup.ps1: «setup» no debe correr nada de verdad
    monkeypatch.setattr(doctor, "RAIZ", tmp_path)
    monkeypatch.setattr(instalar, "todo", lambda: ["MCP orq-puente: registrado"])
    assert "MCP orq-puente: registrado" in doctor.arreglar("instalar_claude")
    assert "Neutron.bat" in doctor.arreglar("setup")


def test_el_exe_del_uso_diario_usa_la_carpeta_de_arriba(monkeypatch, tmp_path):
    """<carpeta>/app/Neutron.exe usa los datos y proyectos de <carpeta> (2026-10-28): así el dueño
    corre Neutron sin .venv. Repartido (config al lado del .exe), la carpeta es la del .exe."""
    from puente import config

    monkeypatch.setattr(config.sys, "frozen", True, raising=False)
    (tmp_path / "config").mkdir()
    (tmp_path / "app").mkdir()
    assert config.raiz(tmp_path / "app" / "Neutron.exe") == tmp_path.resolve()
    (tmp_path / "app" / "config").mkdir()  # repartido: config junto al .exe
    assert config.raiz(tmp_path / "app" / "Neutron.exe") == (tmp_path / "app").resolve()


def test_las_piezas_aparte_se_lanzan_sin_python_cuando_esta_empaquetado(monkeypatch, tmp_path):
    from puente import config, instalar

    assert config.comando_neutron("broker")[-2:] == ["-m", "puente.broker"]
    assert instalar.comando_mcp()[-1].endswith("servidor_mcp.py")
    monkeypatch.setattr(config.sys, "frozen", True, raising=False)
    monkeypatch.setattr(config.sys, "executable", str(tmp_path / "app" / "Neutron.exe"))
    assert config.comando_neutron("broker") == [str((tmp_path / "app" / "neutron-mcp.exe").resolve()), "--broker"]
    assert instalar.comando_mcp() == [str((tmp_path / "app" / "neutron-mcp.exe").resolve())]


def test_instalar_registra_el_mcp_que_corresponde(monkeypatch, tmp_path):
    """El .exe registra neutron-mcp.exe en Claude Code y en OpenCode; el código, el Python del .venv."""
    import json
    from puente import instalar

    monkeypatch.setattr(instalar, "CONFIG_CLAUDE", tmp_path / ".claude.json")
    monkeypatch.setattr(instalar, "CONFIG_OPENCODE", tmp_path / "opencode" / "opencode.json")
    monkeypatch.setattr(instalar.time, "sleep", lambda s: None)
    monkeypatch.setattr(instalar, "comando_mcp", lambda: [r"D:\N\app\neutron-mcp.exe"])
    assert "registrado" in instalar.registrar_mcp() and "al día" in instalar.registrar_mcp()
    mcp = json.loads((tmp_path / ".claude.json").read_text(encoding="utf-8"))["mcpServers"]["orq-puente"]
    assert mcp["command"] == r"D:\N\app\neutron-mcp.exe" and mcp["args"] == []
    instalar.registrar_en_opencode()
    oc = json.loads((tmp_path / "opencode" / "opencode.json").read_text(encoding="utf-8"))["mcp"]["neutron"]
    assert oc["command"] == [r"D:\N\app\neutron-mcp.exe"] and oc["environment"] == {"NEUTRON_CLIENTE": "opencode", "NEUTRON_PERFIL": "corto"}

def test_panel_viejo_por_la_ruta_que_falta(monkeypatch):
    """El .exe de antes del 2026-10-28 no tiene /api/asesores_web/estado: 404 = copia vieja
    (por eso el panel sal?a sin el bot?n del navegador y segu?an las ventanas de cmd)."""
    class R:
        status_code = 404

    monkeypatch.setattr(escritorio.httpx, "get", lambda *a, **k: R())
    assert escritorio.panel_viejo(8757)


def test_panel_al_dia_no_es_viejo(monkeypatch):
    class R:
        status_code = 200

    monkeypatch.setattr(escritorio.httpx, "get", lambda *a, **k: R())
    assert not escritorio.panel_viejo(8757)


def test_si_el_panel_viejo_avisa(monkeypatch, capsys):
    """Al engancharse a una copia vieja lo dice: si no, el due?o ve el panel roto sin saber por qu?."""
    monkeypatch.setattr(escritorio, "panel_arriba", lambda puerto: True)
    monkeypatch.setattr(escritorio, "panel_viejo", lambda puerto: True)
    monkeypatch.setattr(escritorio, "abrir_ventana", lambda direccion: True)

    escritorio.main([])

    salida = capsys.readouterr().out
    assert "copia vieja" in salida
    assert "Neutron-app.bat" in salida


# ── La pantalla de carga (2026-12-28): la ventana aparece primero y el arranque va por detrás ──

class _VentanaFalsa:
    def __init__(self):
        self.js, self.urls = [], []

    def evaluate_js(self, codigo):
        self.js.append(codigo)

    def load_url(self, direccion):
        self.urls.append(direccion)


def _arranque_falso(monkeypatch, preparar):
    detenidos = []
    monkeypatch.setattr(escritorio, "panel_arriba", lambda puerto: False)
    monkeypatch.setattr(escritorio.arranque, "preparar", preparar)
    monkeypatch.setattr(escritorio, "crear_servidor", lambda puerto: "servidor")
    monkeypatch.setattr(escritorio, "arrancar_servidor", lambda servidor: "hilo")
    monkeypatch.setattr(escritorio, "detener_servidor", lambda s, h: detenidos.append(s))
    monkeypatch.setattr(escritorio.arranque, "apagar_servicios", lambda: [])
    from puente import nube
    monkeypatch.setattr(nube, "sincronizar", lambda **k: [])
    ventana = _VentanaFalsa()
    monkeypatch.setattr(escritorio, "abrir_ventana", lambda direccion, al_iniciar=None: al_iniciar(ventana) or True)
    return ventana, detenidos


def test_la_ventana_carga_avanza_y_lleva_al_panel(monkeypatch):
    def preparar(avance=None):
        avance("onedrive")
        avance("opencode")
        return 8757
    ventana, detenidos = _arranque_falso(monkeypatch, preparar)

    escritorio.main([])

    assert any("Trayendo tus memorias" in j for j in ventana.js)
    assert any("Encendiendo OpenCode" in j for j in ventana.js)
    assert "Abriendo tu panel" in ventana.js[-1]
    assert ventana.urls == [escritorio.url(escritorio.CONFIG["panel"]["puerto"])]
    assert detenidos == ["servidor"]  # al cerrar la ventana se apaga lo que arrancó


def test_si_el_arranque_falla_se_ve_en_la_ventana(monkeypatch):
    def preparar(avance=None):
        raise RuntimeError("se cayó OneDrive")
    ventana, detenidos = _arranque_falso(monkeypatch, preparar)

    escritorio.main([])

    assert ventana.urls == [] and detenidos == []
    assert "window.fallo" in ventana.js[-1] and "OneDrive" in ventana.js[-1]


def test_pagina_de_carga_con_autor_y_version(tmp_path, monkeypatch):
    from puente import carga
    (tmp_path / "LICENSE").write_text("MIT License\n\nCopyright (c) 2026 Ana <Pruebas>\n", encoding="utf-8")
    (tmp_path / "VERSION.txt").write_text("2026.12.28 abc1234\n", encoding="utf-8")
    monkeypatch.setattr(carga, "RAIZ", tmp_path)
    html = carga.pagina()
    assert "Creado por Ana &lt;Pruebas&gt; · Versión 2026.12.28" in html
    assert "prefers-reduced-motion" in html and "http" not in html.split("<svg")[0].lower().replace("http-equiv", "")
    assert carga.js_avance("x", 150).endswith(", 100)")
    monkeypatch.setattr(carga, "RAIZ", tmp_path / "no-existe")
    assert "Tus ayudantes de IA</footer>" in carga.pagina()  # sin licencia ni versión: el lema


def test_cada_paso_del_arranque_anota_su_tiempo(capsys):
    vistos = []
    paso = escritorio.arranque._medidor(vistos.append)
    paso("onedrive")
    paso("git")
    paso("")
    assert vistos == ["onedrive", "git"]
    salida = capsys.readouterr().out
    assert "«onedrive» tardó" in salida and "«git» tardó" in salida
    roto = escritorio.arranque._medidor(lambda c: 1 / 0)
    roto("onedrive")  # un aviso que falla no tumba el arranque
