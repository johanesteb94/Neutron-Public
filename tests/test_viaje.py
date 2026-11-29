"""Neutron viaja entre equipos (USB, disco portátil, copia) y cambia la letra de la unidad: cada proyecto
debe quedar en la carpeta de ESTE equipo, y el arranque no se puede caer por lo que llegó de otro."""

from pathlib import Path

import pytest

from puente import arranque, catalogo, doctor
from puente import privacidad as priv

RAIZ_D = Path(r"D:\Neutron\Neutron Ia")
RAIZ_E = Path(r"E:\Neutron\Neutron Ia")


def existe_en(*rutas):
    hay = {str(Path(r)).lower() for r in rutas}
    return lambda r: str(Path(r)).lower() in hay


def test_si_neutron_cambio_de_unidad_el_proyecto_va_con_el_aunque_la_vieja_siga_conectada():
    """2026-11-05: todo se copió de E: (disco portátil) a D:, el disco siguió conectado y Neutron en D:
    seguía usando E:\\Tienda, que git rechazaba por ser de otro usuario."""
    existe = existe_en(r"E:\Tienda", r"D:\Tienda")
    assert catalogo.ruta_en_este_equipo(Path(r"E:\Tienda"), RAIZ_E, RAIZ_D, existe) == Path(r"D:\Tienda")


def test_sin_moverse_de_unidad_no_cambia_nada():
    existe = existe_en(r"E:\Tienda", r"D:\Tienda")
    assert catalogo.ruta_en_este_equipo(Path(r"E:\Tienda"), RAIZ_D, RAIZ_D, existe) == Path(r"E:\Tienda")
    assert catalogo.ruta_en_este_equipo(Path(r"E:\Tienda"), None, RAIZ_D, existe) == Path(r"E:\Tienda")


def test_un_proyecto_de_otra_unidad_no_se_mueve_si_no_estaba_en_la_vieja():
    """Neutron pasó de E: a D:, pero Agenda vivía en C: (no en E:): no se toca."""
    existe = existe_en(r"C:\Agenda", r"D:\Agenda")
    assert catalogo.ruta_en_este_equipo(Path(r"C:\Agenda"), RAIZ_E, RAIZ_D, existe) == Path(r"C:\Agenda")


def test_si_no_esta_donde_decia_se_busca_en_la_unidad_de_neutron_y_si_no_aparece_es_none():
    assert catalogo.ruta_en_este_equipo(Path(r"E:\Tienda"), None, RAIZ_D, existe_en(r"D:\Tienda")) == Path(r"D:\Tienda")
    assert catalogo.ruta_en_este_equipo(Path(r"E:\Tienda"), None, RAIZ_D, existe_en()) is None


@pytest.fixture
def dos_equipos(tmp_path, monkeypatch):
    """proyectos.yaml con un proyecto en «la unidad vieja» (una carpeta de tmp) y su copia en la nueva."""
    vieja, nueva = tmp_path / "vieja" / "Tienda", tmp_path / "nueva" / "Tienda"
    vieja.mkdir(parents=True), nueva.mkdir(parents=True)
    archivo = tmp_path / "proyectos.yaml"
    archivo.write_text("# comentario que debe quedar\n\ntienda:\n  ruta: " + str(vieja) +
                       "\n  privacidad: permite_nube   # nota\n\nsandbox:\n  ruta: sandbox\n  privacidad: permite_nube\n",
                       encoding="utf-8")
    monkeypatch.setattr(priv, "ARCHIVO", archivo)
    monkeypatch.setattr(priv, "EQUIPO_YAML", tmp_path / "equipo.yaml")
    monkeypatch.setenv("COMPUTERNAME", "OFICINA")
    monkeypatch.setattr(catalogo, "ULTIMA_RAIZ", tmp_path / "ultima_raiz.txt")
    monkeypatch.setattr(catalogo, "raiz_anterior", lambda: None)
    return vieja, nueva


def test_la_ruta_de_cada_equipo_va_a_equipo_yaml_y_proyectos_yaml_no_cambia(dos_equipos, monkeypatch):
    """2026-11-05: la ruta de cada equipo se anotaba en proyectos.yaml, que viaja por git: quedaba distinto
    y sin commit en cada equipo, y eso frenaba el encuentro. Ahora va a equipo.yaml, que no viaja."""
    vieja, nueva = dos_equipos
    antes = priv.ARCHIVO.read_bytes()
    monkeypatch.setattr(catalogo, "ruta_en_este_equipo", lambda actual, anterior, raiz: nueva)
    assert catalogo.reconectar() == [f"tienda: {vieja} → {nueva}"]
    assert priv.proyectos()["tienda"]["ruta_abs"] == str(nueva)
    assert priv.ARCHIVO.read_bytes() == antes
    assert catalogo.reconectar() == []  # la segunda vez este equipo ya sabe dónde está
    monkeypatch.setenv("COMPUTERNAME", "PORTATIL")  # en el otro equipo sigue valiendo la de siempre
    assert priv.proyectos()["tienda"]["ruta_abs"] == str(vieja)


def test_equipo_yaml_conserva_lo_que_tenia_y_sus_comentarios(dos_equipos, monkeypatch):
    vieja, nueva = dos_equipos
    priv.EQUIPO_YAML.write_bytes(b"# nota de Ana\r\nasesores_web:\r\n  activo: true  # encendido aqui\r\n")
    monkeypatch.setattr(catalogo, "ruta_en_este_equipo", lambda actual, anterior, raiz: nueva)
    catalogo.reconectar()
    crudo = priv.EQUIPO_YAML.read_bytes()
    assert crudo.startswith(b"# nota de Ana\r\nasesores_web:\r\n  activo: true  # encendido aqui\r\n")
    assert b"\n" not in crudo.replace(b"\r\n", b"")  # sigue con los finales de línea que tenía
    datos = catalogo.yaml.safe_load(crudo.decode("utf-8"))
    assert datos["asesores_web"] == {"activo": True}
    assert datos["rutas_proyectos"] == {"OFICINA": {"tienda": str(nueva)}}


def test_una_ruta_anotada_antes_en_proyectos_yaml_se_sigue_respetando(tmp_path, monkeypatch):
    archivo = tmp_path / "proyectos.yaml"
    archivo.write_text(f"tienda:\n  ruta: E:\\Tienda\n  privacidad: permite_nube\n  rutas:\n    OFICINA: {tmp_path}\n",
                       encoding="utf-8")
    monkeypatch.setattr(priv, "ARCHIVO", archivo)
    monkeypatch.setattr(priv, "EQUIPO_YAML", tmp_path / "no-existe.yaml")
    monkeypatch.setenv("COMPUTERNAME", "OFICINA")
    assert priv.proyectos()["tienda"]["ruta_abs"] == str(tmp_path)
    (tmp_path / "equipo.yaml").write_text("rutas_proyectos:\n  OFICINA:\n    tienda: " + str(tmp_path / "otra") + "\n",
                                          encoding="utf-8")
    monkeypatch.setattr(priv, "EQUIPO_YAML", tmp_path / "equipo.yaml")
    assert priv.proyectos()["tienda"]["ruta_abs"] == str(tmp_path / "otra")  # equipo.yaml manda


def test_un_segundo_equipo_se_suma_a_rutas_y_uno_que_ya_no_existe_se_corrige(dos_equipos, monkeypatch):
    vieja, nueva = dos_equipos
    monkeypatch.setattr(catalogo, "ruta_en_este_equipo", lambda actual, anterior, raiz: nueva)
    catalogo.reconectar()
    monkeypatch.setenv("COMPUTERNAME", "PORTATIL")
    catalogo.reconectar()
    rutas = catalogo.yaml.safe_load(priv.EQUIPO_YAML.read_text(encoding="utf-8"))["rutas_proyectos"]
    assert rutas == {"OFICINA": {"tienda": str(nueva)}, "PORTATIL": {"tienda": str(nueva)}}
    nueva.rmdir()  # la carpeta anotada para este equipo desapareció: se vuelve a buscar
    monkeypatch.setattr(catalogo, "ruta_en_este_equipo", lambda actual, anterior, raiz: vieja)
    assert catalogo.reconectar() == [f"tienda: {nueva} → {vieja}"]
    assert priv.proyectos()["tienda"]["ruta_abs"] == str(vieja)


def test_un_proyecto_que_no_aparece_se_dice_y_no_se_toca(dos_equipos, monkeypatch):
    monkeypatch.setattr(catalogo, "ruta_en_este_equipo", lambda actual, anterior, raiz: None)
    antes = priv.ARCHIVO.read_text(encoding="utf-8")
    [linea] = catalogo.reconectar()
    assert "no está en este equipo" in linea and priv.ARCHIVO.read_text(encoding="utf-8") == antes
    assert not priv.EQUIPO_YAML.exists()


def test_la_raiz_anterior_sale_de_los_worktrees_si_no_se_anoto(tmp_path, monkeypatch):
    raiz = tmp_path / "aqui"
    (raiz / ".git" / "worktrees" / "orquestador-dev").mkdir(parents=True)
    (raiz / ".git" / "worktrees" / "orquestador-dev" / "gitdir").write_text(
        "E:/Neutron/Neutron Ia/worktrees/orquestador-dev/.git\n", encoding="utf-8")
    monkeypatch.setattr(catalogo, "RAIZ", raiz)
    monkeypatch.setattr(catalogo, "ULTIMA_RAIZ", tmp_path / "no-existe.txt")
    assert catalogo.raiz_anterior() == Path("E:/Neutron/Neutron Ia")
    (tmp_path / "anotada.txt").write_text(r"F:\Neutron", encoding="utf-8")
    monkeypatch.setattr(catalogo, "ULTIMA_RAIZ", tmp_path / "anotada.txt")
    assert catalogo.raiz_anterior() == Path(r"F:\Neutron")


def test_el_arranque_sigue_aunque_git_o_la_reconexion_fallen(monkeypatch, capsys):
    """2026-11-05: git rechazó un worktree de la copia de otro equipo y la app se cerraba sin abrir."""
    def falla(*a, **k):
        raise RuntimeError("fatal: detected dubious ownership")
    monkeypatch.setattr(catalogo, "reconectar", falla)
    monkeypatch.setattr(doctor, "confiar_carpetas", lambda: [])
    monkeypatch.setattr(doctor, "reparar_worktrees", falla)
    monkeypatch.setattr(arranque.instalar, "todo", lambda: [])
    monkeypatch.setattr(arranque.memoria, "sincronizar", lambda: [])
    monkeypatch.setattr(arranque.opencode, "ejecutable", lambda: None)
    monkeypatch.setattr(arranque.threading, "Thread", lambda **k: type("H", (), {"start": lambda self: None})())
    assert arranque.preparar() == arranque.CONFIG["panel"]["puerto"]
    salida = capsys.readouterr().out
    assert "No se pudieron reconectar los proyectos" in salida and "No se pudo revisar git" in salida


def test_un_worktree_que_falla_no_deja_a_los_demas_sin_reparar(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    for n in ("uno", "dos"):
        (repo / ".git" / "worktrees" / n).mkdir(parents=True)
        (tmp_path / "worktrees" / n).mkdir(parents=True)
        (tmp_path / "worktrees" / n / ".git").write_text(f"gitdir: {repo / '.git' / 'worktrees' / n}", encoding="utf-8")
    monkeypatch.setattr(doctor, "WORKTREES", tmp_path / "worktrees")
    monkeypatch.setattr(doctor, "RAIZ", repo)
    monkeypatch.setattr(doctor.catalogo, "listar", lambda: {})
    monkeypatch.setattr(doctor.aislamiento, "venv_sano", lambda d: False)

    def rehacer(repo, carpeta):
        if carpeta.endswith("dos"):
            raise RuntimeError("git rev-parse: fatal: detected dubious ownership")
        return {"modo": "propio"}
    monkeypatch.setattr(doctor.aislamiento, "rehacer_entorno", rehacer)
    reparados = doctor.reparar_worktrees()
    assert "uno (.venv)" in reparados and any(r.startswith("dos (no se pudo: git rev-parse") for r in reparados)
    # Un .venv que no se pudo rehacer no se da por reparado (antes quedaba vacío y decía «(.venv)»).
    monkeypatch.setattr(doctor.aislamiento, "rehacer_entorno", lambda repo, carpeta: {"modo": "fallo", "detalle": "sin red"})
    assert all("no se pudo" in r for r in doctor.reparar_worktrees() if "(.venv)" in r or "no se pudo" in r)


def test_un_worktree_no_copia_el_entorno_roto_del_proyecto_sino_sus_requisitos(tmp_path, monkeypatch):
    """2026-11-05: el .venv de Tienda llegó del portátil y aquí no arranca; su lista de paquetes salía vacía y
    los worktrees de Tienda quedaban sin nada (también sin Playwright)."""
    from puente import aislamiento
    repo, destino = tmp_path / "repo", tmp_path / "wt"
    (repo / ".venv" / "Scripts").mkdir(parents=True)
    (repo / ".venv" / "Scripts" / "python.exe").write_text("roto", encoding="utf-8")
    destino.mkdir()
    (destino / "requirements.txt").write_text("pyyaml\n", encoding="utf-8")
    comandos = []
    monkeypatch.setattr(aislamiento, "venv_sano", lambda carpeta: Path(carpeta) != repo)
    monkeypatch.setattr(aislamiento, "_ignorar", lambda destino, nombre: None)
    monkeypatch.setattr(aislamiento.shutil, "which", lambda nombre: "uv")
    monkeypatch.setattr(aislamiento, "_correr", lambda cmd, cwd: comandos.append(cmd) or
                        type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})())
    assert aislamiento.preparar_entorno(repo, destino)["modo"] == "propio"
    assert not any("freeze" in c for c in comandos) and any("requirements.txt" in c for c in comandos)


def test_el_entorno_armado_con_requisitos_trae_con_que_probar(tmp_path, monkeypatch):
    """2026-11-06: el dev de Tienda se armó con requirements.txt, que no trae pytest, y al integrar la verificación
    falló con «No module named pytest». Lo de pruebas está en el pyproject (extras o grupos dev/test)."""
    from puente import aislamiento
    repo, destino = tmp_path / "repo", tmp_path / "wt"
    repo.mkdir(), destino.mkdir()
    (destino / "requirements.txt").write_text("fastapi\n", encoding="utf-8")
    (destino / "pyproject.toml").write_text(
        '[project]\nname = "x"\n[project.optional-dependencies]\ndev = ["pytest>=8.3", "pytest-asyncio>=0.24"]\n'
        'voz = ["whisper"]\n[dependency-groups]\ntest = ["ruff"]\n', encoding="utf-8")
    comandos = []
    monkeypatch.setattr(aislamiento, "_ignorar", lambda destino, nombre: None)
    monkeypatch.setattr(aislamiento.shutil, "which", lambda nombre: "uv")
    monkeypatch.setattr(aislamiento, "_correr", lambda cmd, cwd: comandos.append(cmd) or
                        type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})())
    assert aislamiento.preparar_entorno(repo, destino)["modo"] == "propio"
    assert comandos[-1][-3:] == ["pytest>=8.3", "pytest-asyncio>=0.24", "ruff"]  # «voz» no es de pruebas
    (destino / "pyproject.toml").write_text("esto no es toml [", encoding="utf-8")
    assert aislamiento._requisitos_de_prueba(destino) == []
