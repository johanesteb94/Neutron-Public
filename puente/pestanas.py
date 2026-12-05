"""El Navegador de asesores: una ventana de Neutron con pestañas (ChatGPT, DeepSeek, Gemini, Mistral).

Cada pestaña es un WebView2 (el motor de Edge) con un perfil propio de Neutron en
%LOCALAPPDATA%\\Neutron\\asesores: el dueño inicia sesión a mano una vez y la sesión queda. Es el
adaptador ``ventanas`` de ``asesores_web.NavegadorAsesores``.

Por qué no las ventanas de pywebview (2026-10-27/28): su ``evaluate_js`` espera el puente JS de
pywebview y luego ``semaphore.acquire()`` sin tiempo límite; en chatgpt.com o Le Chat la consulta
quedaba colgada para siempre y, con ella, el lock de las siguientes. Aquí el WebView2 es nuestro:
``ExecuteScriptAsync`` y CDP (``CallDevToolsProtocolMethodAsync``) directos, sin puerto abierto, y
**toda espera tiene tiempo límite**. Escribir va por CDP ``Input.insertText``, como un teclado: los
editores de esos sitios (ProseMirror) no se enteran de un texto puesto con JavaScript.

Hilos: WinForms solo se toca desde su hilo (el principal, donde corre ``webview.start()``). Todo
lo de aquí se llama desde hilos de fondo (las rutas del panel) y entra por ``Control.Invoke``; las
tareas .NET se esperan sondeando desde el hilo de fondo. El primer borrador lo hizo Le Chat de
Mistral (2026-10-28) y Claude lo corrigió: re-navegaba en cada consulta y usaba API de .NET Core.
"""

import json
import os
import threading
import time
from pathlib import Path

PASO_S = 0.05        # cada cuánto se mira si una tarea .NET terminó
INICIO_S = 25.0      # lo que puede tardar una pestaña nueva en tener su WebView2
TIEMPO_S = 15.0      # tiempo máximo de un script o de un comando CDP
# 2026-11-18, medido: con las cinco pestañas abiertas el navegador de asesores ocupaba 1,56 GB en 12 procesos, y esas
# páginas siguen corriendo sus scripts aunque nadie las mire. Una pestaña sin usar este tiempo se cierra (la sesión
# queda en el perfil: al volver a usarla se reabre sola en unos segundos). 0 = no cerrar nunca.
CERRAR_TRAS_MIN = 15.0
REVISAR_CADA_S = 60.0


def perfil_asesores() -> Path:
    """Fuera de la USB y de los paquetes, y aparte del perfil del panel: dos WebView2 sobre el mismo
    perfil con opciones distintas no arrancan."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "Neutron" / "asesores"


_clr_listo = False


def _net():
    """Carga WinForms y WebView2 (las DLL que trae pywebview) la primera vez; solo en Windows."""
    global _clr_listo
    import clr
    if not _clr_listo:
        from webview.util import interop_dll_path
        clr.AddReference("System.Windows.Forms")
        clr.AddReference("System.Drawing")
        clr.AddReference(interop_dll_path("Microsoft.Web.WebView2.Core.dll"))
        clr.AddReference(interop_dll_path("Microsoft.Web.WebView2.WinForms.dll"))
        _clr_listo = True
    import System
    from System.Windows import Forms
    from Microsoft.Web.WebView2 import WinForms as WV
    return System, Forms, WV


class PestanasAsesores:
    """``invocador``: función que devuelve un control de WinForms ya creado en el hilo de la UI
    (la ventana principal de la app, ``window.native``), para entrar con Invoke."""

    def __init__(self, invocador, plataformas: dict, perfil: Path | None = None,
                 cerrar_tras_min: float | None = None):
        self._invocador = invocador
        self._cerrar_tras_s = 60 * (CERRAR_TRAS_MIN if cerrar_tras_min is None else cerrar_tras_min)
        self._uso: dict[str, float] = {}       # plataforma -> reloj de su último uso
        self._ocupadas: dict[str, int] = {}    # plataforma -> llamadas en curso (no se cierra mientras tanto)
        self._limpiador: threading.Thread | None = None
        self._plataformas = plataformas
        self._perfil = str(perfil or perfil_asesores())
        self._form = None
        self._tabs = None
        self._direccion = None
        self._vistas: dict[str, tuple] = {}   # plataforma -> (TabPage, WebView2)
        self._lock = threading.Lock()          # una creación de ventana a la vez

    # -- entrar al hilo de la UI ------------------------------------------------------------------
    def _en_ui(self, fn):
        System, _, _ = _net()
        control = self._invocador()
        if control is None:
            raise RuntimeError("La ventana principal de Neutron aún no está lista.")
        caja = {}

        def envoltura():
            try:
                caja["valor"] = fn()
            except Exception as e:  # que el error vuelva al hilo de fondo, no se pierda en la UI
                caja["error"] = e
            return None
        control.Invoke(System.Func[System.Object](envoltura))
        if "error" in caja:
            raise caja["error"]
        return caja.get("valor")

    @staticmethod
    def _esperar(tarea, tiempo_s: float, que: str):
        """Espera una Task de .NET sondeando: nunca sin límite (eso colgaba pywebview)."""
        limite = time.monotonic() + tiempo_s
        while not tarea.IsCompleted:
            if time.monotonic() > limite:
                raise TimeoutError(f"{que}: no terminó en {tiempo_s:g} s.")
            time.sleep(PASO_S)
        if tarea.IsFaulted or tarea.IsCanceled:
            detalle = tarea.Exception.InnerException.Message if tarea.Exception else "cancelada"
            raise RuntimeError(f"{que}: falló ({detalle}).")
        return str(tarea.Result)

    # -- la ventana ---------------------------------------------------------------------------------
    def _crear_form(self):  # en la UI
        System, Forms, _ = _net()
        from System.Drawing import Size
        form = Forms.Form()
        form.Text = "NEUTRON · Navegador de asesores"
        form.Size = Size(1240, 880)
        form.StartPosition = Forms.FormStartPosition.CenterScreen
        tabs = Forms.TabControl()
        tabs.Dock = Forms.DockStyle.Fill
        barra = Forms.ToolStrip()
        barra.Dock = Forms.DockStyle.Top
        barra.GripStyle = Forms.ToolStripGripStyle.Hidden
        atras = Forms.ToolStripButton("← Atrás")
        recargar = Forms.ToolStripButton("⟳ Recargar")
        direccion = Forms.ToolStripLabel("")
        for b in (atras, recargar, Forms.ToolStripSeparator(), direccion):
            barra.Items.Add(b)
        atras.Click += lambda s, e: self._en_actual(lambda wv: wv.CanGoBack and wv.GoBack())
        recargar.Click += lambda s, e: self._en_actual(lambda wv: wv.Reload())
        tabs.SelectedIndexChanged += lambda s, e: self._mostrar_direccion()
        form.Controls.Add(tabs)
        form.Controls.Add(barra)
        tabs.BringToFront()  # el que llena va delante: así la barra queda arriba y no lo tapa

        def al_cerrar(s, e):  # cerrar = esconder: las pestañas y sus sesiones siguen vivas
            if e.CloseReason == Forms.CloseReason.UserClosing:
                e.Cancel = True
                form.Hide()
        form.FormClosing += al_cerrar
        self._form, self._tabs, self._direccion = form, tabs, direccion

    def _en_actual(self, fn):  # en la UI: sobre el WebView2 de la pestaña elegida
        pagina = self._tabs.SelectedTab if self._tabs is not None else None
        for p, wv in self._vistas.values():
            if p is pagina and wv.CoreWebView2 is not None:
                fn(wv)

    def _mostrar_direccion(self):  # en la UI
        pagina = self._tabs.SelectedTab
        for p, wv in self._vistas.values():
            if p is pagina:
                self._direccion.Text = str(wv.Source) if wv.Source is not None else ""

    def _pestana(self, plataforma: str):  # en la UI: la crea una sola vez y navega solo entonces
        System, Forms, WV = _net()
        if self._form is None or self._form.IsDisposed:
            self._vistas.clear()
            self._crear_form()
        if plataforma not in self._vistas:
            conf = self._plataformas[plataforma]
            pagina = Forms.TabPage(conf["nombre"])
            wv = WV.WebView2()
            props = WV.CoreWebView2CreationProperties()
            props.UserDataFolder = self._perfil
            wv.CreationProperties = props
            wv.Dock = Forms.DockStyle.Fill
            pagina.Controls.Add(wv)
            self._tabs.TabPages.Add(pagina)
            wv.SourceChanged += lambda s, e: self._mostrar_direccion()
            wv.Source = System.Uri(conf["url"])  # arranca el WebView2 con su perfil y navega una vez
            self._vistas[plataforma] = (pagina, wv)
        return self._vistas[plataforma]

    # -- cerrar lo que no se usa ----------------------------------------------------------------------
    def _usar(self, plataforma: str, delta: int) -> None:
        with self._lock:
            self._uso[plataforma] = time.monotonic()
            self._ocupadas[plataforma] = max(0, self._ocupadas.get(plataforma, 0) + delta)
        if self._cerrar_tras_s > 0 and self._limpiador is None:
            self._limpiador = threading.Thread(target=self._limpiar_siempre, name="asesores-limpiador", daemon=True)
            self._limpiador.start()

    def inactivas(self, ahora: float | None = None) -> list[str]:
        """Las pestañas abiertas que llevan más de ``cerrar_tras_min`` sin uso y no tienen ninguna llamada en curso."""
        ahora = time.monotonic() if ahora is None else ahora
        with self._lock:
            return [p for p in self._vistas if not self._ocupadas.get(p)
                    and ahora - self._uso.get(p, ahora) >= self._cerrar_tras_s]

    def _cerrar(self, plataforma: str) -> bool:  # en la UI
        pagina, wv = self._vistas.get(plataforma, (None, None))
        if pagina is None:
            return False
        if self._form is not None and self._form.Visible and self._tabs.SelectedTab is pagina:
            return False   # el dueño la está mirando (p. ej. iniciando sesión): no se le cierra en la cara
        del self._vistas[plataforma]
        if self._tabs is not None:
            self._tabs.TabPages.Remove(pagina)
        wv.Dispose()       # cierra sus procesos de WebView2 (los demás siguen con sus sesiones)
        pagina.Dispose()
        return True

    def cerrar_inactivas(self) -> list[str]:
        cerradas = []
        for p in self.inactivas():
            with self._lock:
                # Se vuelve a mirar con el candado: entre inactivas() y aquí pudo empezar a usarse (DeepSeek, 2026-11-18).
                if self._ocupadas.get(p) or time.monotonic() - self._uso.get(p, 0) < self._cerrar_tras_s:
                    continue
                if not self._en_ui(lambda p=p: self._cerrar(p)):
                    self._uso[p] = time.monotonic()   # a la vista: se vuelve a contar desde ahora
                    continue
            cerradas.append(p)
        return cerradas

    def _limpiar_siempre(self) -> None:
        while True:
            time.sleep(REVISAR_CADA_S)
            try:
                self.cerrar_inactivas()
            except Exception:  # noqa: BLE001 — la ventana principal se cerró o la UI no contesta: otra vuelta
                pass

    def _webview(self, plataforma: str):
        """El WebView2 listo (CoreWebView2 creado) de esa pestaña; la abre si no existe."""
        self._usar(plataforma, 0)
        with self._lock:
            self._en_ui(lambda: self._pestana(plataforma))
        limite = time.monotonic() + INICIO_S
        while True:
            wv = self._en_ui(lambda: self._vistas[plataforma][1] if self._vistas[plataforma][1].CoreWebView2
                             is not None else None)
            if wv is not None:
                return wv
            if time.monotonic() > limite:
                raise TimeoutError(f"La pestaña de {self._plataformas[plataforma]['nombre']} no arrancó en "
                                   f"{INICIO_S:g} s (¿falta el runtime de WebView2?).")
            time.sleep(0.2)

    # -- lo que usa NavegadorAsesores -----------------------------------------------------------------
    def abrir(self, plataforma: str) -> None:
        """Muestra la ventana con la pestaña de esa plataforma al frente (la crea si no existe)."""
        self._usar(plataforma, +1)   # ocupada mientras se abre: el limpiador no la cierra a medio camino
        try:
            self._webview(plataforma)

            def al_frente():
                self._tabs.SelectedTab = self._vistas[plataforma][0]
                self._form.Show()
                self._form.Activate()
            self._en_ui(al_frente)
        finally:
            self._usar(plataforma, -1)

    def abrir_todas(self) -> None:
        """Todas las pestañas, cada una en su página (o en su inicio de sesión), y la primera al frente."""
        for p in self._plataformas:
            self._webview(p)
        self.abrir(next(iter(self._plataformas)))

    def ejecutar(self, plataforma: str, javascript: str, tiempo_s: float = TIEMPO_S):
        """Corre el JS en la pestaña y devuelve su valor (ExecuteScriptAsync lo trae en JSON)."""
        self._usar(plataforma, +1)
        try:
            wv = self._webview(plataforma)
            caja = []
            self._en_ui(lambda: caja.append(wv.CoreWebView2.ExecuteScriptAsync(javascript)))
            return json.loads(self._esperar(caja[0], tiempo_s, f"JavaScript en {plataforma}"))
        finally:
            self._usar(plataforma, -1)

    def cdp(self, plataforma: str, metodo: str, parametros: dict, tiempo_s: float = TIEMPO_S) -> dict:
        """Un comando del protocolo de DevTools, dentro del proceso: sin abrir ningún puerto."""
        self._usar(plataforma, +1)
        try:
            wv = self._webview(plataforma)
            caja = []
            argumentos = json.dumps(parametros, ensure_ascii=False)
            self._en_ui(lambda: caja.append(wv.CoreWebView2.CallDevToolsProtocolMethodAsync(metodo, argumentos)))
            return json.loads(self._esperar(caja[0], tiempo_s, f"{metodo} en {plataforma}") or "{}")
        finally:
            self._usar(plataforma, -1)

    def _foco(self, plataforma: str) -> None:
        """Que la pestaña se porte como si tuviera el foco aunque esté escondida o detrás de otra ventana.
        2026-12-04: el teclado de CDP va al elemento con foco; una pestaña en segundo plano lo perdía y el mensaje
        quedaba escrito sin enviar (pasó varias veces en ChatGPT). Si el WebView no lo soporta, se sigue igual."""
        try:
            self.cdp(plataforma, "Emulation.setFocusEmulationEnabled", {"enabled": True})
        except Exception:  # noqa: BLE001 — es una ayuda, no un requisito
            pass

    def pulsar_enter(self, plataforma: str, selector: str) -> str:
        """Vuelve a poner el foco en el cuadro y pulsa Enter como un teclado (el reintento cuando el botón no sirve)."""
        self._foco(plataforma)
        r = self.ejecutar(plataforma, "(function(){var b=document.querySelector(%s);if(!b)return 'no-box';"
                          "b.focus();return '';})()" % json.dumps(selector))
        if r == "no-box":
            return r
        for tipo in ("keyDown", "keyUp"):
            self.cdp(plataforma, "Input.dispatchKeyEvent",
                     {"type": tipo, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13,
                      "nativeVirtualKeyCode": 13, **({"text": "\r", "unmodifiedText": "\r"} if tipo == "keyDown" else {})})
        return ""

    def escribir(self, plataforma: str, selector: str, texto: str) -> str:
        """Pone el foco en el cuadro, escribe como un teclado y envía con Enter. "no-box" si no está."""
        self._foco(plataforma)
        # Se vacía antes de escribir: un intento cortado (2026-11, una pregunta de 23 KB en ChatGPT) dejaba su
        # texto en el cuadro y se habría mezclado con la pregunta siguiente.
        r = self.ejecutar(plataforma, "(function(){var b=document.querySelector(%s);if(!b)return 'no-box';"
                          "b.focus();if(b.select){b.select();}else{document.execCommand('selectAll',false,null);}"
                          "document.execCommand('delete',false,null);return '';})()" % json.dumps(selector))
        if r == "no-box":
            return r
        # Escribir como teclado tarda según el largo: 23 KB pasaban de 15 s en ChatGPT.
        self.cdp(plataforma, "Input.insertText", {"text": texto}, tiempo_s=max(TIEMPO_S, 10 + len(texto) / 400))
        time.sleep(0.3)  # que el editor procese el texto antes del Enter
        for tipo in ("keyDown", "keyUp"):
            self.cdp(plataforma, "Input.dispatchKeyEvent",
                     {"type": tipo, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13,
                      "nativeVirtualKeyCode": 13, **({"text": "\r", "unmodifiedText": "\r"} if tipo == "keyDown" else {})})
        return ""
