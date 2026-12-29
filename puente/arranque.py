"""Lo que hace Neutron.bat: conectar con Claude Code, levantar OpenCode (y
vigilarlo), abrir el panel en el navegador y servirlo hasta que se cierre la ventana.

`puente.escritorio` (Neutron-app.bat) reutiliza preparar() y sirve el mismo panel en
una ventana nativa en vez de en el navegador."""

import logging
import threading
import time
import webbrowser

import uvicorn

from . import catalogo, doctor, instalar, memoria, opencode
from .config import CONFIG, DATOS

logging.basicConfig(filename=DATOS / "arranque.log", level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(message)s")
for _ruidoso in ("httpx", "httpcore"):  # cada petición en INFO llenó arranque.log (12 MB, 118 mil renglones)
    logging.getLogger(_ruidoso).setLevel(logging.WARNING)


_parar = threading.Event()  # la app se está cerrando: el vigilante no debe relanzar lo que se acaba de apagar


def vigilar_opencode() -> None:
    """Si OpenCode se cae (o no alcanzó a arrancar), lo levanta de nuevo. Si sigue
    fallando, espera cada vez más (hasta 10 min) para no relanzarlo en bucle."""
    espera = 30
    while not _parar.wait(espera):
        if opencode.disponible() or not opencode.ejecutable():
            espera = 30
            continue
        logging.warning("OpenCode no responde: se relanza")
        if opencode.iniciar_servidor():
            print("  OpenCode no respondía: relanzado, ya responde.")
            espera = 30
        else:
            espera = min(espera * 2, 600)
            print(f"  OpenCode sigue sin responder: {opencode.diagnostico()['motivo']}. Reintento en {espera} s.")


def apagar_servicios() -> list[str]:
    """Al cerrar la app (2026-11-18): OpenCode serve y el broker se apagan si ninguna tarea está en curso. Se lanzan
    desprendidos para que el MCP de Claude Code los use sin la app; si los necesita, laboratorio.delegar_inicio los
    vuelve a levantar solo (opencode.iniciar_servidor → broker.asegurar). Con una tarea en curso quedan encendidos:
    cortarlos la mataría. Devuelve qué pasó, para imprimirlo."""
    from . import broker, registro
    _parar.set()
    try:
        en_curso = [f[0] for f in registro.conectar().execute("SELECT id FROM tareas WHERE estado='en_curso'")]
    except Exception as e:  # noqa: BLE001 — sin saberlo, mejor no cortar nada
        return [f"no se apagó OpenCode ni el broker: no pude leer las tareas ({e})"]
    if en_curso:
        return [f"OpenCode y el broker siguen encendidos: tarea {', '.join(map(str, en_curso))} en curso"]
    hecho = [n for n, apagar in (("OpenCode", opencode.apagar), ("broker", broker.apagar)) if apagar()]
    return [f"apagados: {', '.join(hecho)}"] if hecho else []


def preparar(avance=None) -> int:
    """Deja todo listo antes de servir el panel: git, Claude Code, memorias, OpenCode y
    su vigilante. Devuelve el puerto del panel. `avance(clave)` se llama al empezar cada paso (la pantalla de carga
    de la app mueve su barra con eso, puente/carga.py) y cada paso deja en el registro cuánto tardó."""
    puerto = CONFIG["panel"]["puerto"]
    paso = _medidor(avance)
    paso("version")
    try:  # anota con qué commit arranca la app para avisar si se queda corriendo código viejo (2026-11-06)
        from puente import version as version_mod
        version_mod.anotar_app()
    except Exception as e:
        logging.exception("anotar la versión de la app")
        print("  No se pudo anotar la versión de la app:", e)
    # Nada de esto puede tumbar el arranque (2026-11-05: un worktree de la copia de otro equipo hizo fallar
    # git y la app se cerraba sin abrir): lo que falle se dice y se sigue.
    paso("onedrive")
    try:  # 2026-11-07: memorias, tablero, llaves e historial desde OneDrive (antes que todo lo que los usa)
        from puente import nube
        for linea in nube.sincronizar():
            print("  OneDrive:", linea)
    except Exception as e:
        logging.exception("memorias en OneDrive")
        print("  No se pudieron traer las memorias de OneDrive:", e)
    paso("proyectos")
    try:  # la carpeta llegó de otro equipo o con otra letra: cada proyecto a su carpeta de aquí
        for linea in catalogo.reconectar():
            print("  Proyectos:", linea)
    except Exception as e:
        logging.exception("reconectar proyectos")
        print("  No se pudieron reconectar los proyectos:", e)
    paso("git")
    try:  # carpeta que llegó de otro equipo: su dueño es otro usuario y git se niega a trabajar
        for carpeta in doctor.confiar_carpetas():
            print(f"  Git: la carpeta venía de otro equipo; ahora confía en {carpeta}")
        reparados = doctor.reparar_worktrees()  # la USB llegó con otra letra
        if reparados:
            print(f"  Git: worktrees reconectados a su nueva ruta: {', '.join(reparados)}")
    except Exception as e:
        logging.exception("revisar git al arrancar")
        print("  No se pudo revisar git al arrancar:", e)
    paso("conectar")
    print("  Conectando con Claude Code…")
    for linea in instalar.todo():  # en este proceso: también en el .exe, que no trae intérprete
        print(" ", linea)
    paso("memorias")
    try:  # las memorias de Claude que vienen del otro equipo (y las de aquí, a la copia que viaja)
        for linea in memoria.sincronizar():
            print("  Memorias:", linea)
    except OSError as e:
        print("  No se pudieron sincronizar las memorias:", e)
    paso("opencode")
    if not opencode.ejecutable():
        print("  OpenCode no está instalado: corre scripts\\setup.ps1 (necesita Node.js).")
    else:
        print("  OpenCode serve… (la primera vez puede tardar un minuto)")
        print("  OpenCode serve:", f"responde en {opencode.url()}" if opencode.iniciar_servidor() else
              f"NO responde ({opencode.diagnostico()['motivo']}); lo reintento solo")
    threading.Thread(target=vigilar_opencode, daemon=True).start()
    paso("")
    return puerto


def _medidor(avance=None):
    """Una función paso(clave): anota cuánto tardó el paso anterior y avisa del nuevo. Un aviso que falla (la ventana
    se cerró) nunca tumba el arranque."""
    estado = {"clave": "", "desde": time.monotonic()}

    def paso(clave: str) -> None:
        ahora = time.monotonic()
        if estado["clave"]:
            print(f"  Arranque: «{estado['clave']}» tardó {ahora - estado['desde']:.1f} s")
        estado.update(clave=clave, desde=ahora)
        if clave and avance:
            try:
                avance(clave)
            except Exception:  # noqa: BLE001
                logging.exception("avisar el avance del arranque")
    return paso


def servir(puerto: int) -> None:
    """El panel en el hilo principal, hasta que se cierre (Ctrl+C)."""
    uvicorn.run("puente.panel:app", host="127.0.0.1", port=puerto, log_level="warning")


def main() -> None:
    puerto = preparar()
    url = f"http://127.0.0.1:{puerto}"
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    print(f"\n  NEUTRON en {url}\n  Deja esta ventana abierta. Para apagar: Ctrl+C o cerrar la ventana.\n")
    servir(puerto)


if __name__ == "__main__":
    main()
