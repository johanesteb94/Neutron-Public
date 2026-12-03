"""Deshacer (regla 12 de desarrollo seguro): revertir lo que una tarea trajo al proyecto, con el
sí del dueño. La vista previa avisa si ese commit trajo otras tareas y se niega si hay cambios
sin commit en esos archivos."""

import subprocess

import pytest

from puente import aislamiento, deshacer, laboratorio, privacidad, produccion, registro


def _git(carpeta, *args):
    return subprocess.run(["git", "-C", str(carpeta), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True, encoding="utf-8").stdout


@pytest.fixture
def proyecto(tmp_path, monkeypatch):
    """Un proyecto git registrado como «p», con datos, worktrees y versiones en tmp_path."""
    repo = tmp_path / "proyecto"
    repo.mkdir()
    (repo / "a.py").write_text("x = 1\n", encoding="utf-8")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Dueño")
    _git(repo, "config", "user.email", "dueno" + "@" + "ejemplo.org")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "inicial")
    conf = {"p": {"ruta": str(repo), "ruta_abs": str(repo), "privacidad": "permite_nube"}}
    for modulo in (privacidad, produccion, laboratorio):
        monkeypatch.setattr(modulo, "proyectos", lambda: conf)
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(aislamiento, "WORKTREES", tmp_path / "worktrees")
    monkeypatch.setattr(aislamiento, "CACHE_UV", tmp_path / "cache-uv")
    monkeypatch.setattr(produccion, "RELEASES", tmp_path / "releases")
    return repo


def _tarea(repo, titulo="Agregar b", llevar=0):
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo=titulo, ejecutor="deepseek",
                               modelo="deepseek/x", directorio=str(repo))
    w = aislamiento.crear(str(repo), "p", tid)
    registro.actualizar_tarea(con, tid, repo=str(repo), directorio=w["directorio"], rama=w["rama"], base=w["base"],
                              modo="desarrollo", estado="por_revisar", llevar=llevar)
    return tid, w


def _llevar_como_commit(repo, *tids):
    """Como produccion.llevar: un commit en el proyecto y las tareas marcadas con su commit_proyecto."""
    archivos = []
    for tid in tids:
        nombre = f"t{tid}.py"
        (repo / nombre).write_text(f"hecho = {tid}\n", encoding="utf-8")
        archivos.append(nombre)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Neutron: trae a tu proyecto lo revisado\n\n"
                                     + "\n".join(f"- tarea {tid}" for tid in tids))
    sha = _git(repo, "rev-parse", "HEAD").strip()
    con = registro.conectar()
    for tid in tids:
        registro.actualizar_tarea(con, tid, commit_proyecto=sha)
    return sha


def test_aplicar_revierte_los_archivos_y_deja_el_evento(proyecto):
    tid, _ = _tarea(proyecto)
    sha = _llevar_como_commit(proyecto, tid)

    v = deshacer.vista_previa(tid)
    assert v["commit_proyecto"] == sha and f"t{tid}.py" in v["archivos"] and "t" + str(tid) + ".py" in v["diffstat"]

    r = deshacer.aplicar(tid)

    assert r["ok"] and r["commit"] == sha[:7]
    assert not (proyecto / f"t{tid}.py").exists()
    assert _git(proyecto, "status", "--porcelain") == ""
    eventos = registro.eventos(registro.conectar(), tid)
    assert any("↩ deshecha en tu proyecto (commit " + sha[:7] + " → vuelta" in e["texto"] for e in eventos)


def test_no_deshace_si_esos_archivos_tienen_cambios_sin_commit(proyecto):
    tid, _ = _tarea(proyecto)
    _llevar_como_commit(proyecto, tid)
    (proyecto / f"t{tid}.py").write_text("cambio = 'del dueño'\n", encoding="utf-8")

    with pytest.raises(ValueError, match="no se deshace"):
        deshacer.aplicar(tid)

    assert (proyecto / f"t{tid}.py").read_text(encoding="utf-8") == "cambio = 'del dueño'\n"


def test_la_vista_previa_avisa_si_el_mismo_commit_trajo_otras_tareas(proyecto):
    una, _ = _tarea(proyecto, titulo="Agregar b")
    otra, _ = _tarea(proyecto, titulo="Agregar c")
    _llevar_como_commit(proyecto, una, otra)

    v = deshacer.vista_previa(una)

    assert [o["id"] for o in v["otras_tareas"]] == [otra]
    assert "también se deshacen" in v["nota"] and f"#{otra}" in v["nota"]


def test_sin_commit_proyecto_dice_que_no_llego_y_ofrece_descartar(proyecto):
    tid, _ = _tarea(proyecto)

    v = deshacer.vista_previa(tid)

    assert v["commit_proyecto"] is None
    assert "no llegó a tu proyecto" in v["nota"] and "descartar_tarea" in v["nota"]


def test_la_herramienta_del_mcp_pide_aprobacion_y_no_revierte(proyecto, monkeypatch):
    import anyio
    import servidor_mcp

    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    tid, _ = _tarea(proyecto)
    sha = _llevar_como_commit(proyecto, tid)

    salida = anyio.run(servidor_mcp.deshacer_tarea, tid)

    assert "queda en Por aprobar" in salida
    assert (proyecto / f"t{tid}.py").exists()  # no revirtió nada por su cuenta
    assert _git(proyecto, "rev-parse", "HEAD").strip() == sha
    con = registro.conectar()
    pendientes = registro.aprobaciones(con, solo_pendientes=True)
    mía = [a for a in pendientes if a["tarea_id"] == tid]
    assert len(mía) == 1 and mía[0]["opciones"] == ["Deshacer", "No"]
    assert registro.aprobacion(con, mía[0]["id"])["accion"] == {"tipo": "deshacer", "tarea": tid, "que_fallo": ""}


def test_ultima_traida_es_la_mas_nueva_y_salta_las_deshechas(proyecto):
    una, _ = _tarea(proyecto, titulo="Agregar b")
    _llevar_como_commit(proyecto, una)
    otra, _ = _tarea(proyecto, titulo="Agregar c")
    _llevar_como_commit(proyecto, otra)

    assert deshacer.ultima_traida("p")["tarea"] == otra
    deshacer.aplicar(otra)
    assert deshacer.ultima_traida("p")["tarea"] == una     # la deshecha ya no cuenta: la anterior es la última
    deshacer.aplicar(una)
    assert deshacer.ultima_traida("p") is None


def test_volver_atras_con_que_fallo_queda_en_commit_bitacora_y_leccion(proyecto, monkeypatch):
    from puente import lecciones
    guardadas = []
    monkeypatch.setattr(lecciones, "agregar", lambda proyecto, texto, origen, tarea=None, **k:
                        guardadas.append((proyecto, texto, origen, tarea)) or True)
    tid, _ = _tarea(proyecto, titulo="Nuevo menú")
    _llevar_como_commit(proyecto, tid)

    r = deshacer.aplicar(tid, "el menú tapa el botón de guardar en el celular")

    mensaje = _git(proyecto, "log", "-1", "--format=%B")
    assert "vuelve a la versión anterior" in mensaje and "Qué falló en la nueva: el menú tapa" in mensaje
    assert r["leccion"] and guardadas == [("p", "Se volvió atrás «Nuevo menú» porque: el menú tapa el botón de "
                                                "guardar en el celular", "vuelta atrás", tid)]
    eventos = [e["texto"] for e in registro.eventos(registro.conectar(), tid)]
    assert any("qué falló: el menú tapa" in e for e in eventos)
    assert _git(proyecto, "status", "--porcelain") == ""


def test_la_herramienta_sin_tarea_usa_lo_ultimo_traido_del_proyecto(proyecto, monkeypatch):
    import anyio
    import servidor_mcp

    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    tid, _ = _tarea(proyecto)
    _llevar_como_commit(proyecto, tid)

    salida = anyio.run(lambda: servidor_mcp.deshacer_tarea(proyecto="p", que_fallo="no abre la app"))

    assert f"deshacer la tarea {tid}" in salida and "Qué falló: no abre la app" in salida
    con = registro.conectar()
    [a] = [a for a in registro.aprobaciones(con, solo_pendientes=True) if a["tarea_id"] == tid]
    assert registro.aprobacion(con, a["id"])["accion"]["que_fallo"] == "no abre la app"
