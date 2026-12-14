# -*- mode: python ; coding: utf-8 -*-
"""Neutron empaquetado en dist\\Neutron\\: dos .exe sobre la misma base (_neutron\\).

  powershell -ExecutionPolicy Bypass -File scripts\\construir_app.ps1            (para el uso diario: app\\)
  powershell -ExecutionPolicy Bypass -File scripts\\construir_app.ps1 -Repartir  (además, dist\\Neutron para otros)

- Neutron.exe (ventana): la app de escritorio, con el panel y el Navegador de asesores.
- neutron-mcp.exe (consola): el servidor MCP para Claude Code y OpenCode, y las piezas que Neutron
  lanza aparte (el broker): el .exe no es intérprete y así no hace falta ningún .venv.

Todo lo de Python va en _neutron\\ (contents_directory): junto a los .exe solo quedan ellos. Lo que se
edita mientras corre (config, plantillas, skill, datos, .env) es de la carpeta de Neutron: la de arriba
de app\\ en el uso diario, o la del .exe al repartir (construir_app.ps1 lo copia al lado). Ver
puente/config.py, raiz().
"""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all, copy_metadata

RAIZ = Path(SPECPATH).parent

datas = [
    (str(RAIZ / "puente" / "panel" / "index.html"), "puente/panel"),
    (str(RAIZ / "puente" / "panel" / "simple.html"), "puente/panel"),  # el modo simple (/simple)
    (str(RAIZ / "puente" / "panel" / "oficina.html"), "puente/panel"),  # la oficinita (/oficina)
    (str(RAIZ / "puente" / "panel" / "estudio.html"), "puente/panel"),  # el Estudio (/estudio)
    (str(RAIZ / "puente" / "panel" / "mirar.html"), "puente/panel"),  # mirar a la IA local (/mirar, #148)
    (str(RAIZ / "puente" / "panel" / "android.html"), "puente/panel"),  # la pestaña Android (/android, #166)
    # Corre con el Python de ACE-Step (no el de Neutron): va como archivo, no como módulo
    (str(RAIZ / "puente" / "paquetes" / "acestep_runner.py"), "puente/paquetes"),
    # El OCR de Windows (lector de documentos, #116): lo corre PowerShell, va como archivo
    (str(RAIZ / "puente" / "ocr_windows.ps1"), "puente"),
]
# El Doctor lee las versiones con importlib.metadata: sin sus dist-info diría que faltan.
for paquete in ("mcp", "fastapi", "uvicorn", "httpx", "psutil", "pyyaml", "pywebview"):
    datas += copy_metadata(paquete)
binaries = []
hiddenimports = [
    "puente.panel",
    # uvicorn elige motor, protocolo y ciclo de vida en tiempo de ejecución: sin esto,
    # la app arranca pero el panel no responde.
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "anyio._backends._asyncio",
]
# Las rutas del panel se incluyen con pkgutil, que dentro del .exe no ve nada (tablero #2).
hiddenimports += [f"puente.rutas.{m.stem}" for m in (RAIZ / "puente" / "rutas").glob("*.py")
                  if m.stem != "__init__"]
# Todo puente/, porque varias piezas se cargan por nombre con importlib (adaptadores de ecosistemas, analizadores de
# impacto por lenguaje) y PyInstaller no las ve: el .exe preparaba cada tarea «sin entorno de Python» (tablero #138).
hiddenimports += sorted({".".join(m.relative_to(RAIZ).with_suffix("").parts).removesuffix(".__init__")
                         for m in (RAIZ / "puente").rglob("*.py") if "__pycache__" not in m.parts})
# pypdfium2 (lector de documentos, #116) trae pdfium.dll en pypdfium2_raw: collect_all la incluye.
for paquete in ("webview", "pythonnet", "clr_loader", "bottle", "proxy_tools", "pypdfium2", "pypdfium2_raw", "duckdb"):
    d, b, h = collect_all(paquete)
    datas += d
    binaries += b
    hiddenimports += h

# Con un Python de Anaconda (el .venv de un equipo puede venir de ahí), pyexpat.pyd necesita el libexpat.dll de
# Anaconda; PyInstaller metía otro libexpat.dll del PATH (156 KB, incompatible) y en el .exe fallaba todo XML:
# Word, Excel y PowerPoint en leer_documento (medido 2026-12-13). Se fuerza el que va con este Python.
import sys as _sys
for _dll in (Path(_sys.base_prefix) / "Library" / "bin" / "libexpat.dll", Path(_sys.base_prefix) / "DLLs" / "libexpat.dll"):
    if _dll.is_file():
        binaries.insert(0, (str(_dll), "."))
        break

comun = dict(pathex=[str(RAIZ)], binaries=binaries, datas=datas, hiddenimports=hiddenimports,
             excludes=["tkinter", "pytest", "_pytest", "PyInstaller", "scipy", "numpy"], noarchive=False)
app = Analysis([str(RAIZ / "scripts" / "app_neutron.py")], **comun)
mcp = Analysis([str(RAIZ / "scripts" / "mcp_neutron.py")], **comun)

# El logo (2026-12-06): sin esto la ventana y la barra de tareas mostraban el ícono de PyInstaller. Windows toma el
# ícono de la ventana del .exe. Se arma con scripts/armar_logo.py desde puente/panel/neutron-logo.svg.
ICONO = str(RAIZ / "puente" / "panel" / "neutron.ico")
exe_app = EXE(PYZ(app.pure), app.scripts, [], exclude_binaries=True, name="Neutron", console=False,
              upx=False, contents_directory="_neutron", icon=ICONO)
exe_mcp = EXE(PYZ(mcp.pure), mcp.scripts, [], exclude_binaries=True, name="neutron-mcp", console=True,
              upx=False, contents_directory="_neutron", icon=ICONO)
coll = COLLECT(exe_app, exe_mcp, app.binaries, app.datas, mcp.binaries, mcp.datas,
               strip=False, upx=False, name="Neutron")
