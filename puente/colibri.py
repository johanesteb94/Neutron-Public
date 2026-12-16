"""Colibri (prueba del 2026-11-07): motor local para modelos MoE grandes; el broker lo usa como proveedor
«colibri» (sin llave: es de esta máquina). Vive en <carpeta de Neutron>\\..\\herramientas\\colibri (motor en
v<versión>\\, modelos en modelos\\) y viaja por el disco del encuentro, así que no depende del setup.json que
`coli setup` deja en cada equipo: se arranca con el modelo que haya.

Medido en el portátil (32 GB, 8 libres): qwen3-coder-30b 11/12 en las preguntas de C5 pero 66 s por pregunta, porque
sin RAM lee los expertos del disco. Donde quepa el modelo entero (la oficina, 64 GB) debería ir mucho más rápido.

  python -m puente.colibri [modelo]    arranca en 127.0.0.1:8000 (stop: python -m puente.colibri --parar)
"""

import argparse
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import httpx

from . import local
from .config import CONFIG, RAIZ

LETRAS = "DEFGHIJKLMNOPQRSTUVWXYZ"   # nunca C: (el dueño: las herramientas grandes no van en el disco de Windows)
OCUPA_GB = 25                        # motor + qwen3-coder-30b (19 GB) con holgura


def _valida(p: Path) -> bool:
    """Una carpeta de Colibri de verdad: con el motor dentro (una copia a medias no cuenta)."""
    return p.is_dir() and any((v / "coli").is_file() for v in p.glob("v*"))


def _carpeta() -> Path:
    """Dónde está Colibri en ESTE equipo: equipo.yaml (colibri.carpeta) o junto a Neutron. Instalado con el .exe,
    Neutron puede vivir en cualquier carpeta, así que se buscan las dos de siempre (nunca en C:)."""
    propia = (CONFIG.get("colibri") or {}).get("carpeta")
    candidatos = ([Path(propia)] if propia else []) + [RAIZ / "herramientas" / "colibri",
                                                       RAIZ.parent / "herramientas" / "colibri"]
    # Instalado con el .exe (E:\Neutron, por ejemplo) ya no está junto a la copia de desarrollo: se busca también
    # en las carpetas de siempre de cada disco, menos C: (el dueño: las herramientas grandes nunca van en C:).
    for letra in "DEFGHIJ":
        candidatos += [Path(f"{letra}:/Orquestador/herramientas/colibri"), Path(f"{letra}:/herramientas/colibri")]
    return next((c for c in candidatos if _valida(c)), candidatos[0])


HERRAMIENTAS = RAIZ.parent / "herramientas"   # fuera de git y nunca en C: (el dueño, 2026-11-07)
CARPETA = _carpeta()
PUERTO = 8000


COPIA = {"copiando": False, "total_mb": 0, "destino": "", "error": "", "listo": False}


def origen_en_disco() -> Path | None:
    """Colibri en el disco portátil (la carpeta del encuentro), para traerlo a un equipo que no lo tiene."""
    for letra in LETRAS:
        for p in (Path(f"{letra}:/Neutron-encuentro/herramientas/colibri"), Path(f"{letra}:/Neutron instalador/colibri")):
            try:
                if _valida(p) and p.resolve() != CARPETA.resolve():
                    return p
            except OSError:
                continue
    return None


def destino_propuesto(origen: Path | None = None) -> Path | None:
    """Dónde dejarlo: junto a Neutron si no está en C:; si no, el primer disco fijo (no C:, no el portátil de donde
    viene) con espacio de sobra. None si no hay ninguno."""
    if RAIZ.drive.upper() != "C:":
        return RAIZ.parent / "herramientas" / "colibri"
    for letra in LETRAS:
        raiz = Path(f"{letra}:/")
        if origen is not None and origen.drive.upper() == f"{letra}:":
            continue
        try:
            if raiz.is_dir() and shutil.disk_usage(raiz).free > OCUPA_GB * 2**30:
                return raiz / "herramientas" / "colibri"
        except OSError:
            continue
    return None


def _mb(p: Path) -> int:
    return round(sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 2**20) if p.is_dir() else 0


def traer() -> str:
    """Copia Colibri del disco portátil a este equipo, en segundo plano (son ~19 GB: minutos). el dueño, 2026-11-07:
    «agrega un botón que lo copie solo desde el disco»."""
    if COPIA["copiando"]:
        return "Ya se está copiando."
    if _valida(CARPETA):
        return f"Colibri ya está en este equipo ({CARPETA})."
    origen = origen_en_disco()
    if origen is None:
        return "No encontré Colibri en el disco portátil (Neutron-encuentro\\herramientas\\colibri). Conéctalo."
    destino = destino_propuesto(origen)
    if destino is None:
        return f"No hay un disco (que no sea C:) con {OCUPA_GB} GB libres para Colibri."
    COPIA.update(copiando=True, total_mb=_mb(origen), destino=str(destino), error="", listo=False)

    def copiar():
        global CARPETA
        try:
            r = subprocess.run(["robocopy", str(origen), str(destino), "/E", "/XO", "/XD", "datos", "logs",
                                "/XF", "*.log", "/R:1", "/W:1", "/NFL", "/NDL", "/NJH", "/NJS", "/NP"],
                               capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if r.returncode >= 8:   # robocopy: 0-7 es éxito
                COPIA["error"] = f"robocopy terminó con {r.returncode}"
            elif _valida(destino):
                CARPETA = destino
                COPIA["listo"] = True
        except OSError as e:
            COPIA["error"] = str(e)
        finally:
            COPIA["copiando"] = False

    threading.Thread(target=copiar, daemon=True).start()
    return f"Copiando Colibri a {destino} ({COPIA['total_mb'] / 1024:.0f} GB): tarda unos minutos."


def motor():
    versiones = sorted(p for p in CARPETA.glob("v*") if (p / "coli").is_file())
    return versiones[-1] if versiones else None


def modelos() -> list[str]:
    d = CARPETA / "modelos"
    return sorted(p.name for p in d.iterdir() if p.is_dir()) if d.is_dir() else []


def corriendo() -> bool:
    try:
        return local.get(f"http://127.0.0.1:{PUERTO}/v1/models", timeout=3).status_code == 200
    except httpx.HTTPError:
        return False


CUDA_MINIMO = 8.0   # README-CUDA de Colibri: su coli_cuda.dll corre en «compute capability» 8.0 o más (RTX 30/40/50)
NOMBRE_MOTOR = {"cuda": "CUDA", "vulkan": "Vulkan", "cpu": "solo CPU"}


def tarjeta() -> dict:
    """La NVIDIA de este equipo según nvidia-smi: {nombre, capacidad, vram_mb}; {} si no hay o no responde.
    Con varias, la de mayor «compute capability» (la que decide si el CUDA de Colibri corre)."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return {}
    try:
        r = subprocess.run([exe, "--query-gpu=name,compute_cap,memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return {}
    mejores = []
    for linea in (r.stdout or "").splitlines():
        partes = [x.strip() for x in linea.split(",")]
        if len(partes) < 3:
            continue
        try:
            mejores.append({"nombre": partes[0], "capacidad": float(partes[1]), "vram_mb": int(float(partes[2]))})
        except ValueError:
            continue
    return max(mejores, key=lambda t: t["capacidad"]) if mejores else {}


def motor_grafico(t: dict | None = None) -> str:
    """Con qué calcula Colibri en ESTE equipo: «cuda», «vulkan» o «cpu». Neutron se adapta a la tarjeta que haya
    (el dueño, 2026-11-10). En la oficina (T1000, capacidad 7.5) se arrancaba con CUDA a la fuerza: Colibri reservaba
    4,9 GB de VRAM, cada operación fallaba («no kernel image is available», 1.707 veces) y todo se calculaba en
    CPU. Su propia documentación manda esas tarjetas por Vulkan. Sin NVIDIA no se usa la gráfica integrada: en
    CPU va igual o mejor."""
    t = tarjeta() if t is None else t
    if not t:
        return "cpu"
    return "cuda" if t["capacidad"] >= CUDA_MINIMO else "vulkan"


def _python() -> list[str] | None:
    """El Python con que corre el lanzador de Colibri (`coli` es un script). Desde el código es el de Neutron;
    instalado con el .exe, sys.executable es Neutron.exe y hay que buscar el del equipo, como hace coli.cmd."""
    if not getattr(sys, "frozen", False):
        return [sys.executable]
    for comando in (["py", "-3"], ["python"], ["python3"]):
        exe = shutil.which(comando[0])
        if exe and "WindowsApps" not in exe:  # el «python» de la Tienda solo abre la Tienda
            return [exe, *comando[1:]]
    return None


def _como_arrancar(m: Path, grafico: str) -> tuple[list[str], dict]:
    """Los argumentos y el entorno de `coli serve` para cada motor gráfico. --auto-tier reparte los expertos
    entre VRAM, RAM y disco según lo que haya libre en ese momento."""
    if grafico == "cuda":
        # Dos tarjetas (portátil: AMD integrada y NVIDIA): CUDA solo ve la NVIDIA; Vulkan, que podría tomar la
        # AMD, queda apagado.
        return ["--gpu", "auto", "--auto-tier"], {"COLI_VULKAN": "0"}
    if grafico == "vulkan":
        # Sin --gpu (que exige CUDA): con COLI_VULKAN=1 el plan de Colibri elige la tarjeta dedicada.
        entorno = {"COLI_VULKAN": "1", "COLI_CUDA": "0"}
        if (m / "shaders").is_dir():
            entorno["COLI_VK_SHADERS"] = str(m / "shaders")
        return ["--auto-tier"], entorno
    return ["--gpu", "none", "--auto-tier"], {"COLI_VULKAN": "0"}


def arrancar(modelo: str = "") -> str:
    m = motor()
    if m is None:
        return f"Colibri no está en {CARPETA}"
    if corriendo():
        return f"Colibri ya corre en http://127.0.0.1:{PUERTO}"
    nombres = modelos()
    modelo = modelo or (nombres[0] if nombres else "")
    if modelo not in nombres:
        return f"No hay modelo «{modelo}» en {CARPETA / 'modelos'} (hay: {', '.join(nombres) or 'ninguno'})"
    python = _python()
    if python is None:
        return ("Colibri necesita Python 3 en este equipo (su lanzador es un programa de Python): instálalo desde "
                "python.org marcando «Add python.exe to PATH» y vuelve a encenderlo.")
    t = tarjeta()
    grafico = motor_grafico(t)
    extra, entorno = _como_arrancar(m, grafico)
    log = open(CARPETA / "colibri.log", "ab")
    args = [*python, str(m / "coli"), "serve", "--model", str(CARPETA / "modelos" / modelo),
            "--host", "127.0.0.1", "--port", str(PUERTO), *extra]
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP  # desprendido, como el broker
    datos = dict(cwd=m, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    datos["env"] = {**os.environ, **entorno}
    try:
        subprocess.Popen(args, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **datos)
    except OSError:
        subprocess.Popen(args, creationflags=flags, **datos)
    con = f"{NOMBRE_MOTOR[grafico]}" + (f" en {t['nombre']}" if t and grafico != "cpu" else "")
    return (f"Colibri arrancando con {modelo} ({con}) en http://127.0.0.1:{PUERTO} "
            f"(registro: {CARPETA / 'colibri.log'})")


def estado(procesos=None) -> dict:
    """Lo que muestra el panel (tarjeta «Tu equipo»): si está, si corre, con qué modelo, cuánta memoria usa
    su motor y si está trabajando ahora (su registro cambió en el último minuto). el dueño, 2026-11-07:
    «colibri necesitamos verlo en Neutron»."""
    import time
    import psutil
    m = motor()
    if m is None:
        copia = dict(COPIA)
        if copia["copiando"] and copia["destino"]:
            copia["copiado_mb"] = _mb(Path(copia["destino"]))
        origen = origen_en_disco()
        return {"instalado": False, "origen": str(origen) if origen else None, "copia": copia}
    motores = {p.name.lower() for p in m.glob("*.exe")}
    if procesos is None:
        procesos = list(psutil.process_iter(["name"]))
    mb = 0
    for p in procesos:
        if (p.info.get("name") or "").lower() in motores:
            try:
                mi = p.memory_info()
                mb += (getattr(mi, "private", 0) or mi.rss) / 2**20
            except (psutil.Error, OSError):
                pass
    modelo = ""
    vivo = False
    try:
        r = local.get(f"http://127.0.0.1:{PUERTO}/v1/models", timeout=2)
        vivo = r.status_code == 200
        modelo = (r.json().get("data") or [{}])[0].get("id", "") if vivo else ""
    except (httpx.HTTPError, ValueError):
        pass
    log = CARPETA / "colibri.log"
    trabajando = vivo and log.is_file() and time.time() - log.stat().st_mtime < 60
    t = tarjeta()
    return {"instalado": True, "corriendo": vivo, "modelo": modelo, "modelos": modelos(),
            "mb": round(mb), "trabajando": trabajando, "version": m.name,
            # con qué calcula en este equipo, para que se vea en el panel: «Vulkan en NVIDIA T1000 8GB»
            "grafico": motor_grafico(t), "tarjeta": t.get("nombre", ""), "vram_mb": t.get("vram_mb", 0),
            "falta_python": _python() is None}


def parar() -> str:
    m = motor()
    if m is None:
        return "Colibri no está instalado"
    python = _python()
    if python is None:
        return "No encuentro Python 3 en este equipo para detener Colibri: ciérralo desde el Administrador de tareas."
    r = subprocess.run([*python, str(m / "coli"), "stop"], cwd=m, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return (r.stdout or r.stderr).strip().splitlines()[-1] if (r.stdout or r.stderr).strip() else "parado"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Arranca Colibri solo en este equipo (127.0.0.1).")
    ap.add_argument("modelo", nargs="?", default="")
    ap.add_argument("--parar", action="store_true")
    a = ap.parse_args()
    print(parar() if a.parar else arrancar(a.modelo))
