"""Integrar y esperar frenan mientras la verificación de la tarea sigue corriendo (tablero #80,
parte 2). delegar_correr deja la tarea «por revisar» y solo después corre su verificación completa
(5-9 min): en esa ventana no se debe integrar ni dar por terminada la espera."""

import subprocess
from datetime import datetime, timedelta

import pytest

from puente import aislamiento, laboratorio, privacidad, produccion, registro


def _git(carpeta, *args):
    return subprocess.run(["git", "-C", str(carpeta), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                          check=True, capture_output=True, text=True).stdout


@pytest.fixture
def proyecto(tmp_path, monkeypatch):
    """Un proyecto git registrado como «p», con datos y worktrees en tmp_path (como test_donde)."""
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


def _tarea(repo):
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="Agregar b", ejecutor="deepseek",
                               modelo="deepseek/x", directorio=str(repo))
    w = aislamiento.crear(str(repo), "p", tid)
    registro.actualizar_tarea(con, tid, repo=str(repo), directorio=w["directorio"], rama=w["rama"], base=w["base"],
                              modo="desarrollo", estado="por_revisar")
    return tid, w


def _corrida(tid, estado="corriendo", hace_s=10):
    """Una corrida de la tarea con el `inicio` hace `hace_s` segundos (ISO de registro.ahora())."""
    con = registro.conectar()
    cid = registro.nueva_corrida(con, tid, ".venv\\Scripts\\python.exe -m pytest -q")
    inicio = (datetime.now() - timedelta(seconds=hace_s)).isoformat(timespec="seconds")
    registro.actualizar_corrida(con, cid, inicio=inicio, estado=estado)
    return cid


def test_integrar_frena_si_la_verificacion_sigue_corriendo(proyecto, monkeypatch):
    tid, _ = _tarea(proyecto)
    _corrida(tid, estado="corriendo", hace_s=10)
    llamados = []
    monkeypatch.setattr(aislamiento, "integrar_en_dev", lambda *a, **k: llamados.append(a) or [])
    with pytest.raises(ValueError, match="esperar_tarea"):
        laboratorio.integrar(tid)
    assert llamados == []  # no llegó a tocar dev


def test_integrar_ignora_una_corrida_colgada(proyecto, monkeypatch):
    tid, _ = _tarea(proyecto)
    _corrida(tid, estado="corriendo", hace_s=2 * 3600)  # colgada por un cierre de la app
    llamados = []
    monkeypatch.setattr(aislamiento, "integrar_en_dev", lambda *a, **k: llamados.append(a) or [])
    laboratorio.integrar(tid)
    assert llamados  # no se frenó por la corrida vieja


def test_integrar_sigue_igual_con_la_corrida_terminada(proyecto, monkeypatch):
    for estado in ("paso", "fallo"):
        tid, _ = _tarea(proyecto)
        _corrida(tid, estado=estado, hace_s=10)
        llamados = []
        monkeypatch.setattr(aislamiento, "integrar_en_dev", lambda *a, **k: llamados.append(a) or [])
        laboratorio.integrar(tid)
        assert llamados


def test_esperar_no_devuelve_mientras_corre_y_si_al_terminar(proyecto, monkeypatch):
    tid, _ = _tarea(proyecto)
    con = registro.conectar()
    cid = registro.nueva_corrida(con, tid, "pytest -q")  # estado 'corriendo'
    reloj = {"t": 0.0}
    monkeypatch.setattr(laboratorio.time, "time", lambda: reloj["t"])

    def dormir(s):
        reloj["t"] += s
        if reloj["t"] >= 6:  # a los 6 s de espera, la verificación termina bien
            registro.actualizar_corrida(registro.conectar(), cid, estado="paso")

    monkeypatch.setattr(laboratorio.time, "sleep", dormir)
    r = laboratorio.esperar(tid, max_s=30)
    assert reloj["t"] < 30  # no se quedó hasta el tope: volvió al pasar a 'paso'
    assert r["verificacion"]["estado"] == "paso"


def test_esperar_respeta_max_s_si_la_verificacion_no_termina(proyecto, monkeypatch):
    tid, _ = _tarea(proyecto)
    registro.nueva_corrida(registro.conectar(), tid, "pytest -q")  # siempre 'corriendo'
    reloj = {"t": 0.0}
    monkeypatch.setattr(laboratorio.time, "time", lambda: reloj["t"])
    monkeypatch.setattr(laboratorio.time, "sleep", lambda s: reloj.__setitem__("t", reloj["t"] + s))
    r = laboratorio.esperar(tid, max_s=10)
    assert reloj["t"] >= 10 and r["tarea_id"] == tid  # respetó max_s y devolvió el paquete igual


def test_la_actividad_dice_en_que_va_cada_tarea(proyecto, monkeypatch):
    """Ana, 2026-11-10: «no logro verlo cuando se ejecuta ni sé si está haciendo algo»."""
    from datetime import datetime
    con = registro.conectar()
    a = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="Agregar b", ejecutor="x", modelo="go/kimi")
    registro.actualizar_tarea(con, a, estado="en_curso")
    registro.evento(con, a, "leyó viaje.py")
    b = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="En fila", ejecutor="x", modelo="go/kimi")
    registro.actualizar_tarea(con, b, estado="en_cola")
    c = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="Probando", ejecutor="x", modelo="go/kimi")
    registro.actualizar_tarea(con, c, estado="por_revisar")
    monkeypatch.setattr(laboratorio, "verificacion_en_curso", lambda tid, con=None: {"id": 1} if tid == c else None)
    r = laboratorio.actividad()
    fases = {t["titulo"]: (t["fase"], t["frase"]) for t in r["tareas"]}
    assert fases == {"Agregar b": ("trabajando", "trabajando"), "Probando": ("probando", "corriendo las pruebas")}
    assert r["en_fila"] == 1 and r["ocupado"]
    assert [t for t in r["tareas"] if t["titulo"] == "Agregar b"][0]["ultimo"] == "leyó viaje.py"
    assert laboratorio._hace_s("23:59:50", datetime(2026, 11, 10, 0, 0, 5)) == 15   # cruzó la medianoche
