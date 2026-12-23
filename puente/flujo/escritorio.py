"""Nivel 2: probar apps de ESCRITORIO con un teclado y un ratón que no son los del equipo (2026-12-22).

Solo cuando se pide (`probar_flujo(nivel=2)`), y solo si una persona lo preparó antes (`scripts/preparar_escritorio.py`).

El aislamiento (la pregunta del dueño: «que corra fuera del entorno de Windows, con un teclado y un ratón distintos»):
- Una distro WSL2 PROPIA y desechable, `neutron-pruebas` (Ubuntu base mínimo), en <unidad>:\\Neutron-paquetes\\wsl.
  No es la Ubuntu de la persona ni toca su escritorio. Sin Docker: WSL2 ya es la máquina virtual liviana de Windows.
- Dentro, una PANTALLA VIRTUAL (Xvfb :99) con su propio teclado y ratón (XTEST). La app y todo lo que hace la IA
  ocurre ahí: el cursor y el teclado de Windows no se mueven.
- Las manos son el controlador de computador de NVIDIA NOCA (Apache 2.0, commit fijo), SOLO ese controlador: sin su
  agente, sin OpenShell, sin el de navegador ni el de terminal. Escucha en 127.0.0.1 con TLS y un token propio.
- La IA (bonsai) no ve imágenes: lee la app por ACCESIBILIDAD (AT-SPI: botones y campos con su nombre) y elige un
  paso a la vez, igual que en el nivel 1 (mismo motor, mismo validador, mismo juez de código).

Qué apps sirven: las que corren en Linux y exponen accesibilidad (GTK, Qt, Electron, Java Swing con el puente).
Tkinter casi no la expone (se ve como una caja vacía) y las apps solo de Windows (.exe de WinForms/WPF) no corren
ahí: para esas, la opción B del diseño (un escritorio oculto de Windows con UI Automation) queda pendiente.
"""

from __future__ import annotations

import base64
import secrets
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import httpx

from .. import procesos
from ..config import DATOS
from . import _norm, recorrer

DISTRO = "neutron-pruebas"
PUERTO = 18300
NOCA_REPO = "https://github.com/NVIDIA/NOCA.git"
NOCA_COMMIT = "700c2ad"     # el leído el 2026-12-22; cambiarlo es otra revisión
# Por sha COMPLETO: el 2026-12-23 NVIDIA reescribió main y ese commit quedó fuera de toda rama (un clon normal ya
# no lo trae). Pedirlo por sha garantiza el código que se leyó, no el que haya hoy en main.
NOCA_SHA = "700c2ad9887d9e0105ad0759afbccab306764f93"
UBUNTU = "https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/"
CREDENCIALES = DATOS / "flujos" / "escritorio"
SIN_VENTANA = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ROLES = {"text_field": "textbox", "password_field": "textbox", "combobox": "combobox", "checkbox": "checkbox",
         "radio_button": "radio", "button": "button", "link": "link", "menu_item": "menuitem", "tab": "tab",
         "list_item": "option", "tree_item": "option", "spin_button": "spinbutton", "slider": "slider",
         "toggle_button": "switch"}


# ---- La distro ----------------------------------------------------------------------------------------------

def _wsl(*args, usuario: str = "root", entrada: str | None = None, tiempo: int = 120) -> subprocess.CompletedProcess:
    """Corre algo dentro de la distro. La entrada va en BYTES: en modo texto, Windows convierte cada \\n en \\r\\n y
    bash lee «pipefail\\r» (medido al preparar, 2026-12-23)."""
    r = procesos.correr(["wsl", "-d", DISTRO, "-u", usuario, "--", *args],
                        input=entrada.encode("utf-8") if entrada is not None else None, capture_output=True,
                        timeout=tiempo, creationflags=SIN_VENTANA)
    r.stdout = (r.stdout or b"").decode("utf-8", "replace")
    r.stderr = (r.stderr or b"").decode("utf-8", "replace")
    return r


def _distros() -> list[str]:
    """Las distros WSL instaladas (wsl.exe responde en UTF-16)."""
    if not shutil.which("wsl"):
        return []
    try:
        r = procesos.correr(["wsl", "-l", "-q"], capture_output=True, timeout=30, creationflags=SIN_VENTANA)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [d.strip() for d in (r.stdout or b"").decode("utf-16-le", "ignore").replace("\x00", "").splitlines()
            if d.strip()]


def carpeta() -> Path | None:
    """Dónde vive la distro: <unidad>:\\Neutron-paquetes\\wsl (la primera unidad que tenga Neutron-paquetes, sin C:
    si hay otra: la regla del dueño es nada pesado en C:)."""
    from ..ffmpeg import _unidades
    unidades = [u for u in _unidades() if (u / "Neutron-paquetes").is_dir()]
    unidades.sort(key=lambda u: Path(u).drive.upper() == "C:")
    return (unidades[0] / "Neutron-paquetes" / "wsl") if unidades else None


def ruta_linux(ruta) -> str:
    """E:\\a\\b → /mnt/e/a/b (cómo ve la distro una carpeta de Windows)."""
    p = Path(ruta).resolve()
    return f"/mnt/{p.drive[0].lower()}{p.as_posix()[2:]}"


def estado() -> dict:
    e = {"wsl": bool(shutil.which("wsl")), "distro": DISTRO in _distros(), "lista": False,
         "credenciales": (CREDENCIALES / "ca.pem").is_file() and (CREDENCIALES / "token").is_file(),
         "carpeta": str(carpeta() or "")}
    if e["distro"]:
        try:
            e["lista"] = _wsl("test", "-f", "/opt/neutron/LISTO", tiempo=60).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            pass
    return e


def lista() -> bool:
    e = estado()
    return e["lista"] and e["credenciales"]


PLAN = f"""Para probar apps de escritorio sin tocar tu teclado ni tu ratón, Neutron arma una distro WSL propia:

1. Descarga Ubuntu base 24.04 (~30 MB) de cdimage.ubuntu.com y comprueba su sha256 con el SHA256SUMS oficial.
2. La instala como «{DISTRO}» en <unidad>:\\Neutron-paquetes\\wsl (no en C:). Tu Ubuntu de siempre no se toca.
3. Dentro instala con apt: Xvfb (la pantalla virtual), D-Bus, AT-SPI (accesibilidad), Python 3.12 y las fuentes.
   Unos 350-450 MB.
4. Baja el controlador de computador de NVIDIA NOCA en el commit {NOCA_COMMIT} (Apache 2.0) y sus paquetes de
   Python (~60 MB). Solo ese controlador: nada del agente, OpenShell, navegador ni terminal.
5. Crea un usuario sin privilegios, un certificado y un token solo para este equipo (127.0.0.1).

Todo queda en la distro; se borra entera con: wsl --unregister {DISTRO}"""


def _script_preparar() -> str:
    return rf"""set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
echo '» Paquetes del sistema (apt)'
apt-get update -qq
apt-get install -y -qq --no-install-recommends xvfb xauth dbus dbus-x11 at-spi2-core libatk-adaptor \
  python3 python3-venv python3-gi gir1.2-atspi-2.0 gir1.2-gtk-3.0 python3-tk python3-xlib git openssl ca-certificates \
  fonts-dejavu-core procps x11-utils openbox >/dev/null
id neutron >/dev/null 2>&1 || useradd -m -s /bin/bash neutron
mkdir -p /opt/neutron && cd /opt/neutron
echo '» Controlador de computador de NOCA ({NOCA_COMMIT})'
rm -rf noca && git init -q noca && git -C noca remote add origin {NOCA_REPO} \
  && git -C noca fetch -q --depth 1 origin {NOCA_SHA} && git -C noca checkout -q FETCH_HEAD \
  && test "$(git -C noca rev-parse HEAD)" = {NOCA_SHA}
python3 -m venv --system-site-packages venv
./venv/bin/pip install -q --disable-pip-version-check -r noca/controllers/computer_controller/requirements.txt
# pyautogui arrastra python3-xlib 0.15, que instala el mismo módulo Xlib sin XFIXES y tapa al bueno.
./venv/bin/pip install -q --disable-pip-version-check --force-reinstall --no-deps python-xlib==0.33
./venv/bin/python -c 'import Xlib.ext.xfixes'
echo '» Certificado y token (solo 127.0.0.1)'
mkdir -p tls && chmod 700 tls
openssl req -x509 -newkey rsa:3072 -noenc -sha256 -days 3650 -subj /CN=localhost \
  -addext 'subjectAltName=DNS:localhost,IP:127.0.0.1' -keyout tls/key.pem -out tls/cert.pem 2>/dev/null
python3 -c 'import secrets; print(secrets.token_urlsafe(32))' > tls/token
chown -R neutron:neutron /opt/neutron
python3 -c 'import gi; gi.require_version("Atspi","2.0"); from gi.repository import Atspi; print("AT-SPI", Atspi.get_version())'
date -u +%FT%TZ > LISTO
echo '» Listo'
"""


SESION = r"""#!/bin/bash
# La sesión de prueba: pantalla virtual, accesibilidad, el controlador y la app. Lo arranca Neutron; muere con
# `wsl --terminate neutron-pruebas`. Uso: sesion.sh <carpeta de la app> <comando de la app>
set -u
APP_DIR="$1"; shift; APP_CMD="$*"
# WSLg define WAYLAND_DISPLAY (y DISPLAY=:0) en toda distro: con eso GTK y el controlador usaban Wayland y la
# ventana salía en el ESCRITORIO de Windows (medido el 2026-12-23). Todo va a la pantalla virtual :99, por X11.
unset WAYLAND_DISPLAY PULSE_SERVER
export DISPLAY=:99 XDG_SESSION_TYPE=x11 GDK_BACKEND=x11 QT_QPA_PLATFORM=xcb NO_AT_BRIDGE=0 \
  GTK_MODULES=gail:atk-bridge QT_LINUX_ACCESSIBILITY_ALWAYS_ON=1 QT_ACCESSIBILITY=1
rm -f /tmp/neutron-app.salio /tmp/.X99-lock
# Una cookie al azar por sesión: Xvfb solo acepta a quien la tenga (y python-xlib exige ~/.Xauthority).
export XAUTHORITY="$HOME/.Xauthority"
rm -f "$XAUTHORITY"; touch "$XAUTHORITY"; chmod 600 "$XAUTHORITY"
xauth -q -f "$XAUTHORITY" add :99 . "$(mcookie)"
Xvfb :99 -auth "$XAUTHORITY" -screen 0 1280x800x24 -nolisten tcp >/tmp/xvfb.log 2>&1 &
for i in $(seq 1 50); do xdpyinfo >/dev/null 2>&1 && break; sleep 0.1; done
openbox >/tmp/openbox.log 2>&1 &   # EWMH: NOCA necesita saber qué ventana es cuál y cuál tiene el foco
exec dbus-run-session -- bash -c '
  /usr/libexec/at-spi-bus-launcher --launch-immediately >/tmp/atspi.log 2>&1 &
  sleep 1
  cd /opt/neutron/noca/controllers
  NOCA_SERVICE_TLS_CERT_FILE=/opt/neutron/tls/cert.pem NOCA_SERVICE_TLS_KEY_FILE=/opt/neutron/tls/key.pem \
  NOCA_SERVICE_AUTH_TOKEN_FILE=/opt/neutron/tls/token COMPUTER_INTERACTION_HOST=127.0.0.1 \
  COMPUTER_INTERACTION_PORT=""" + str(PUERTO) + r""" /opt/neutron/venv/bin/python -m computer_controller.run_server \
    >/tmp/controlador.log 2>&1 &
  cd "$0"
  # El mismo freno suave de red que la jaula de Windows: proxy a un puerto muerto.
  HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 ALL_PROXY=http://127.0.0.1:9 \
    bash -c "$1" >/tmp/app.log 2>&1; echo $? > /tmp/neutron-app.salio &
  wait
' "$APP_DIR" "$APP_CMD"
"""


def preparar(avisar=print) -> None:
    """Arma la distro (descarga e instala: solo lo corre una persona, con scripts/preparar_escritorio.py)."""
    import hashlib
    import re
    base = carpeta()
    if not shutil.which("wsl"):
        raise RuntimeError("Este Windows no tiene WSL. Se instala con: wsl --install --no-distribution")
    if base is None:
        raise RuntimeError("No encontré la carpeta Neutron-paquetes en ninguna unidad.")
    descargas = base / "descargas"
    descargas.mkdir(parents=True, exist_ok=True)
    if DISTRO not in _distros():
        avisar("» Ubuntu base 24.04: buscando la versión y su sha256 oficial")
        with httpx.Client(timeout=120, follow_redirects=True) as c:
            sumas = c.get(UBUNTU + "SHA256SUMS").raise_for_status().text
            m = re.search(r"^([0-9a-f]{64})\s+\*?(ubuntu-base-24\.04(?:\.\d+)?-base-amd64\.tar\.gz)$", sumas, re.M)
            if not m:
                raise RuntimeError("No encontré la imagen amd64 en el SHA256SUMS de Ubuntu.")
            esperado, nombre = m.groups()
            tar = descargas / nombre
            if not tar.is_file() or hashlib.sha256(tar.read_bytes()).hexdigest() != esperado:
                avisar(f"» Descargando {nombre}")
                with c.stream("GET", UBUNTU + nombre) as r, tar.open("wb") as f:
                    r.raise_for_status()
                    for trozo in r.iter_bytes(1 << 20):
                        f.write(trozo)
        if hashlib.sha256(tar.read_bytes()).hexdigest() != esperado:
            tar.unlink()
            raise RuntimeError("El sha256 de la imagen no coincide con el oficial: no se instala.")
        avisar(f"» Instalando la distro «{DISTRO}» en {base / DISTRO}")
        r = procesos.correr(["wsl", "--import", DISTRO, str(base / DISTRO), str(tar), "--version", "2"],
                            capture_output=True, timeout=600, creationflags=SIN_VENTANA)
        if r.returncode != 0:
            raise RuntimeError("wsl --import falló: " + (r.stderr or b"").decode("utf-16-le", "ignore")[:300])
    avisar("» Dentro de la distro (tarda unos minutos)")
    r = _wsl("bash", "-s", entrada=_script_preparar(), tiempo=1800)
    for linea in (r.stdout or "").splitlines():
        if linea.startswith(("»", "AT-SPI")):
            avisar(linea)
    if r.returncode != 0:
        raise RuntimeError("La preparación dentro de la distro falló:\n" + (r.stderr or r.stdout)[-1500:])
    _wsl("bash", "-c", "cat > /opt/neutron/sesion.sh && chmod 755 /opt/neutron/sesion.sh", entrada=SESION)
    CREDENCIALES.mkdir(parents=True, exist_ok=True)
    (CREDENCIALES / "ca.pem").write_text(_wsl("cat", "/opt/neutron/tls/cert.pem").stdout, encoding="utf-8")
    (CREDENCIALES / "token").write_text(_wsl("cat", "/opt/neutron/tls/token").stdout.strip(), encoding="utf-8")
    avisar("» Lista: probar_flujo(nivel=2) ya puede usarla")


# ---- La sesión de prueba ------------------------------------------------------------------------------------

class Sesion:
    """Enciende la pantalla virtual, el controlador y la app; al salir apaga la distro entera (es solo de pruebas)."""

    def __init__(self, carpeta_app, comando: str):
        if not lista():
            raise ValueError("El nivel 2 no está preparado. " + PLAN.splitlines()[0] + " Lo prepara una persona: "
                             r".venv\Scripts\python.exe scripts\preparar_escritorio.py")
        if not comando.strip():
            raise ValueError("Falta el comando para abrir la app en Linux: «probar_linux» en el perfil del proyecto "
                             "(p. ej. «python3 app.py»).")
        self.carpeta, self.comando, self._p = carpeta_app, comando, None

    def __enter__(self):
        # El script se escribe cada vez: un arreglo de la sesión no obliga a preparar la distro de nuevo.
        _wsl("bash", "-c", "cat > /opt/neutron/sesion.sh && chmod 755 /opt/neutron/sesion.sh", entrada=SESION)
        # WSLg monta /tmp/.X11-unix de SOLO LECTURA (medido el 2026-12-23): Xvfb no puede crear su socket y el teclado
        # y el ratón de NOCA (python-xlib) no se conectan. La distro es solo de pruebas: se quita ese montaje, y con
        # él cualquier camino hacia la pantalla de Windows.
        _wsl("bash", "-c", "umount -l /tmp/.X11-unix 2>/dev/null; mkdir -p /tmp/.X11-unix && chmod 1777 /tmp/.X11-unix "
                           "&& rm -f /tmp/.X99-lock /tmp/.X11-unix/X99", tiempo=60)
        self._p = procesos.lanzar(["wsl", "-d", DISTRO, "-u", "neutron", "--", "/opt/neutron/sesion.sh",
                                   ruta_linux(self.carpeta), self.comando], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=SIN_VENTANA)
        return self

    def __exit__(self, *exc):
        procesos.correr(["wsl", "--terminate", DISTRO], capture_output=True, timeout=60, creationflags=SIN_VENTANA)
        if self._p and self._p.poll() is None:
            self._p.kill()

    def app_salio(self) -> bool:
        return _wsl("test", "-f", "/tmp/neutron-app.salio", tiempo=30).returncode == 0

    def registro(self) -> str:
        return _wsl("bash", "-c", "tail -n 40 /tmp/app.log /tmp/controlador.log 2>/dev/null", tiempo=30).stdout


class ManosEscritorio:
    """Las mismas manos que el nivel 1 (observar, hacer, captura, comprobar), sobre el controlador de NOCA."""

    def __init__(self, base_url: str = f"https://127.0.0.1:{PUERTO}", transporte=None, sesion: Sesion | None = None,
                 espera_s: int = 60):
        import ssl
        verificar = True if transporte else ssl.create_default_context(cafile=str(CREDENCIALES / "ca.pem"))
        token = "prueba" if transporte else (CREDENCIALES / "token").read_text(encoding="utf-8").strip()
        self._c = httpx.Client(base_url=base_url, verify=verificar, transport=transporte, timeout=45,
                               headers={"Authorization": "Bearer " + token}, trust_env=False)
        self.sesion, self.errores = sesion, []
        self._refs: dict[str, str] = {}
        self._estables: dict[tuple, str] = {}
        self._opciones: dict[str, dict] = {}
        self._elegido: dict[str, str] = {}
        self._estado = ""
        self._raiz = self._raiz_visual = ""
        self._esperar(espera_s)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._c.close()

    def _datos(self, metodo: str, ruta: str, **kw) -> dict:
        r = self._c.request(metodo, ruta, **kw)
        r.raise_for_status()
        sobre = r.json()
        if not sobre.get("ok", True):
            raise RuntimeError(str(sobre.get("error") or sobre)[:300])
        return sobre.get("data", sobre)

    def _esperar(self, espera_s: int) -> None:
        fin = time.time() + espera_s
        while True:
            try:
                if self._c.get("/health/ready").status_code == 200 and self._ventana():
                    return
            except httpx.HTTPError:
                pass
            if time.time() > fin:
                raise RuntimeError("La pantalla virtual o la app no respondieron en " f"{espera_s} s."
                                   + (f"\n{self.sesion.registro()}" if self.sesion else ""))
            time.sleep(1)

    def _ventana(self) -> str:
        raices = self._datos("GET", "/accessibility/windows").get("roots", [])
        buenas = [r for r in raices if {"semantic_observe", "semantic_action"} <= set(r.get("capabilities", []))]
        elegida = next((r for r in buenas if r.get("focused")), buenas[0] if buenas else None)
        self._raiz = elegida["root_id"] if elegida else ""
        # NOCA da la misma ventana dos veces: una para acciones (semántica) y otra para capturas (visual).
        visuales = [r for r in raices if "visual_observe" in r.get("capabilities", [])]
        titulo = (elegida or {}).get("title")
        visual = next((r for r in visuales if titulo and r.get("title") == titulo), None) \
            or next((r for r in visuales if r.get("focused")), visuales[0] if visuales else None)
        self._raiz_visual = visual["root_id"] if visual else ""
        return self._raiz

    @staticmethod
    def _campo(nodo: dict, nombre: str) -> str:
        v = nodo.get(nombre) or {}
        return str(v.get("value") or "") if isinstance(v, dict) and v.get("status") == "present" else ""

    def observar(self) -> dict:
        """La ventana como lista de elementos, con dos cuidados medidos con bonsai el 2026-12-23 (2 de 5 sin ellos):
        - referencias ESTABLES mientras dura la prueba: al abrir una lista el menú se sumaba y todo se renumeraba, y el
          modelo seguía escribiendo en «e1», que ya era otra cosa;
        - las opciones de una lista van DENTRO de la lista («opciones»), no como elementos sueltos: GTK las expone aunque
          el menú esté cerrado, y el modelo intentaba «elegir» sobre la opción."""
        if not self._ventana():
            return {"elementos": [], "texto": "", "titulo": "", "url": ""}
        estado = self._datos("POST", "/accessibility/snapshot", json={
            "scope": {"type": "root", "root_id": self._raiz}, "view": "actionable", "retain": True,
            "max_nodes": 600, "max_depth": 25})["state"]
        nodos = estado.get("outline", [])
        por_ref = {n["ref"]: n for n in nodos}

        def lista_de(nodo):
            padre = por_ref.get(nodo.get("parent_ref"))
            while padre is not None:
                if padre.get("role") == "combobox":
                    return padre["ref"]
                padre = por_ref.get(padre.get("parent_ref"))
            return None

        self._estado, self._refs, self._opciones = estado["header"]["state_id"], {}, {}
        elementos, textos, vistos = [], [], {}
        elegidas = {}
        for nodo in nodos:
            nombre = self._campo(nodo, "name")
            texto = self._campo(nodo, "text") or self._campo(nodo, "value")
            acciones = nodo.get("actions") or []
            combo = lista_de(nodo) if nodo.get("role") in ("menu_item", "list_item") else None
            if combo and nombre:
                # Las opciones no son texto visible (GTK las expone con el menú cerrado y confundían al modelo); la
                # elegida sí es el VALOR de su lista (sin eso el modelo no sabía que ya había elegido).
                self._opciones.setdefault(combo, {})[nombre] = (nodo["ref"], acciones)
                if nodo.get("selected") or "selected" in (nodo.get("states") or []) \
                        or "checked" in (nodo.get("states") or []):
                    elegidas[combo] = nombre
                continue
            if nombre or texto:
                textos.append(" ".join(x for x in (nombre, texto) if x))
            # GTK reporta un campo como «text» (no «text_field»): cuenta como campo lo que acepte texto.
            rol = "textbox" if "set_text" in acciones else ROLES.get(nodo.get("role", ""))
            if not rol or not acciones or len(elementos) >= 80 or nodo.get("visible") is False:
                continue
            clave = (rol, nombre)
            vistos[clave] = vistos.get(clave, 0) + 1
            clave = (rol, nombre, vistos[clave])
            if clave not in self._estables:
                self._estables[clave] = f"e{len(self._estables) + 1}"
            ref = self._estables[clave]
            self._refs[ref] = nodo["ref"]
            elementos.append({"ref": ref, "rol": rol, "nombre": nombre[:80], "habilitado": nodo.get("enabled", True),
                              "valor": "" if nodo.get("protected") else texto[:60], "_acciones": acciones,
                              "_noca": nodo["ref"]})
        for e in elementos:
            if e["_noca"] in self._opciones:
                e["opciones"] = list(self._opciones[e["_noca"]])[:15]
                # GTK 3 no publica la opción elegida (medido: ni «selected» ni valor). Si no la dice la app, se muestra
                # la que eligió ESTA prueba con éxito: es un hecho de lo que se hizo; el juez sigue mirando el final.
                e["valor"] = elegidas.get(e["_noca"]) or self._elegido.get(e["ref"], e["valor"])
        return {"elementos": elementos, "texto": " ".join(textos)[:4000], "titulo": "", "url": ""}

    def _accion(self, accion: dict, estado: str = "") -> dict:
        datos = self._datos("POST", "/actions", json={"state_id": estado or self._estado,
                                                       "idempotency_key": str(uuid.uuid4()),
                                                       "deadline_ms": 30000, "actions": [accion]})
        resultado = (datos.get("results") or [{}])[0]
        situacion = (resultado.get("execution") or {}).get("status")
        return {"ok": situacion == "dispatched",
                "detalle": "" if situacion == "dispatched" else f"el controlador: {situacion}"}

    def _tecla(self, tecla: str) -> dict:
        """Una tecla es una acción VISUAL en NOCA (va al foco): necesita el estado de una captura, no el semántico."""
        nombre = {"ArrowDown": "down", "ArrowUp": "up", "ArrowLeft": "left", "ArrowRight": "right"}.get(tecla,
                                                                                                         tecla.lower())
        self._ventana()
        estado = self._datos("GET", "/screenshot/", params={"root_id": self._raiz_visual})["state"]
        return self._accion({"action": "key_press", "target": {"focused": True}, "key": nombre},
                            estado["header"]["state_id"])

    def hacer(self, paso: dict) -> dict:
        try:
            if paso["accion"] == "tecla":
                return self._tecla(paso["texto"])
            if paso["accion"] == "esperar":
                fin = time.time() + 6
                while time.time() < fin:
                    if _norm(paso["texto"]) in _norm(self.observar()["texto"]):
                        return {"ok": True}
                    time.sleep(0.5)
                return {"ok": False, "detalle": f"no apareció «{paso['texto']}»"}
            if paso["ref"] not in self._refs:
                self.observar()
            noca = self._refs.get(paso["ref"], "")
            acciones = set(self._acciones(paso["ref"]))
            if paso["accion"] in ("clic", "marcar"):
                nombre = next((a for a in ("press", "invoke", "click", "select") if a in acciones), None)
                return self._accion({"action": nombre, "target": {"ref": noca}}) if nombre else \
                    {"ok": False, "detalle": "ese elemento no se puede pulsar por accesibilidad"}
            if paso["accion"] == "escribir":
                if "set_text" in acciones:
                    return self._accion({"action": "set_text", "target": {"ref": noca}, "text": str(paso["texto"])})
                if "set_value" in acciones:
                    return self._accion({"action": "set_value", "target": {"ref": noca}, "value": str(paso["texto"])})
                return {"ok": False, "detalle": "ese campo no acepta texto por accesibilidad"}
            if paso["accion"] == "elegir":
                if "set_value" in acciones:
                    return self._accion({"action": "set_value", "target": {"ref": noca}, "value": str(paso["texto"])})
                for intento in range(2):  # GTK expone las opciones aunque el menú esté cerrado; si no, se abre
                    opcion = next((v for k, v in self._opciones.get(noca, {}).items()
                                   if _norm(k) == _norm(paso["texto"])), None)
                    if opcion:
                        ref_opcion, acc = opcion
                        pulsar = next((a for a in ("select", "press", "click") if a in acc), "press")
                        hecho = self._accion({"action": pulsar, "target": {"ref": ref_opcion}})
                        if hecho["ok"]:
                            self._elegido[paso["ref"]] = str(paso["texto"])
                        return hecho
                    abrir = next((a for a in ("press", "expand", "click") if a in acciones), None)
                    if intento or not abrir:
                        break
                    self._accion({"action": abrir, "target": {"ref": noca}})
                    self.observar()
                    noca = self._refs.get(paso["ref"], "")
                return {"ok": False, "detalle": f"no encontré la opción «{paso['texto']}»"}
            return {"ok": False, "detalle": f"acción desconocida: {paso['accion']}"}
        except (httpx.HTTPError, RuntimeError, KeyError) as error:
            return {"ok": False, "detalle": str(error).splitlines()[0][:160]}

    def _acciones(self, ref: str) -> list[str]:
        obs = self.observar()
        return next((e["_acciones"] for e in obs["elementos"] if e["ref"] == ref), [])

    def captura(self, archivo: Path) -> None:
        estado = self._datos("GET", "/screenshot/", params={"root_id": self._raiz_visual} if self._raiz_visual else {})["state"]
        carga = next((v for v in estado.values() if isinstance(v, dict) and v.get("disposition")), None) or {}
        if carga.get("disposition") == "inline":
            Path(archivo).write_bytes(base64.b64decode(carga["base64"]))
        elif carga.get("artifact_id"):
            r = self._c.get(f"/artifacts/{carga['artifact_id']}")
            r.raise_for_status()
            Path(archivo).write_bytes(r.content)

    def comprobar(self, c: dict) -> tuple[bool, str]:
        obs = self.observar()
        texto = _norm(obs["texto"] + " " + " ".join(e["nombre"] for e in obs["elementos"]))
        valor = _norm(c.get("valor") or "")
        if c["tipo"] in ("texto", "elemento"):
            return (valor in texto, "está en la pantalla" if valor in texto else "no está en la pantalla")
        if c["tipo"] == "no_texto":
            return (valor not in texto, "no aparece" if valor not in texto else "sí aparece")
        if c["tipo"] == "sin_errores":
            if self.sesion and self.sesion.app_salio():
                return False, "la app se cerró sola durante la prueba"
            return True, "la app sigue abierta"
        return False, f"«{c['tipo']}» no se puede comprobar en escritorio"


def modelo_escritorio() -> str:
    """El modelo del nivel 2. Medido en una app GTK (2026-12-23, 5 corridas): gemma4:e4b 5/5; bonsai 1/5."""
    from ..config import CONFIG
    return str((CONFIG.get("flujo") or {}).get("modelo_escritorio") or "gemma4:e4b")


def probar(carpeta_proyecto, perfil: dict | None, objetivo: str = "", criterios: str = "", pasos: str = "",
           max_pasos: int = 12, carpeta_informe: Path | None = None, avisar=None, detener=None, proponer=None):
    """Como el nivel 1, con la app en la pantalla virtual. La app corre sobre una COPIA (los formularios escriben)."""
    from .. import ataque, jaula
    comando = str((perfil or {}).get("probar_linux") or "").strip()
    base = jaula.carpeta(f"escritorio-{secrets.token_hex(4)}")
    try:
        ataque._copiar(Path(carpeta_proyecto).resolve(), base / "app")
        with Sesion(base / "app", comando) as s, ManosEscritorio(sesion=s) as manos:
            return recorrer(manos, objetivo, criterios, pasos, max_pasos, proponer=proponer, carpeta=carpeta_informe,
                            avisar=avisar, detener=detener, modelo=modelo_escritorio())
    finally:
        ataque._borrar(base)
