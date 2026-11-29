"""La jaula del Laboratorio: lo que corre ahí es código escrito por una IA.

Windows 11 Home no trae Windows Sandbox, así que se encierra por capas:
1. Job Object: el proceso arranca suspendido, entra a un «trabajo» con tope de
   memoria y de procesos, y recién ahí se reanuda; todo lo que lance hereda el
   trabajo, y al cerrar o vencerse el tiempo se mata el árbol entero de una vez.
2. Sin llaves: se quitan del entorno las variables con KEY/TOKEN/SECRET/PASSWORD/CLAVE.
3. Red cortada (freno suave): proxy a un puerto muerto y pip/npm sin conexión.
   Frena a las librerías normales, no a un socket crudo.
4. Escrituras desviadas: TEMP, HOME y APPDATA apuntan a una carpeta desechable
   de la tarea (datos\\lab\\<tarea>), no al perfil del usuario.

Lo que NO hace todavía: impedir de verdad escribir fuera del worktree (eso
pide un token restringido o AppContainer). Claude, que no corre aquí, sigue con
acceso a todo.
"""

import ctypes
import os
import shutil
import subprocess
from ctypes import wintypes
from pathlib import Path

from .config import CONFIG, DATOS
from . import procesos

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_ntdll = ctypes.WinDLL("ntdll")
_k32.CreateJobObjectW.restype = wintypes.HANDLE
_k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
_k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
_k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
_k32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
_k32.CloseHandle.argtypes = (wintypes.HANDLE,)
_ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)

CREATE_SUSPENDED = 0x4
_LIMITE_PROCESOS, _LIMITE_MEMORIA, _MATAR_AL_CERRAR = 0x8, 0x200, 0x2000
SECRETOS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CLAVE")
PROXY_MUERTO = "http://127.0.0.1:9"  # puerto «discard»: nadie escucha


class _Basico(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD)]


class _Extendido(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _Basico), ("IoInfo", ctypes.c_ulonglong * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _limites() -> dict:
    lab = CONFIG.get("laboratorio") or {}
    return {"memoria_mb": int(lab.get("memoria_mb", 2048)), "procesos": int(lab.get("procesos", 32))}


def entorno(tid, red: bool = False) -> dict:
    """El entorno de lo que corre en la jaula: sin secretos, sin red y escribiendo en su carpeta."""
    env = {k: v for k, v in os.environ.items() if not any(s in k.upper() for s in SECRETOS)}
    env["PYTHONIOENCODING"] = "utf-8"
    env["NEUTRON_EJECUTOR"] = "1"  # no arranca ni cierra los servicios reales de Neutron
    caja = carpeta(tid)
    for sub, variables in (("tmp", ("TEMP", "TMP")), ("casa", ("HOME", "USERPROFILE")),
                           ("appdata", ("APPDATA",)), ("local", ("LOCALAPPDATA",))):
        (caja / sub).mkdir(parents=True, exist_ok=True)
        for v in variables:
            env[v] = str(caja / sub)
    if not red:
        for v in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            env[v] = PROXY_MUERTO
        # El propio equipo sí: los tests que levantan un servidor local y la sala de pruebas lo usan
        # (2026-10-27: con NO_PROXY vacío, httpx mandaba 127.0.0.1 al proxy muerto y fallaba).
        local = "127.0.0.1,localhost,::1"
        env.update(NO_PROXY=local, no_proxy=local, PIP_NO_INDEX="1", npm_config_offline="true", NEUTRON_SIN_RED="1",
                   CARGO_NET_OFFLINE="true")
    # pytest crea enlaces «<prueba>current» en sus carpetas temporales y, al terminar, los recorre: dentro de la jaula
    # Windows los toma por «punto de montaje no confiable» (WinError 448) y la verificación salía «fallo» con las
    # pruebas en verde (tareas 291 y 297; --basetemp solo no bastó, 2026-11-29). Un plugin mínimo los apaga (las
    # carpetas temporales siguen igual) y la carpeta base queda fija en la jaula. Barras normales: pytest usa shlex.
    plugins = caja / "pytest-plugin"
    plugins.mkdir(parents=True, exist_ok=True)
    (plugins / f"{PLUGIN_PYTEST}.py").write_text(CODIGO_PLUGIN, encoding="utf-8")
    env["PYTHONPATH"] = os.pathsep.join(p for p in (str(plugins), env.get("PYTHONPATH", "")) if p)
    base = str(caja / "tmp" / "pytest").replace("\\", "/")
    env["PYTEST_ADDOPTS"] = (env.get("PYTEST_ADDOPTS", "") + f' -p {PLUGIN_PYTEST} --basetemp="{base}"').strip()
    return env


PLUGIN_PYTEST = "neutron_sin_enlaces"
CODIGO_PLUGIN = '''"""Lo carga Neutron en la jaula: pytest sin los enlaces «...current» de sus carpetas temporales."""
import _pytest.pathlib

_pytest.pathlib._force_symlink = lambda *args, **kwargs: None
'''


def carpeta(tid) -> Path:
    return DATOS / "lab" / str(tid)


def limpiar(tid) -> None:
    shutil.rmtree(carpeta(tid), ignore_errors=True)


class Jaula:
    """Un Job Object para un proceso y todo lo que lance."""

    def __init__(self, memoria_mb: int | None = None):
        self.handle = _k32.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError(ctypes.get_last_error(), "CreateJobObject")
        lim = _limites() | ({"memoria_mb": int(memoria_mb)} if memoria_mb else {})
        info = _Extendido()
        info.BasicLimitInformation.LimitFlags = _MATAR_AL_CERRAR | _LIMITE_MEMORIA | _LIMITE_PROCESOS
        info.BasicLimitInformation.ActiveProcessLimit = lim["procesos"]
        info.JobMemoryLimit = lim["memoria_mb"] * 1024 * 1024
        if not _k32.SetInformationJobObject(self.handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
            raise OSError(ctypes.get_last_error(), "SetInformationJobObject")

    def lanzar(self, comando: str, **kw) -> subprocess.Popen:
        """Arranca suspendido, lo mete a la jaula y lo reanuda: no alcanza a lanzar nada afuera."""
        kw["creationflags"] = kw.get("creationflags", 0) | CREATE_SUSPENDED
        p = procesos.lanzar(comando, shell=True, **kw)
        dentro = _k32.AssignProcessToJobObject(self.handle, int(p._handle))
        _ntdll.NtResumeProcess(int(p._handle))
        if not dentro:
            p.kill()
            raise OSError(ctypes.get_last_error(), "AssignProcessToJobObject")
        return p

    def correr(self, comando: str, cwd, env: dict, tiempo_max_s: int) -> dict:
        """Corre el comando en la jaula hasta que termine o venza el tiempo; mata lo que quede."""
        import threading
        import time
        p = self.lanzar(comando, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                        creationflags=subprocess.CREATE_NO_WINDOW)
        salida, inicio = [], time.time()
        lector = threading.Thread(target=lambda: salida.extend(p.stdout), daemon=True)
        lector.start()
        try:
            codigo = p.wait(timeout=tiempo_max_s)
            vencio = False
        except subprocess.TimeoutExpired:
            self.matar()
            codigo, vencio = p.wait(), True
        self.cerrar()
        lector.join(10)
        return {"codigo": codigo, "vencio": vencio, "segundos": round(time.time() - inicio, 1), "salida": "".join(salida)}

    def matar(self) -> None:
        _k32.TerminateJobObject(self.handle, 1)

    def cerrar(self) -> None:
        if self.handle:
            _k32.CloseHandle(self.handle)  # con «matar al cerrar», no queda nada vivo
            self.handle = None
