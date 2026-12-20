"""Llevar a la carpeta real y migrar a productivo.

Migrar (recomendado por DeepSeek, ChatGPT y Nemotron, 2026-10-24):
1. Desde una copia LIMPIA del último commit del dueño (worktrees\\<p>-release-<versión>), no
   desde dev ni desde la carpeta con cambios sin commit.
2. Con su propio entorno (copia del .venv real, con uv).
3. El comando del perfil (migrar o, si no hay, compilar) corre en la jaula, con la memoria
   del perfil (memoria_mb) y sin red.
4. Los artefactos (perfil «artefactos») se guardan en releases\\<p>\\<versión>\\ con su
   SHA-256 y un manifiesto: commit, cambios desde la versión anterior, salida del comando.
5. Se marca el commit con la etiqueta neutron/release-<versión> y esa pasa a ser la
   versión actual. Las anteriores se conservan: volver a una es marcarla como actual y
   reinstalar su artefacto (Neutron no instala nada solo).
Migrar lo decide el dueño (botón del panel); Claude solo lo prepara.
"""

import hashlib
import json
import shutil
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from . import aislamiento, jaula, registro
from .config import RELEASES, WORKTREES
from .privacidad import carpeta_existe, proyectos
from . import procesos

ARTEFACTOS_POR_DEFECTO = "dist/*.exe; dist/*.zip; dist/*.msi"


def _conf(proyecto: str) -> dict:
    conf = proyectos().get(proyecto)
    if not conf:
        raise ValueError(f"No hay un proyecto «{proyecto}» registrado.")
    if not carpeta_existe(conf["ruta_abs"]):
        raise ValueError(f"La carpeta de «{proyecto}» no está en este equipo (¿disco desconectado?): {conf['ruta_abs']}")
    if not Path(conf["ruta_abs"], ".git").exists():
        raise ValueError(f"«{proyecto}» no es un repositorio git.")
    return conf


def _carpeta(proyecto: str) -> Path:
    return RELEASES / proyecto


def versiones(proyecto: str) -> list[dict]:
    """Las versiones migradas, de la más nueva a la más vieja."""
    d = _carpeta(proyecto)
    salida = []
    for m in sorted(d.glob("*/manifiesto.json"), reverse=True) if d.is_dir() else []:
        try:
            v = json.loads(m.read_text(encoding="utf-8"))
        except ValueError:
            continue
        v.setdefault("artefactos", [])  # las de tipo carpeta traen «archivos» en vez de artefactos
        v.setdefault("cambios", [])
        salida.append(v)
    return salida


def actual(proyecto: str) -> str | None:
    try:
        return json.loads((_carpeta(proyecto) / "actual.json").read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError):
        return None


def _ultimo_commit_migrado(proyecto: str) -> str | None:
    # Una publicación que volvió atrás (salud fallida) o que se deshizo no cuenta como lo que está en producción.
    return next((v["commit"] for v in versiones(proyecto) if v.get("estado") not in ("revertida", "deshecha")), None)


def _ultima_traida(proyecto: str) -> dict | None:
    """Lo último que llegó al proyecto y se puede deshacer (para «↩ Volver a la versión anterior»)."""
    from . import deshacer
    try:
        return deshacer.ultima_traida(proyecto)
    except Exception:  # noqa: BLE001 — sin esto, el panel sigue
        return None


def estado(proyecto: str) -> dict:
    """Todo lo que el panel muestra de un proyecto: dev, cambios desde la última versión y versiones."""
    conf = _conf(proyecto)
    repo = conf["ruta_abs"]
    previo = _ultimo_commit_migrado(proyecto)
    rango = f"{previo}..HEAD" if previo else "HEAD"
    cambios = [l for l in aislamiento._git(repo, "log", "--no-merges", "--format=%h %s", "-n", "30", rango,
                                           revisar=False).splitlines() if l]
    migrando = _carpeta(proyecto) / "_migrando.json"
    return {
        "proyecto": proyecto, "rama": aislamiento.rama_actual(repo),
        "dev": aislamiento.pendiente_en_dev(repo), "tiene_dev": aislamiento.ruta_dev(proyecto).exists(),
        "sin_commit": aislamiento._cambios(repo), "cambios_desde_ultima": cambios,
        "perfil": {k: conf.get(k, "") for k in ("verificacion", "entorno", "compilar", "migrar", "artefactos", "memoria_mb",
                                                 "publicar_tipo", "produccion_ruta", "incluir", "excluir", "reiniciar",
                                                 "salud", "probar")},
        "tareas_en_dev": list(aislamiento.tareas_en_dev(repo).values()), "ruta_dev": str(aislamiento.ruta_dev(proyecto)),
        "carpeta": repo, "funcionando": funcionando(proyecto), "ultima_traida": _ultima_traida(proyecto),
        "probar": (json.loads((_carpeta(proyecto) / PROBAR).read_text(encoding="utf-8"))
                   if (_carpeta(proyecto) / PROBAR).exists() else None),
        "versiones": versiones(proyecto), "actual": actual(proyecto),
        "migrando": json.loads(migrando.read_text(encoding="utf-8")) if migrando.exists() else None,
        "ultimo_error": (json.loads((_carpeta(proyecto) / "_ultimo_error.json").read_text(encoding="utf-8"))
                         if (_carpeta(proyecto) / "_ultimo_error.json").exists() else None),
    }


def llevar(proyecto: str, commit: bool = True) -> dict:
    """Dev → carpeta real del proyecto («Traer a mi proyecto»). Por defecto hace el commit, con un
    mensaje que dice qué tareas trae (decisión del dueño, 2026-10-26: hacer el commit a mano se olvida).
    Si el proyecto ya tenía algo preparado (staged), no mezcla: deja todo preparado
    sin commit y lo dice. Cada tarea traída queda con su commit_proyecto y un «📍 dónde quedó»."""
    repo = _conf(proyecto)["ruta_abs"]
    pendientes = aislamiento.tareas_en_dev(repo)  # {número: título}, con los títulos de los commits
    preparados = [a for a in aislamiento._git(repo, "diff", "--cached", "--name-only", revisar=False).splitlines() if a]
    archivos = aislamiento.llevar_al_proyecto(repo, proyecto)
    con = registro.conectar()
    # Solo se marcan las tareas de ESTE equipo cuyo título coincide (los números de otro equipo son otros).
    tareas = sorted(tid for tid, titulo in pendientes.items()
                    if (registro.tarea(con, tid) or {}).get("titulo", "").strip()[:40] == titulo.strip()[:40])
    hecho, nota = None, ""
    if commit and not preparados:
        lineas = [f"- {t if len(t) <= 100 else t[:99] + '…'}" for t in pendientes.values()]
        mensaje = ("Neutron: trae a tu proyecto lo revisado en la zona de pruebas\n\n"
                   + ("\n".join(lineas) + "\n\n" if lineas else "") + f"Archivos: {', '.join(archivos)[:800]}")
        r = procesos.correr(["git", "-C", repo, "commit", "-q", "-m", mensaje], capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        if r.returncode != 0 and "who you are" in (r.stderr + r.stdout):  # equipo sin identidad de git
            r = procesos.correr(["git", "-C", repo, *aislamiento.AUTOR, "commit", "-q", "-m", mensaje],
                               capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode == 0:
            hecho = aislamiento._git(repo, "rev-parse", "HEAD").strip()
        else:
            nota = f"No se pudo hacer el commit ({(r.stderr or r.stdout).strip()[:200]}): quedó preparado."
    elif commit:
        nota = (f"Ya tenías cambios preparados ({', '.join(preparados[:5])}): para no mezclarlos, "
                "lo traído también quedó preparado, sin commit. Haz tú el commit.")
    for tid in tareas:
        if hecho:
            registro.actualizar_tarea(con, tid, commit_proyecto=hecho)
        registro.evento(con, tid, f"📍 quedó en tu proyecto: {repo}"
                        + (f" (commit {hecho[:7]})" if hecho else " (cambios preparados, sin commit)"))
    return {"archivos": archivos, "commit": hecho, "tareas": tareas, "carpeta": repo, "nota": nota}


PROBAR = "_probar.json"  # el último «Probar» de la zona de pruebas, por proyecto


def probar_dev(proyecto: str) -> dict:
    """«▶ Probar» la zona de pruebas (dev): corre la verificación ahí, en la jaula, y deja el resultado
    claro: correcto, falló o no verificado (sin comando). Si el perfil tiene «probar» (la app de pruebas,
    p. ej. en otro puerto), la abre en su propia ventana, en la carpeta de dev: con su propio .env y
    puerto, nunca los de producción. Lento (los tests): el panel lo llama en segundo plano."""
    conf = _conf(proyecto)
    dev = aislamiento.asegurar_dev(conf["ruta_abs"], proyecto)  # al día con el proyecto antes de probar
    _carpeta(proyecto).mkdir(parents=True, exist_ok=True)
    marca = _carpeta(proyecto) / PROBAR
    comando = (conf.get("verificacion") or "").strip()
    resultado = {"fecha": datetime.now().isoformat(timespec="seconds"), "carpeta": str(dev), "comando": comando,
                 "estado": "no_verificado", "salida": "El proyecto no tiene comando de verificación en su perfil."}
    if comando:
        marca.write_text(json.dumps(resultado | {"estado": "corriendo", "salida": ""}, ensure_ascii=False), encoding="utf-8")
        try:
            r = jaula.Jaula(conf.get("memoria_mb")).correr(comando, dev, jaula.entorno(f"probar-{proyecto}"), 900)
        finally:
            jaula.limpiar(f"probar-{proyecto}")
        resultado |= {"estado": "tiempo" if r["vencio"] else ("correcto" if r["codigo"] == 0 else "fallo"),
                      "codigo": r["codigo"], "segundos": r["segundos"], "salida": r["salida"][-4000:]}
    app = (conf.get("probar") or "").strip()
    if app:
        from .publicar_carpeta import en_carpeta  # «iniciar_dev.bat» con su ruta completa (cmd no busca en la carpeta)
        procesos.lanzar(en_carpeta(app, dev), shell=True, cwd=dev,
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
        resultado["app"] = f"Se abrió la app de pruebas en su propia ventana: {app}"
    marca.write_text(json.dumps(resultado, ensure_ascii=False), encoding="utf-8")
    return resultado


def probar_en_fondo(proyecto: str) -> None:
    _conf(proyecto)
    threading.Thread(target=lambda: _proteger(probar_dev, proyecto), daemon=True, name=f"probar-{proyecto}").start()


def _proteger(funcion, proyecto: str) -> None:
    try:
        funcion(proyecto)
    except Exception as e:  # que el panel lo vea, en vez de un hilo que muere en silencio
        (_carpeta(proyecto) / PROBAR).write_text(json.dumps(
            {"fecha": datetime.now().isoformat(timespec="seconds"), "estado": "fallo", "salida": str(e)[-2000:]},
            ensure_ascii=False), encoding="utf-8")


def publicar_en_fondo(proyecto: str, origen: str = "") -> None:
    """Publicar (tipo carpeta) sin bloquear a quien lo pidió: el resultado queda en las versiones y,
    si falla, en _ultimo_error.json (el panel lo muestra). Lo usa «Por aprobar» con un clic."""
    from . import publicar_carpeta  # aquí: el publicador de carpetas es un módulo aparte (crítica de ChatGPT)
    _carpeta(proyecto).mkdir(parents=True, exist_ok=True)

    def tarea():
        try:
            publicar_carpeta.publicar(proyecto)
        except Exception as e:
            (_carpeta(proyecto) / "_ultimo_error.json").write_text(json.dumps(
                {"version": f"publicar ({origen})" if origen else "publicar", "error": str(e)[-3000:],
                 "fecha": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False), encoding="utf-8")
    threading.Thread(target=tarea, daemon=True, name=f"publicar-{proyecto}").start()


def funcionando(proyecto: str) -> dict | None:
    """Lo que está en producción ahora: la versión actual con su fecha y dónde vive."""
    v = actual(proyecto)
    if not v:
        return None
    try:
        m = json.loads((_carpeta(proyecto) / v / "manifiesto.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return {"version": v, "fecha": m.get("fecha"), "commit": m.get("commit"), "tipo": m.get("tipo", "instalable"),
            "destino": m.get("destino") or str(_carpeta(proyecto) / v), "salud": m.get("salud"), "estado": m.get("estado")}


def _sha256(archivo: Path) -> str:
    h = hashlib.sha256()
    with open(archivo, "rb") as f:
        for trozo in iter(lambda: f.read(1 << 20), b""):
            h.update(trozo)
    return h.hexdigest()


def migrar(proyecto: str, tiempo_max_s: int = 3600) -> dict:
    """Compila desde una copia limpia del último commit y guarda la versión. Lento: minutos."""
    conf = _conf(proyecto)
    repo = conf["ruta_abs"]
    comando = (conf.get("migrar") or conf.get("compilar") or "").strip()
    if not comando:
        raise ValueError(f"El perfil de «{proyecto}» no dice cómo compilar ni migrar: complétalo en Proyectos.")
    commit = aislamiento._git(repo, "rev-parse", "HEAD").strip()
    version = f"{datetime.now():%Y%m%d-%H%M%S}-{commit[:7]}"
    destino = _carpeta(proyecto) / version
    marca = _carpeta(proyecto) / "_migrando.json"
    _carpeta(proyecto).mkdir(parents=True, exist_ok=True)
    (_carpeta(proyecto) / "_ultimo_error.json").unlink(missing_ok=True)
    marca.write_text(json.dumps({"version": version, "inicio": datetime.now().isoformat(timespec="seconds"),
                                 "comando": comando}), encoding="utf-8")
    copia = WORKTREES / f"{proyecto}-release-{version}"
    try:
        aislamiento._git(repo, "worktree", "add", "-q", "--detach", str(copia), commit)
        env = aislamiento.preparar_entorno(repo, copia, conf.get("entorno", ""))
        r = jaula.Jaula(conf.get("memoria_mb")).correr(comando, copia, jaula.entorno(f"release-{proyecto}"), tiempo_max_s)
        if r["vencio"] or r["codigo"] != 0:
            raise RuntimeError(("Se pasó del tiempo" if r["vencio"] else f"El comando terminó con código {r['codigo']}")
                               + f". Final de la salida:\n{r['salida'][-2500:]}")
        patrones = [p.strip() for p in (conf.get("artefactos") or ARTEFACTOS_POR_DEFECTO).split(";") if p.strip()]
        encontrados = sorted({f for p in patrones for f in copia.glob(p) if f.is_file()})
        if not encontrados:
            raise RuntimeError(f"Compiló, pero no encontró artefactos en {'; '.join(patrones)}. "
                               "Ajusta «artefactos» en el perfil.")
        destino.mkdir(parents=True)
        artefactos = []
        for f in encontrados:
            shutil.copy2(f, destino / f.name)
            artefactos.append({"nombre": f.name, "bytes": f.stat().st_size, "sha256": _sha256(destino / f.name)})
        previo = _ultimo_commit_migrado(proyecto)
        cambios = [l for l in aislamiento._git(repo, "log", "--no-merges", "--format=%h %s",
                                               f"{previo}..{commit}" if previo else commit, "-n", "50",
                                               revisar=False).splitlines() if l]
        manifiesto = {"version": version, "proyecto": proyecto, "commit": commit, "fecha": datetime.now().isoformat(timespec="seconds"),
                      "comando": comando, "entorno": env["modo"], "segundos": r["segundos"], "artefactos": artefactos,
                      "cambios": cambios, "salida_final": r["salida"][-3000:]}
        (destino / "manifiesto.json").write_text(json.dumps(manifiesto, ensure_ascii=False, indent=2), encoding="utf-8")
        aislamiento._git(repo, "tag", f"neutron/release-{version}", commit, revisar=False)
        marcar_actual(proyecto, version)
        return manifiesto
    except Exception as e:
        (_carpeta(proyecto) / "_ultimo_error.json").write_text(
            json.dumps({"version": version, "error": str(e)[-3000:], "fecha": datetime.now().isoformat(timespec="seconds")},
                       ensure_ascii=False), encoding="utf-8")
        raise
    finally:
        marca.unlink(missing_ok=True)
        jaula.limpiar(f"release-{proyecto}")
        if copia.exists():
            aislamiento.descartar(repo, str(copia), "")


def migrar_en_fondo(proyecto: str) -> str:
    """Para el panel: arranca la migración y vuelve. El estado se ve en estado(proyecto)."""
    _conf(proyecto)
    if (_carpeta(proyecto) / "_migrando.json").exists():
        raise ValueError(f"Ya hay una migración de «{proyecto}» en curso.")

    def tarea():
        try:
            migrar(proyecto)
        except Exception:  # queda en _ultimo_error.json
            pass
    threading.Thread(target=tarea, daemon=True, name=f"migrar-{proyecto}").start()
    return "en curso"


def marcar_actual(proyecto: str, version: str) -> dict:
    """La versión de producción (también para volver a una anterior: rollback)."""
    manifiesto = _carpeta(proyecto) / version / "manifiesto.json"
    if not manifiesto.is_file():
        raise ValueError(f"No existe la versión {version} de «{proyecto}».")
    (_carpeta(proyecto) / "actual.json").write_text(json.dumps({"version": version}), encoding="utf-8")
    return json.loads(manifiesto.read_text(encoding="utf-8"))


def carpeta_version(proyecto: str, version: str) -> Path:
    d = _carpeta(proyecto) / version
    if not (d / "manifiesto.json").is_file():
        raise ValueError(f"No existe la versión {version} de «{proyecto}».")
    return d
