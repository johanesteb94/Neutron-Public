"""Que se vea lo que hace Neutron (pedido del dueño, 2026-10-26): en qué estación está cada tarea,
«Traer a mi proyecto» con commit y la casilla «cuando esté revisado, déjalo en mi proyecto»."""

import subprocess
from pathlib import Path

import pytest

from puente import aislamiento, laboratorio, privacidad, produccion, registro


def _git(carpeta, *args):
    return subprocess.run(["git", "-C", str(carpeta), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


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
    (Path(w["directorio"]) / f"t{tid}.py").write_text(f"hecho = {tid}\n", encoding="utf-8")
    return tid, w


def test_la_tarea_recorre_las_estaciones_y_dice_donde_esta(proyecto):
    tid, w = _tarea(proyecto)
    u = laboratorio.ubicacion(tid)
    assert u["estacion"] == "en_pruebas" and u["carpeta"] == w["directorio"] and "Sirve" in u["siguiente"]

    laboratorio.integrar(tid)
    u = laboratorio.ubicacion(tid)
    assert u["estacion"] == "listo" and u["carpeta"].endswith("p-dev")
    assert set(aislamiento.tareas_en_dev(str(proyecto))) == {tid} and aislamiento.tareas_en_dev(str(proyecto))[tid] == "Agregar b"

    r = produccion.llevar("p")
    assert r["commit"] and r["tareas"] == [tid] and f"t{tid}.py" in r["archivos"]
    assert "- Agregar b" in _git(proyecto, "log", "-1", "--format=%B")  # dice qué trae, por título (el número es de cada equipo)
    assert _git(proyecto, "status", "--porcelain") == ""                        # con commit: nada colgando
    u = laboratorio.ubicacion(tid)
    assert u["estacion"] == "en_proyecto" and u["carpeta"] == str(proyecto)
    assert any("📍 quedó en tu proyecto" in e["texto"] for e in registro.eventos(registro.conectar(), tid))


def test_traer_no_mezcla_lo_que_ya_tenias_preparado(proyecto):
    tid, _ = _tarea(proyecto)
    laboratorio.integrar(tid)
    (proyecto / "mio.py").write_text("trabajo = 'del dueño'\n", encoding="utf-8")
    _git(proyecto, "add", "mio.py")
    r = produccion.llevar("p")
    assert r["commit"] is None and "no mezclarlos" in r["nota"]
    preparados = _git(proyecto, "diff", "--cached", "--name-only").split()
    assert set(preparados) == {"mio.py", f"t{tid}.py"}


def test_la_casilla_la_trae_sola_al_marcarla_sirve(proyecto):
    tid, _ = _tarea(proyecto, llevar=1)
    registro.actualizar_tarea(registro.conectar(), tid, estado="correcta")
    laboratorio.llevar_si_pidio(tid)
    assert laboratorio.ubicacion(tid)["estacion"] == "en_proyecto"
    assert (proyecto / f"t{tid}.py").exists() and registro.tarea(registro.conectar(), tid)["commit_proyecto"]


def test_sin_la_casilla_se_queda_esperando(proyecto):
    tid, _ = _tarea(proyecto, llevar=0)
    laboratorio.llevar_si_pidio(tid)
    assert laboratorio.ubicacion(tid)["estacion"] == "en_pruebas"


def test_una_consulta_no_tiene_estacion_y_una_descartada_lo_dice(proyecto):
    con = registro.conectar()
    consulta = registro.nueva_tarea(con, proyecto="p", tipo="consulta", titulo="¿qué es?", ejecutor="nvidia")
    assert laboratorio.ubicacion(consulta) is None
    tid, _ = _tarea(proyecto)
    laboratorio.descartar(tid)
    assert laboratorio.ubicacion(tid)["estacion"] == "descartada"


def test_un_commit_de_otro_equipo_con_el_mismo_numero_no_es_mi_tarea(proyecto):
    """En la oficina, la tarea 34 era otra que la «tarea 34» de un commit hecho en el portátil."""
    tid, _ = _tarea(proyecto, titulo="Agregar b")
    laboratorio.integrar(tid)
    registro.actualizar_tarea(registro.conectar(), tid, titulo="Otra cosa con el mismo número")
    assert laboratorio.ubicacion(tid)["estacion"] == "en_proyecto"  # no la confunde con la del commit
    assert produccion.llevar("p")["tareas"] == []                  # ni le pone un commit que no es suyo


def test_por_aprobar_con_un_clic_publica_solo_con_la_primera_opcion(proyecto, monkeypatch):
    """Claude u OpenCode piden publicar; el dueño aprueba en el panel y Neutron publica. «Todavía no» no hace nada."""
    from fastapi.testclient import TestClient
    from puente import panel
    publicados = []
    monkeypatch.setattr(produccion, "publicar_en_fondo", lambda p, origen="": publicados.append((p, origen)))
    con = registro.conectar()
    c = TestClient(panel.app)
    for decision, esperado in (("Todavía no", []), ("Publicar ahora", [("p", "aprobación {}")])):
        aid = registro.pedir_aprobacion(con, titulo="Publicar p", detalle="…", opciones=["Publicar ahora", "Todavía no"],
                                        proyecto="p", accion={"tipo": "publicar", "proyecto": "p"})
        r = c.post(f"/api/aprobaciones/{aid}", json={"decision": decision}, headers={"X-Orq": "1"})
        assert r.status_code == 200
        assert publicados == [(p, o.format(aid)) for p, o in esperado]
        publicados.clear()
    # Una aprobación sin acción (la de siempre) solo registra la decisión.
    aid = registro.pedir_aprobacion(con, titulo="¿git push?", detalle="", opciones=["Sí", "No"])
    assert c.post(f"/api/aprobaciones/{aid}", json={"decision": "Sí"}, headers={"X-Orq": "1"}).json() == {"ok": True}
    assert publicados == [] and registro.aprobacion(con, aid)["accion"] is None


def test_pendientes_es_un_renglon_por_tarea(proyecto, monkeypatch):
    """Ahorro de tokens (2026-10-28): pendientes() traía el paquete entero de cada una (27 000
    caracteres con 8). Ahora un renglón; el paquete, con estado_tarea(n) o detalle=True."""
    import anyio
    import servidor_mcp
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    tid, _ = _tarea(proyecto, titulo="Agregar b")
    corto = anyio.run(servidor_mcp.pendientes)
    assert f"#{tid} por_revisar" in corto and "«Agregar b»" in corto and "estado_tarea(n)" in corto
    assert "Bitácora" not in corto
    assert "Bitácora" in anyio.run(servidor_mcp.pendientes, True)


def test_lo_ya_llevado_no_frena_las_tareas_si_despues_cambian_esas_lineas(proyecto, monkeypatch):
    """2026-11-06: llevar pasa dev como un solo commit (squash). Claude cambió en main las mismas líneas de
    encuentro.py que trajo la tarea 232, y la siguiente tarea no pudo ni empezar: traer main a dev chocaba."""
    monkeypatch.setattr(aislamiento, "preparar_entorno", lambda repo, destino, comando="": {"modo": "uv"})
    d = aislamiento.asegurar_dev(str(proyecto), "p")
    (d / "a.py").write_text("x = 2  # de la tarea\n", encoding="utf-8")
    _git(d, "commit", "-q", "-am", "tarea integrada en dev")
    aislamiento.llevar_al_proyecto(str(proyecto), "p")
    _git(proyecto, "commit", "-q", "-m", "Traer a mi proyecto")
    (proyecto / "a.py").write_text("x = 3  # Claude lo corrigió después\n", encoding="utf-8")
    _git(proyecto, "commit", "-q", "-am", "corrección en el proyecto")
    aislamiento.asegurar_dev(str(proyecto), "p")  # antes: RuntimeError «hay conflictos»
    assert (d / "a.py").read_text(encoding="utf-8") == "x = 3  # Claude lo corrigió después\n"
    assert aislamiento.pendiente_en_dev(str(proyecto)) == {"commits": [], "archivos": []}


def test_dev_con_algo_sin_llevar_no_se_pierde(proyecto, monkeypatch):
    monkeypatch.setattr(aislamiento, "preparar_entorno", lambda repo, destino, comando="": {"modo": "uv"})
    d = aislamiento.asegurar_dev(str(proyecto), "p")
    (d / "b.py").write_text("y = 1\n", encoding="utf-8")
    _git(d, "add", "b.py")
    _git(d, "commit", "-q", "-m", "tarea integrada, todavía sin llevar")
    (proyecto / "a.py").write_text("x = 5\n", encoding="utf-8")
    _git(proyecto, "commit", "-q", "-am", "cambio del dueño")
    aislamiento.asegurar_dev(str(proyecto), "p")  # se fusiona como siempre: lo de dev se queda
    assert (d / "b.py").exists() and (d / "a.py").read_text(encoding="utf-8") == "x = 5\n"


def test_dev_que_llega_sin_venv_lo_recupera(proyecto, monkeypatch):
    """2026-10-28: la carpeta copiada desde la memoria traía dev sin .venv. venv_sano() da «sano» si no
    hay .venv (nada que reparar), y al integrar la verificación decía «no encuentra la ruta»."""
    hechos = []

    def entorno_falso(repo, destino, comando=""):
        hechos.append(str(destino))
        (Path(destino) / ".venv" / "Scripts").mkdir(parents=True, exist_ok=True)
        return {"modo": "uv"}
    monkeypatch.setattr(aislamiento, "preparar_entorno", entorno_falso)
    (proyecto / ".venv").mkdir()  # el proyecto sí tiene entorno
    d = aislamiento.asegurar_dev(str(proyecto), "p")
    assert hechos == [str(d)]
    import shutil
    shutil.rmtree(d / ".venv")  # llegó copiado sin él
    aislamiento.asegurar_dev(str(proyecto), "p")
    assert hechos == [str(d), str(d)] and (d / ".venv").is_dir()
