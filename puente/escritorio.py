"""NEUTRON como app de escritorio: la misma página del panel, en una ventana nativa.

  .venv\\Scripts\\python.exe -m puente.escritorio             (Neutron-app.bat lo hace solo)
  .venv\\Scripts\\python.exe -m puente.escritorio --revisar   ¿está lo que hace falta?
  .venv\\Scripts\\python.exe -m puente.escritorio --probar    ¿el panel sirve de verdad?

Arranca lo mismo que `puente.arranque` (git, Claude Code, memorias, OpenCode y el
panel), pero en vez de abrir el navegador abre una ventana con pywebview (Edge
WebView2 en Windows). El servidor va en un hilo y se apaga al cerrar la ventana.

Si la ventana nativa no está disponible (pywebview sin instalar, WebView2 ausente),
cae al navegador: el panel no se pierde.
"""

import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx
import uvicorn

from . import arranque, asesores_web
from .asesores_web import NavegadorAsesores, PLATAFORMAS
from .config import CONFIG

TITULO = "Neutron"   # 2026-12-06: como en el panel y el logo (antes «NEUTRON» en la barra de título)


def es_panel(html: str) -> bool:
    """¿Esta página es el panel de Neutron? El título pasó de «NEUTRON» a «Neutron» (skill diseno, 2026-11-17): se
    aceptan los dos, para reconocer también un panel de una versión anterior que ya esté abierto."""
    return "<title>Neutron" in html or "NEUTRON" in html
ANCHO, ALTO = 1440, 920
ESPERA_ARRANQUE = 30.0  # segundos que se espera al panel antes de rendirse

# El navegador de asesores vive dentro de la app de escritorio: lo registra abrir_ventana
# (en asesores_web.registrar) y lo leen las rutas /api/asesores_web/*. Fuera de la app es None.

# WebView2 se registra con este GUID; sirve para saber si el runtime está instalado.
_CLAVES_WEBVIEW2 = (
    r"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
    r"SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}",
)


def url(puerto: int) -> str:
    return f"http://127.0.0.1:{puerto}"


def panel_arriba(puerto: int) -> bool:
    """¿Ya hay un Neutron sirviendo ese puerto? (Neutron.bat abierto, u otra ventana).
    Así una segunda ventana se engancha al panel que ya corre en vez de pelearse por el
    puerto."""
    try:
        r = httpx.get(url(puerto), timeout=1.5)
    except httpx.HTTPError:
        return False
    return r.status_code < 500 and es_panel(r.text)


def panel_viejo(puerto: int) -> bool:
    """¿El panel que ya corre es una copia vieja del código?

    La app empaquetada de antes del 2026-10-28 no tiene `/api/asesores_web/estado` (404). En ese
    panel la tarjeta del navegador sale oculta y siguen las ventanas de cmd: es el .exe de las
    11:25 que abrió `Neutron-app.bat` aunque el código ya estaba arreglado. Un 404 aquí es la
    señal: el código de ahora siempre define esa ruta (responde 409 fuera de la app)."""
    try:
        r = httpx.get(url(puerto) + "/api/asesores_web/estado", timeout=1.5)
    except httpx.HTTPError:
        return False
    return r.status_code == 404


def crear_servidor(puerto: int = 0) -> uvicorn.Server:
    return uvicorn.Server(uvicorn.Config("puente.panel:app", host="127.0.0.1", port=puerto,
                                         log_level="warning"))


def arrancar_servidor(servidor: uvicorn.Server) -> threading.Thread:
    """El panel va en un hilo: la ventana nativa necesita el hilo principal."""
    hilo = threading.Thread(target=servidor.run, name="panel", daemon=True)
    hilo.start()
    limite = time.monotonic() + ESPERA_ARRANQUE
    while not servidor.started:
        if not hilo.is_alive() or time.monotonic() > limite:
            raise RuntimeError("el panel no arrancó; mira datos\\arranque.log")
        time.sleep(0.1)
    return hilo


def detener_servidor(servidor: uvicorn.Server, hilo: threading.Thread, espera: float = 5.0) -> None:
    servidor.should_exit = True
    hilo.join(espera)


def perfil_navegador() -> Path:
    """El perfil persistente de los sitios web de asesores: %LOCALAPPDATA%\\Neutron\\navegador.
    Fuera de la USB y de los dos paquetes, para que la sesión de cada sitio sobreviva."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    return Path(base) / "Neutron" / "navegador"


def registrar_navegador_asesores(nav: NavegadorAsesores | None) -> None:
    asesores_web.registrar(nav)


def navegador_asesores() -> NavegadorAsesores | None:
    """El navegador de asesores, o None si el panel no corre dentro de la app de escritorio."""
    return asesores_web.registrado()


def webview2() -> bool:
    """¿Está el runtime de WebView2? Viene con Windows 11 y con Windows 10 actualizado;
    si falta, se instala el «Evergreen Runtime» de Microsoft."""
    if sys.platform != "win32":
        return True  # Linux y macOS usan su propio motor
    import winreg
    for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for clave in _CLAVES_WEBVIEW2:
            try:
                with winreg.OpenKey(raiz, clave) as k:
                    if winreg.QueryValueEx(k, "pv")[0]:
                        return True
            except OSError:
                continue
    return False


def abrir_ventana(direccion: str, al_iniciar=None) -> bool:
    """Ventana nativa con el panel. False si no se pudo (sin pywebview o sin WebView2).

    Con `al_iniciar(ventana)` la ventana nace con la pantalla de carga (puente/carga.py) y esa función, que corre en
    otro hilo apenas la ventana existe, arranca Neutron y la lleva al panel con `ventana.load_url`."""
    try:
        import webview
    except ImportError:
        print("  pywebview no está instalado: corre scripts\\setup.ps1. Se abre en el navegador.")
        registrar_navegador_asesores(None)
        return False
    try:
        if al_iniciar:
            from . import carga
            principal = webview.create_window(TITULO, html=carga.pagina(), width=ANCHO, height=ALTO,
                                              min_size=(980, 620), background_color="#13151a")
        else:
            principal = webview.create_window(TITULO, direccion, width=ANCHO, height=ALTO, min_size=(980, 620),
                                              background_color="#0d1117")
        # El Navegador de asesores: una ventana con pestañas, hija de la principal (puente/pestanas.py).
        from .pestanas import PestanasAsesores
        registrar_navegador_asesores(NavegadorAsesores(PestanasAsesores(
            lambda: principal.native, PLATAFORMAS,
            cerrar_tras_min=(CONFIG.get("asesores_web") or {}).get("cerrar_tras_min"))))
        # Perfil persistente (no private_mode): así la sesión de cada asesor web sobrevive
        # entre arranques, en %LOCALAPPDATA%\\Neutron\\navegador.
        webview.start(al_iniciar, (principal,) if al_iniciar else None,
                      private_mode=False, storage_path=str(perfil_navegador()))
        return True
    except Exception as e:  # WebView2 ausente, driver raro: mejor el navegador que nada
        print(f"  No se pudo abrir la ventana nativa ({e}). Se abre en el navegador.")
        registrar_navegador_asesores(None)
        return False


def en_navegador(direccion: str, hilo: threading.Thread | None) -> None:
    """Sin ventana nativa: el panel en el navegador, hasta Ctrl+C o hasta que se caiga."""
    webbrowser.open(direccion)
    print(f"\n  NEUTRON en {direccion}\n  Para apagar: Ctrl+C.\n")
    while hilo is not None and hilo.is_alive():
        hilo.join(0.5)


def probar() -> int:
    """Arranca el panel en un puerto libre, pide la página y lo apaga. Comprueba que esta
    copia (empaquetada o no) sirve el panel de verdad. 0 = bien."""
    servidor = crear_servidor(0)
    hilo = arrancar_servidor(servidor)
    try:
        puerto = servidor.servers[0].sockets[0].getsockname()[1]
        r = httpx.get(url(puerto), timeout=10)
        bien = r.status_code == 200 and es_panel(r.text)
        print(f"  Panel: {'OK' if bien else 'FALLA'} en {url(puerto)} ({r.status_code}, {len(r.content)} bytes)")
        # Las rutas de puente/rutas/ (el .exe no las veía: tablero #2).
        s = httpx.get(url(puerto) + "/simple", timeout=10)
        print(f"  Modo simple: {'OK' if s.status_code == 200 else 'FALLA'} ({s.status_code})")
        return 0 if bien and s.status_code == 200 else 1
    finally:
        detener_servidor(servidor, hilo)


def revisar() -> int:
    """Lo que hace falta para la ventana nativa, sin abrirla. 0 = todo listo."""
    import importlib.metadata
    import importlib.util

    if importlib.util.find_spec("webview") is None:
        print("  pywebview: FALTA (corre scripts\\setup.ps1)")
        listo = False
    else:
        try:
            version = importlib.metadata.version("pywebview")
        except importlib.metadata.PackageNotFoundError:
            version = "instalado"
        print(f"  pywebview: {version}")
        listo = True
    hay = webview2()
    print(f"  WebView2: {'sí' if hay else 'FALTA (instala el runtime Evergreen de Microsoft)'}")
    print(f"  Panel:    {url(CONFIG['panel']['puerto'])}")
    return 0 if listo and hay else 1


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if "--probar" in argv:
        raise SystemExit(probar())
    if "--revisar" in argv:
        raise SystemExit(revisar())

    puerto = CONFIG["panel"]["puerto"]
    direccion = url(puerto)
    if panel_arriba(puerto):
        print(f"  Ya hay un NEUTRON en {direccion}: se abre ese panel.")
        if panel_viejo(puerto):
            print("  OJO: ese panel es una copia vieja (app\\Neutron.exe sin los arreglos de hoy):")
            print("  sale sin el botón del navegador de asesores y con ventanas de cmd.")
            print("  Ciérralo y vuelve a abrir Neutron-app.bat para usar el código.")
        if not abrir_ventana(direccion):
            webbrowser.open(direccion)
        return

    estado: dict = {"terminado": threading.Event()}

    def arrancar() -> threading.Thread:
        """Lo de siempre: preparar (OneDrive, skills, memorias, OpenCode) y el panel en su hilo."""
        puerto_listo = arranque.preparar(avance=estado.get("avance"))
        estado["servidor"] = crear_servidor(puerto_listo)
        estado["hilo"] = arrancar_servidor(estado["servidor"])
        print(f"\n  NEUTRON (app) en {direccion}\n  Cierra la ventana para apagarlo.\n")
        return estado["hilo"]

    def con_pantalla_de_carga(ventana) -> None:
        """Corre en otro hilo mientras la ventana muestra la carga; al final la lleva al panel."""
        from . import carga
        eventos = getattr(ventana, "events", None)
        if eventos is not None:
            eventos.loaded.wait(10)  # que la página de carga exista antes de mover su barra

        def avance(clave: str) -> None:
            texto, pct = carga.PASOS.get(clave, (clave, 50))
            ventana.evaluate_js(carga.js_avance(texto + "…", pct))
        estado["avance"] = avance
        try:
            arrancar()
            avance("panel")
            ventana.load_url(direccion)
        except Exception as e:  # noqa: BLE001 — que se vea en la ventana, no una ventana muda
            print("  Neutron no pudo arrancar:", e)
            try:
                ventana.evaluate_js(carga.js_error(f"Neutron no pudo arrancar: {e}. Mira datos\\app.log."))
            except Exception:  # noqa: BLE001 — la ventana ya se cerró
                pass
        finally:
            estado["terminado"].set()

    try:
        if not abrir_ventana(direccion, con_pantalla_de_carga):
            # Sin ventana nativa: la pantalla de carga no se pudo mostrar; el arranque de siempre y el navegador.
            en_navegador(direccion, estado.get("hilo") or arrancar())
    finally:
        if "avance" in estado:  # se cerró la ventana mientras cargaba: que termine lo que estaba encendiendo
            estado["terminado"].wait(120)
        if estado.get("servidor"):
            detener_servidor(estado["servidor"], estado["hilo"])
        try:  # 2026-11-18: que cerrar la ventana no deje OpenCode y el broker corriendo por debajo
            for linea in arranque.apagar_servicios():
                print("  Al cerrar:", linea)
        except Exception as e:
            print("  No se pudieron apagar OpenCode y el broker:", e)
        try:  # 2026-11-07: al cerrar, las memorias, el tablero, las llaves y el historial quedan en OneDrive
            from . import nube
            for linea in nube.sincronizar(al_cerrar=True):
                print("  OneDrive:", linea)
        except Exception as e:
            print("  No se pudieron dejar las memorias en OneDrive:", e)
        print("  NEUTRON se apagó.")


if __name__ == "__main__":
    main()
