import sys
from pathlib import Path

import pytest

from puente import catalogo, laboratorio, memoria, modelos, opencode, privacidad as priv, registro
from puente.config import RAIZ
from puente.privacidad import ErrorPrivacidad, exigir_nube, privacidad, proyecto_de_ruta


@pytest.fixture
def registro_temporal(tmp_path, monkeypatch):
    """Una copia de proyectos.yaml con un proyecto solo_local en tmp_path."""
    (tmp_path / "secreto" / "sub").mkdir(parents=True)
    (tmp_path / "abierto").mkdir()
    archivo = tmp_path / "proyectos.yaml"
    archivo.write_text(f"# comentario que debe quedar\n\norquestador:\n  ruta: {RAIZ}\n  privacidad: permite_nube\n\n"
                       f"secreto:\n  ruta: {tmp_path / 'secreto'}\n  privacidad: solo_local   # nota\n", encoding="utf-8")
    monkeypatch.setattr(priv, "ARCHIVO", archivo)
    return tmp_path


def test_trocear_respeta_el_maximo_y_no_pierde_texto():
    texto = "".join(f"línea {i}\n" for i in range(1000)) + "x" * 250 + "\n"
    trozos = modelos.trocear(texto, 100)
    assert all(len(t) <= 100 for t in trozos)
    assert "".join(trozos) == texto


def test_el_sandbox_gana_al_orquestador_que_lo_contiene(tmp_path, monkeypatch):
    # Con su propio proyectos.yaml: el de verdad es de la bóveda (no va a git) y en la copia de dev no está o es otro
    # (falló así al integrar la tarea 251, 2026-11-17).
    archivo = tmp_path / "proyectos.yaml"
    archivo.write_text(f"orquestador:\n  ruta: {RAIZ}\n  privacidad: permite_nube\n"
                       f"orq-sandbox:\n  ruta: {RAIZ / 'sandbox'}\n  privacidad: permite_nube\n", encoding="utf-8")
    monkeypatch.setattr(priv, "ARCHIVO", archivo)
    monkeypatch.setattr(priv, "rutas_de_este_equipo", lambda: {})   # ni las rutas de equipo.yaml de este equipo
    nombre, _ = proyecto_de_ruta(str(RAIZ / "sandbox" / "calculos.py"))
    assert nombre == "orq-sandbox"
    assert proyecto_de_ruta(str(RAIZ / "puente" / "config.py"))[0] == "orquestador"


def test_solo_local_no_sale_a_la_nube(registro_temporal):
    with pytest.raises(ErrorPrivacidad):
        exigir_nube(proyecto="secreto")
    with pytest.raises(ErrorPrivacidad):
        exigir_nube(ruta=str(registro_temporal / "secreto" / "vault" / "nota.md"))
    assert exigir_nube(proyecto="orquestador") == "orquestador"


def test_proyecto_sin_registrar_usa_la_privacidad_por_defecto():
    assert privacidad(proyecto="no-existe")[1] == "permite_nube"


def test_aprobaciones_solo_aceptan_sus_opciones(tmp_path):
    con = registro.conectar(tmp_path / "t.db")
    aid = registro.pedir_aprobacion(con, titulo="Integrar", detalle="d", opciones=["Aprobar", "Descartar"])
    assert not registro.resolver_aprobacion(con, aid, "Borrar todo")
    assert registro.resolver_aprobacion(con, aid, "Aprobar")
    assert not registro.resolver_aprobacion(con, aid, "Descartar")  # ya resuelta
    assert registro.aprobaciones(con)[0]["decision"] == "Aprobar"


def test_tarea_terminada_lleva_hora_de_fin(tmp_path):
    con = registro.conectar(tmp_path / "t.db")
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="nvidia")
    registro.evento(con, tid, "leyó a.py")
    registro.actualizar_tarea(con, tid, estado="correcta")
    t = registro.tarea(con, tid)
    assert t["terminada"] and registro.eventos(con, tid)[0]["texto"] == "leyó a.py"


def test_slug_como_claude_code():
    assert memoria.slug(r"D:\MiProyecto") == "D--MiProyecto"


def test_frontmatter():
    fm = memoria.frontmatter("---\nname: x\ndescription: \"una cosa\"\nmetadata:\n  type: user\n---\ncuerpo")
    assert fm == {"name": "x", "description": "una cosa", "type": "user"}


def test_memoria_no_lee_rutas_arbitrarias():
    with pytest.raises(FileNotFoundError):
        memoria.leer(str(RAIZ / ".env"))


def test_bitacora_traduce_partes_de_opencode():
    parte = {"type": "tool", "tool": "edit", "state": {"status": "completed", "input": {"filePath": r"D:\x\calculos.py"}}}
    assert opencode.describir_parte(parte) == "editó calculos.py"
    bash = {"type": "tool", "tool": "bash", "state": {"status": "running", "input": {"command": "pytest -q"}}}
    assert opencode.describir_parte(bash) == "corriendo: pytest -q"
    assert opencode.describir_parte({"type": "text"}) is None


def test_agregar_y_quitar_proyecto_conserva_comentarios(registro_temporal):
    ruta = registro_temporal / "abierto"
    p = catalogo.agregar("Abierto", str(ruta), "permite_nube", r".venv\Scripts\python.exe -m pytest -q")
    assert p["nombre"] == "abierto" and p["existe"]
    assert privacidad(ruta=str(ruta / "a.py")) == ("abierto", "permite_nube")
    assert priv.proyectos()["abierto"]["verificacion"] == r".venv\Scripts\python.exe -m pytest -q"
    catalogo.quitar("abierto")
    texto = priv.ARCHIVO.read_text(encoding="utf-8")
    assert "abierto" not in texto and "# comentario que debe quedar" in texto and "# nota" in texto
    assert set(priv.proyectos()) == {"orquestador", "secreto"}


def test_agregar_rechaza_lo_que_confunde(registro_temporal):
    with pytest.raises(ValueError, match="No existe"):
        catalogo.agregar("viejo", str(registro_temporal / "se-movio"), "solo_local")
    with pytest.raises(ValueError, match="ya está registrada"):
        catalogo.agregar("otro", str(registro_temporal / "secreto"), "solo_local")
    with pytest.raises(ValueError, match="Ya hay"):
        catalogo.agregar("secreto", str(registro_temporal / "abierto"), "solo_local")
    with pytest.raises(ValueError, match="ruta completa"):
        catalogo.agregar("rel", "abierto", "solo_local")


def test_no_hay_atajos_para_sacar_un_solo_local_a_la_nube(registro_temporal):
    sub = str(registro_temporal / "secreto" / "sub")
    with pytest.raises(ErrorPrivacidad):
        catalogo.agregar("sub", sub, "permite_nube")  # un permite_nube dentro de un solo_local
    with pytest.raises(ErrorPrivacidad):
        catalogo.quitar("secreto", desde_claude=True)  # Claude no puede quitar un solo_local
    with pytest.raises(ValueError):
        catalogo.quitar("orquestador")
    catalogo.agregar("sub", sub, "solo_local")
    catalogo.quitar("secreto")  # el dueño, desde el panel, sí
    assert set(priv.proyectos()) == {"orquestador", "sub"}


@pytest.fixture
def contexto_temporal(registro_temporal, monkeypatch):
    carpeta = registro_temporal / "contexto"
    monkeypatch.setattr(memoria, "CONTEXTO", carpeta)
    monkeypatch.setattr(priv, "CONTEXTO", carpeta)
    return carpeta


def test_subir_contexto_va_primero_con_fecha_y_no_se_borra(contexto_temporal):
    i = memoria.guardar("secreto", "Estado Actual.md", "# Estado\nvamos en la fase 2")
    assert i["origen"] == "subida" and i["grupo"] == "secreto" and i["archivo"] == "estado-actual.md"
    paquete = memoria.contexto("secreto")
    assert f"## subida: estado-actual.md ({i['modificado'][:10]})" in paquete and "fase 2" in paquete
    memoria.guardar("secreto", "estado-actual.md", "fase 3")  # reemplaza; el anterior a la papelera
    assert "fase 3" in memoria.contexto("secreto") and "fase 2" not in memoria.contexto("secreto")
    memoria.archivar(i["id"])
    papelera = list((contexto_temporal / "secreto" / ".papelera").iterdir())
    assert len(papelera) == 2 and "subida" not in memoria.contexto("secreto")


def test_subir_contexto_rechaza_lo_que_no_va(contexto_temporal):
    with pytest.raises(ValueError, match="no está registrado"):
        memoria.guardar("no-existe", "a.md", "x")
    with pytest.raises(ValueError, match="vacío"):
        memoria.guardar("secreto", "a.md", "  ")
    i = memoria.guardar("secreto", r"..\..\malo.py", "x")  # el nombre no puede salirse de su carpeta
    assert Path(i["id"]).parent == contexto_temporal / "secreto" and i["archivo"] == "malo.md"
    with pytest.raises(FileNotFoundError):
        memoria.archivar(str(RAIZ / "CLAUDE.md"))  # solo se retiran paquetes subidos


def test_el_contexto_subido_hereda_la_privacidad_de_su_proyecto(contexto_temporal):
    i = memoria.guardar("secreto", "notas.md", "dato personal")
    with pytest.raises(ErrorPrivacidad):
        exigir_nube(ruta=i["id"])  # vive dentro del orquestador, pero es de 'secreto'
    with pytest.raises(ErrorPrivacidad):
        exigir_nube(ruta=str(contexto_temporal / "sin-registro" / "x.md"))  # sin dueño: lo más estricto


@pytest.fixture
def base_temporal(tmp_path, monkeypatch):
    """tareas.db en tmp_path y una tarea de código cuya carpeta es tmp_path."""
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="es_par", ejecutor="deepseek",
                               modelo="deepseek/deepseek-v4-pro", especificacion="Haz es_par", directorio=str(tmp_path))
    registro.actualizar_tarea(con, tid, estado="por_revisar")
    return tid


def test_laboratorio_corre_y_guarda_la_salida(base_temporal):
    py = f'"{sys.executable}" -c'
    v = laboratorio.correr(base_temporal, f"{py} \"print('hola desde el laboratorio')\"")
    assert v["estado"] == "paso" and "hola desde el laboratorio" in v["salida"]
    v = laboratorio.correr(base_temporal, f"{py} \"import sys; print('se rompió'); sys.exit(3)\"")
    assert v["estado"] == "fallo" and v["codigo"] == 3
    v = laboratorio.correr(base_temporal, f"{py} \"import time; time.sleep(20)\"", tiempo_max_s=1)
    assert v["estado"] == "tiempo" and v["segundos"] < 15
    corridas = registro.corridas(registro.conectar(), base_temporal)
    assert [c["estado"] for c in corridas] == ["tiempo", "fallo", "paso"]  # la más reciente primero


def test_lo_que_corre_en_el_laboratorio_no_ve_las_llaves(base_temporal, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-no-debe-verse")
    monkeypatch.setenv("OPENCODE_SERVER_PASSWORD", "clave-no-debe-verse")
    v = laboratorio.correr(base_temporal, f'"{sys.executable}" -c "import os; print(sorted(os.environ))"')
    assert v["estado"] == "paso" and "DEEPSEEK_API_KEY" not in v["salida"] and "OPENCODE_SERVER_PASSWORD" not in v["salida"]
    assert "PATH" in v["salida"].upper()  # el resto del entorno sigue ahí


def test_reintentar_lleva_lo_que_fallo_y_no_acumula_intentos(base_temporal, monkeypatch):
    pedidos = []
    monkeypatch.setattr(laboratorio, "delegar_inicio", lambda ruta, espec, titulo, modelo, intento, continuar_de, **kw:
                        pedidos.append((espec, modelo, intento)) or 99)
    laboratorio.correr(base_temporal, f'"{sys.executable}" -c "raise SystemExit(\'AssertionError: es_par(3)\')"')
    assert laboratorio.preparar_reintento(base_temporal, "openai/gpt-5.3-codex", "revisa los impares") == 99
    espec, modelo, intento = pedidos[0]
    assert espec.startswith("Haz es_par") and "es_par(3)" in espec and "revisa los impares" in espec
    assert modelo == "openai/gpt-5.3-codex" and intento == 2
    assert registro.tarea(registro.conectar(), base_temporal)["estado"] == "fallida"
    con = registro.conectar()  # reintentar el reintento no amontona los intentos anteriores
    registro.actualizar_tarea(con, base_temporal, especificacion=espec, estado="por_revisar")
    laboratorio.preparar_reintento(base_temporal)
    assert pedidos[1][0].count("## Intento anterior") == 1


def test_una_base_vieja_recibe_las_columnas_nuevas(tmp_path):
    import sqlite3
    vieja = sqlite3.connect(tmp_path / "t.db")
    vieja.execute("CREATE TABLE tareas (id INTEGER PRIMARY KEY, titulo TEXT)")
    vieja.close()
    con = registro.conectar(tmp_path / "t.db")
    assert {"diff", "archivos"} <= {f["name"] for f in con.execute("PRAGMA table_info(tareas)")}


def test_el_origen_viejo_se_normaliza_a_dueno(tmp_path):
    """Las tareas guardadas antes del cambio de nombre quedan con el origen nuevo, una sola vez."""
    import sqlite3
    ruta = tmp_path / "t.db"
    vieja = sqlite3.connect(ruta)
    vieja.execute("CREATE TABLE tareas (id INTEGER PRIMARY KEY, titulo TEXT)")
    vieja.execute("INSERT INTO tareas (titulo) VALUES ('vieja')")
    vieja.execute("ALTER TABLE tareas ADD COLUMN origen TEXT")
    vieja.execute("UPDATE tareas SET origen = 'otro'")
    vieja.commit()
    vieja.close()

    con = registro.conectar(ruta)
    assert con.execute("SELECT origen FROM tareas").fetchone()[0] == "dueno"
    assert con.execute("PRAGMA user_version").fetchone()[0] == 1


def _git(d, *args):
    import subprocess
    subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


@pytest.fixture
def repo_temporal(tmp_path, monkeypatch):
    """Un repo git con un commit, un .venv ignorado (con un archivo que no debe desaparecer)
    y la carpeta de worktrees en tmp_path."""
    import subprocess
    from puente import aislamiento
    repo = tmp_path / "proyecto"
    repo.mkdir()
    subprocess.run(["uv", "venv", "-q", "-p", f"{sys.version_info.major}.{sys.version_info.minor}", str(repo / ".venv")],
                   check=True, capture_output=True)
    (repo / ".venv" / "marca.txt").write_text("entorno real")
    (repo / ".gitignore").write_text(".venv/\n")
    (repo / "a.py").write_text("x = 1\n")
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "inicial")
    monkeypatch.setattr(aislamiento, "WORKTREES", tmp_path / "worktrees")
    monkeypatch.setattr(aislamiento, "CACHE_UV", tmp_path / "cache-uv")
    return repo


def test_cada_tarea_tiene_su_propio_entorno_y_descartar_no_toca_el_real(repo_temporal):
    import os
    from puente import aislamiento
    w = aislamiento.crear(str(repo_temporal), "proyecto", 7)
    d = Path(w["directorio"])
    assert w["rama"] == "neutron/tarea-7" and w["entorno"]["modo"] == "propio" and w["enlaces"] == []
    # Un .venv de verdad, propio: no un enlace al real (si la IA instala algo, el proyecto no se entera).
    assert (d / ".venv" / "pyvenv.cfg").is_file() and not os.path.isjunction(d / ".venv")
    assert not (d / ".venv" / "marca.txt").exists()
    (d / "a.py").write_text("x = 2\n")
    assert (repo_temporal / "a.py").read_text() == "x = 1\n"  # el proyecto real no cambia
    assert aislamiento._cambios(d) == ["a.py"]  # el .venv propio no sale como cambio
    aislamiento.descartar(str(repo_temporal), str(d), w["rama"])
    assert not d.exists() and (repo_temporal / ".venv" / "marca.txt").read_text() == "entorno real"
    assert "neutron/tarea-7" not in aislamiento._git(repo_temporal, "branch")


def test_integrar_va_a_dev_y_llevar_deja_cambios_sin_commit(repo_temporal):
    from puente import aislamiento
    w = aislamiento.crear(str(repo_temporal), "proyecto", 8)
    d = Path(w["directorio"])
    (d / "a.py").write_text("x = 2\n")
    (d / "nuevo.py").write_text("y = 3\n")
    assert sorted(aislamiento.integrar_en_dev(str(repo_temporal), "proyecto", str(d), w["rama"], "prueba")) \
        == ["a.py", "nuevo.py"]
    assert not d.exists() and not (repo_temporal / "nuevo.py").exists()  # en dev, no en el proyecto
    dev = aislamiento.ruta_dev("proyecto")
    assert (dev / "nuevo.py").exists() and (dev / ".venv" / "pyvenv.cfg").is_file()
    # La siguiente tarea parte de dev: ya ve lo integrado.
    w2 = aislamiento.crear(str(repo_temporal), "proyecto", 9)
    assert w2["desde"] == aislamiento.DEV and (Path(w2["directorio"]) / "nuevo.py").exists()
    aislamiento.descartar(str(repo_temporal), w2["directorio"], w2["rama"])
    assert len(aislamiento.pendiente_en_dev(str(repo_temporal))["commits"]) == 1
    assert sorted(aislamiento.llevar_al_proyecto(str(repo_temporal), "proyecto")) == ["a.py", "nuevo.py"]
    preparados = aislamiento._git(repo_temporal, "diff", "--staged", "--name-only").split()
    assert sorted(preparados) == ["a.py", "nuevo.py"]
    assert aislamiento._git(repo_temporal, "log", "--oneline").count("\n") == 1  # sin commit nuevo
    # el dueño hace su commit: dev queda al día y ya no hay nada pendiente (ni commits viejos).
    _git(repo_temporal, "commit", "-q", "-m", "lo de dev")
    aislamiento.asegurar_dev(str(repo_temporal), "proyecto")
    assert aislamiento.pendiente_en_dev(str(repo_temporal)) == {"commits": [], "archivos": []}
    assert (repo_temporal / ".venv" / "marca.txt").exists()


def test_una_tarea_nueva_ve_los_commits_nuevos_del_proyecto(repo_temporal):
    """La tarea 44 partió de un dev atrasado (le faltaba lo que el dueño y Claude habían hecho en main)."""
    from puente import aislamiento
    w = aislamiento.crear(str(repo_temporal), "proyecto", 20)
    (Path(w["directorio"]) / "a.py").write_text("x = 2\n")
    aislamiento.integrar_en_dev(str(repo_temporal), "proyecto", w["directorio"], w["rama"], "crea dev")
    (repo_temporal / "conftest_nuevo.py").write_text("# hecho en main\n")
    _git(repo_temporal, "add", "conftest_nuevo.py")
    _git(repo_temporal, "commit", "-q", "-m", "algo nuevo en main")
    w2 = aislamiento.crear(str(repo_temporal), "proyecto", 21)
    assert w2["desde"] == aislamiento.DEV
    assert (Path(w2["directorio"]) / "conftest_nuevo.py").exists() and (Path(w2["directorio"]) / "a.py").exists()
    aislamiento.descartar(str(repo_temporal), w2["directorio"], w2["rama"])


def test_llevar_no_pisa_cambios_sin_commit_del_proyecto(repo_temporal):
    from puente import aislamiento
    w = aislamiento.crear(str(repo_temporal), "proyecto", 9)
    (Path(w["directorio"]) / "a.py").write_text("x = 2\n")
    aislamiento.integrar_en_dev(str(repo_temporal), "proyecto", w["directorio"], w["rama"], "prueba")
    (repo_temporal / "a.py").write_text("x = 'mío'\n")  # el dueño también lo estaba editando
    with pytest.raises(RuntimeError, match="a.py"):
        aislamiento.llevar_al_proyecto(str(repo_temporal), "proyecto")
    assert (repo_temporal / "a.py").read_text() == "x = 'mío'\n"


def test_las_dependencias_nuevas_se_aprueban_antes_de_integrar(repo_temporal, tmp_path, monkeypatch):
    from puente import aislamiento
    (repo_temporal / "requirements.txt").write_text("httpx\n")
    _git(repo_temporal, "add", "-A")
    _git(repo_temporal, "commit", "-q", "-m", "requisitos")
    w = aislamiento.crear(str(repo_temporal), "proyecto", 11)
    (Path(w["directorio"]) / "requirements.txt").write_text("httpx\n# un comentario\nreqeusts==2.0\n")
    assert aislamiento.dependencias_nuevas(w["directorio"], w["base"]) == ["reqeusts==2.0"]
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="proyecto", tipo="codigo", titulo="t", ejecutor="x", modelo="x/y",
                               directorio=w["directorio"])
    registro.actualizar_tarea(con, tid, estado="por_revisar", repo=str(repo_temporal), rama=w["rama"], base=w["base"])
    with pytest.raises(ValueError, match="reqeusts") as error:
        laboratorio.integrar(tid)
    # Tablero #94: el pedido de aprobación trae las alertas (en pruebas OSV no tiene red: conftest).
    assert "se parece a requests" in str(error.value) and "no se pudo consultar OSV" in str(error.value)
    r = laboratorio.integrar(tid, aprobar_dependencias=True)
    assert r["dependencias"] == ["reqeusts==2.0"] and r["dev"].endswith("-dev")


def test_el_worktree_hereda_la_privacidad_de_su_proyecto(registro_temporal):
    from puente.config import WORKTREES
    with pytest.raises(ErrorPrivacidad):
        exigir_nube(ruta=str(WORKTREES / "secreto-12" / "a.py"))
    with pytest.raises(ErrorPrivacidad):
        exigir_nube(ruta=str(WORKTREES / "desconocido-3" / "a.py"))  # sin registro: lo más estricto


def _resultado(archivos, error=None):
    return {"abortada": False, "error": error, "resumen_ejecutor": "hecho", "diff": "", "archivos": archivos,
            "tokens_entrada": 10, "tokens_salida": 5, "costo_usd": 0, "segundos": 1, "stat": "", "sesion": "s"}


@pytest.mark.parametrize("primero", ["excepcion", "sin_cambios"])
def test_el_modelo_gratis_pasa_solo_al_respaldo(primero, base_temporal, tmp_path, monkeypatch):
    from puente import config
    _git(tmp_path, "init", "-q")
    monkeypatch.setitem(config.CONFIG["opencode"], "aislar", False)
    monkeypatch.setitem(config.CONFIG["opencode"], "parar_tras_fallos", 0)  # aquí se prueba la mecánica de bajar (#4 aparte)
    monkeypatch.setitem(config.CONFIG["opencode"], "escalera",
                        ["opencode/a-free", "opencode/b-free", "nvidia/nemotron", "deepseek/pago"])
    monkeypatch.setattr(opencode, "iniciar_servidor", lambda: True)
    con = registro.conectar()
    registro.actualizar_tarea(con, base_temporal, modelo="opencode/a-free", estado="en_curso")
    usados = []

    def ejecutar(directorio, espec, modelo, tiempo, **kw):
        usados.append(modelo)
        if laboratorio.gratis(modelo):
            if primero == "excepcion":
                raise RuntimeError("429 cuota agotada")
            return _resultado([])
        return _resultado(["a.py"])
    monkeypatch.setattr(opencode, "ejecutar", ejecutar)
    r = laboratorio.delegar_correr(base_temporal)
    # Baja escalón por escalón hasta el primero que sirve; el de pago ni se toca.
    assert usados == ["opencode/a-free", "opencode/b-free", "nvidia/nemotron"]
    assert r["modelo"] == "nvidia/nemotron" and r["archivos"] == ["a.py"]
    assert registro.tarea(con, base_temporal)["estado"] == "fallida"
    assert laboratorio.siguiente("deepseek/pago") is None and laboratorio.siguiente("elegido/a-mano") is None


def test_los_gratis_que_usan_datos_se_avisan_y_no_cuentan_como_pago(base_temporal, tmp_path, monkeypatch):
    from puente import config, gasto
    assert not gasto.es_pago("opencode/big-pickle") and not gasto.es_pago("nvidia/meta/muse-glimmer-30b")
    assert gasto.es_pago("deepseek/deepseek-v4-pro") and gasto.es_pago("openai/gpt-5.3-codex")
    _git(tmp_path, "init", "-q")
    monkeypatch.setattr(laboratorio, "MUDOS", tmp_path / "mudos.json")
    monkeypatch.setitem(config.CONFIG["opencode"], "aislar", False)
    monkeypatch.setitem(config.CONFIG["opencode"], "escalera", ["opencode/a-free", "opencode/curioso-free"])
    monkeypatch.setitem(config.CONFIG["opencode"], "usan_datos", ["opencode/curioso-free"])
    monkeypatch.setattr(opencode, "iniciar_servidor", lambda: True)
    registro.actualizar_tarea(registro.conectar(), base_temporal, modelo="opencode/a-free")
    monkeypatch.setattr(opencode, "ejecutar", lambda d, e, modelo, t, **kw: _resultado([] if modelo == "opencode/a-free" else ["a.py"]))
    laboratorio.delegar_correr(base_temporal)
    textos = [e["texto"] for e in registro.eventos(registro.conectar(), base_temporal)]
    assert any("opencode/curioso-free · ⚠ gratis, pero puede usar tus datos" in t for t in textos)


def test_un_modelo_mudo_se_salta_por_un_rato(tmp_path, monkeypatch):
    from puente import config
    monkeypatch.setattr(laboratorio, "MUDOS", tmp_path / "mudos.json")
    monkeypatch.setitem(config.CONFIG["opencode"], "escalera", ["opencode/a-free", "opencode/b-free", "nvidia/n"])
    assert laboratorio.primer_escalon() == "opencode/a-free"
    laboratorio.marcar_mudo("opencode/a-free")  # comparten cuota: uno mudo apaga a todos los de OpenCode
    assert laboratorio.primer_escalon() == "nvidia/n"  # empieza directo en el que responde
    assert laboratorio.siguiente("opencode/a-free") == "nvidia/n"
    monkeypatch.setattr(laboratorio, "PAUSA_MUDO_S", 0)  # pasadas las 2 h, vuelven a intentarse
    assert laboratorio.primer_escalon() == "opencode/a-free"


def test_supervisor_usa_otro_puerto_si_el_suyo_lo_ocupa_otro_programa(tmp_path, monkeypatch):
    import socket
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    ocupado = s.getsockname()[1]
    for nombre in ("PUERTO", "CANDADO", "ESTADO", "LOG"):
        monkeypatch.setattr(opencode, nombre, tmp_path / nombre)
    monkeypatch.setattr(opencode, "puerto_base", lambda: ocupado)
    monkeypatch.setattr(opencode, "ejecutable", lambda: "opencode.exe")
    # Esta prueba es de puertos: dentro de un worktree (o de la jaula) la guarda de tareas cortaba
    # iniciar_servidor y Neutron no podía verificar sus propias tareas (lo vio el relevo 50, 2026-10-26).
    monkeypatch.setattr(opencode, "dentro_de_tarea", lambda: False)
    lanzados = []
    monkeypatch.setattr(opencode, "_lanzar", lambda exe, p: lanzados.append(p))
    monkeypatch.setattr(opencode, "_esperar", lambda segundos: bool(lanzados))
    try:
        assert opencode.iniciar_servidor()
    finally:
        s.close()
    assert lanzados and lanzados[0] > ocupado and opencode.puerto() == lanzados[0]
    assert "ocupado por otro programa" in (tmp_path / "ESTADO").read_text(encoding="utf-8")


def test_vista_previa_solo_sirve_archivos_web_de_la_tarea(tmp_path):
    from puente import vista
    (tmp_path / "web" / "css").mkdir(parents=True)
    (tmp_path / "web" / "index.html").write_text("<h1>hola</h1>")
    (tmp_path / "web" / "css" / "e.css").write_text("h1{}")
    (tmp_path / "web" / ".env").write_text("CLAVE=secreta")
    (tmp_path / "web" / "datos.py").write_text("x=1")
    (tmp_path / "secreto.html").write_text("fuera")
    t = {"directorio": str(tmp_path / "web"), "archivos": '["css/e.css"]'}
    assert vista.html_de(t) == ["index.html"]
    assert vista.resolver(t, "css/e.css").name == "e.css"
    for malo in ("../secreto.html", ".env", "datos.py", "css/../../secreto.html", "no-existe.html"):
        assert vista.resolver(t, malo) is None, malo


def test_vista_previa_exige_token_y_manda_csp(base_temporal, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from puente import panel, vista
    (tmp_path / "m.html").write_text("<script type=module src=./a.js></script>")
    (tmp_path / "a.js").write_text("export const x = 1")
    monkeypatch.setattr(vista, "asegurar_servidor", lambda: 49999)
    c = TestClient(vista.app, base_url="http://127.0.0.1:49999")
    assert c.get(f"/vista/otro-token/{base_temporal}/m.html").status_code == 404
    r = c.get(f"/vista/{vista.TOKEN}/{base_temporal}/m.html")
    csp = r.headers["content-security-policy"]
    assert r.status_code == 200 and "connect-src 'none'" in csp and "form-action 'none'" in csp and "https:" not in csp
    assert "https:" in c.get(f"/vista/{vista.TOKEN}/{base_temporal}/m.html?cdn=1").headers["content-security-policy"]
    js = c.get(f"/vista/{vista.TOKEN}/{base_temporal}/a.js")
    assert js.headers["content-type"].startswith("text/javascript")  # si no, el módulo no corre
    lista = TestClient(panel.app).get(f"/api/tareas/{base_temporal}/vistas").json()
    assert lista["archivos"] == ["m.html"] and lista["puerto"] == 49999
    assert TestClient(panel.app).get(f"/vista/{vista.TOKEN}/{base_temporal}/m.html").status_code == 404  # no en el panel


def test_el_informe_del_doctor_no_lleva_secretos(monkeypatch):
    from puente import doctor
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-muy-secreta-123")
    filas = [doctor._r("Llaves", "x", "error", "falló con sk-muy-secreta-123"),
             doctor._r("Equipo", "y", "ok", str(Path.home() / "carpeta"))]
    texto = doctor.informe(filas)
    assert "sk-muy-secreta-123" not in texto and "«oculta»" in texto
    assert str(Path.home()) not in texto and "%USERPROFILE%" in texto


def test_una_revision_rota_no_tumba_al_doctor(monkeypatch):
    from puente import doctor
    for nombre in ("python", "herramientas", "servicio_opencode", "proyectos", "claude_code", "datos"):
        monkeypatch.setattr(doctor, nombre, lambda: [])
    monkeypatch.setattr(doctor, "ollama", lambda: 1 / 0)
    filas = doctor.revisar()
    assert any(f["nombre"] == "ollama" and f["estado"] == "error" and "ZeroDivisionError" in f["detalle"] for f in filas)


def test_el_doctor_ve_proyectos_rotos(registro_temporal):
    from puente import doctor
    with open(priv.ARCHIVO, "a", encoding="utf-8") as f:
        f.write(f"\nmovido:\n  ruta: {registro_temporal / 'ya-no-esta'}\n  privacidad: solo_local\n")
    filas = {f["nombre"]: f for f in doctor.proyectos()}
    assert filas["movido"]["estado"] == "error" and "no existe" in filas["movido"]["detalle"]
    assert filas["secreto"]["estado"] == "aviso" and "git" in filas["secreto"]["detalle"]


def test_el_doctor_limpia_worktrees_huerfanos_sin_tocar_el_entorno(repo_temporal, tmp_path, monkeypatch):
    from puente import aislamiento, doctor
    monkeypatch.setattr(registro, "DATOS", tmp_path)  # base vacía: ninguna tarea reclama el worktree
    monkeypatch.setattr(doctor, "WORKTREES", aislamiento.WORKTREES)
    w = aislamiento.crear(str(repo_temporal), "proyecto", 5)
    assert [d.name for d in doctor.huerfanos()] == ["proyecto-5"]
    assert "proyecto-5" in doctor.arreglar("limpiar_worktrees")
    assert not Path(w["directorio"]).exists() and (repo_temporal / ".venv" / "marca.txt").exists()
    assert doctor.huerfanos() == []


def test_las_llaves_se_guardan_sin_romper_el_env_y_nunca_se_muestran(tmp_path, monkeypatch):
    from puente import llaves
    env = tmp_path / ".env"
    env.write_text("# mis llaves\nNVIDIA_API_KEY=nvapi-vieja-0000\nOTRA=1\n", encoding="utf-8")
    monkeypatch.setattr(llaves, "ENV", env)
    for var in ("NVIDIA_API_KEY", "DEEPSEEK_API_KEY"):  # para que monkeypatch las restaure al final
        monkeypatch.setenv(var, "x")
    assert llaves.guardar({"NVIDIA_API_KEY": "nvapi-nueva-12345678", "DEEPSEEK_API_KEY": "sk-deep-abcdefgh9876"}) \
        == ["DEEPSEEK_API_KEY", "NVIDIA_API_KEY"]
    texto = env.read_text(encoding="utf-8")
    assert "# mis llaves" in texto and "OTRA=1" in texto and "nvapi-vieja" not in texto
    assert "NVIDIA_API_KEY=nvapi-nueva-12345678" in texto and "DEEPSEEK_API_KEY=sk-deep-abcdefgh9876" in texto
    vistas = {l["variable"]: l for l in llaves.estado()}
    assert vistas["DEEPSEEK_API_KEY"]["final"] == "9876" and "sk-deep" not in str(llaves.estado())
    with pytest.raises(ValueError):
        llaves.guardar({"OPENAI_API_KEY": "con espacios no vale"})
    with pytest.raises(ValueError):
        llaves.guardar({"OPENCODE_SERVER_PASSWORD": "la-maneja-neutron"})
    llaves.guardar({}, quitar=["NVIDIA_API_KEY"])
    assert "NVIDIA_API_KEY=\n" in env.read_text(encoding="utf-8") and not vistas.get("x")


def test_las_memorias_viajan_entre_equipos_sin_perder_nada(registro_temporal, monkeypatch):
    import os
    import time as reloj
    monkeypatch.setattr(memoria, "MEMORIAS", registro_temporal / "claude-projects")
    monkeypatch.setattr(memoria, "LLEVAR", registro_temporal / "usb" / "memorias-claude")
    aqui = memoria.carpeta_claude(str(registro_temporal / "secreto"))
    aqui.mkdir(parents=True)
    (aqui / "decision.md").write_text("versión del equipo A", encoding="utf-8")
    (aqui / "MEMORY.md").write_text("- [Decisión](decision.md)\n", encoding="utf-8")
    assert any(h.startswith("secreto") for h in memoria.sincronizar())
    llevada = memoria.LLEVAR / "secreto"
    assert (llevada / "decision.md").read_text(encoding="utf-8") == "versión del equipo A"
    # En el otro equipo se cambió una memoria y se agregó otra al índice.
    (llevada / "decision.md").write_text("versión del equipo B", encoding="utf-8")
    futuro = reloj.time() + 100
    os.utime(llevada / "decision.md", (futuro, futuro))
    (llevada / "MEMORY.md").write_text("- [Decisión](decision.md)\n- [Otra](otra.md)\n", encoding="utf-8")
    memoria.sincronizar()
    assert (aqui / "decision.md").read_text(encoding="utf-8") == "versión del equipo B"
    assert [f.read_text(encoding="utf-8") for f in (aqui / ".respaldo").iterdir()] == ["versión del equipo A"]
    assert "- [Otra](otra.md)" in (aqui / "MEMORY.md").read_text(encoding="utf-8")
    assert memoria.sincronizar() == []  # ya iguales: no hay ida y vuelta


def test_un_proyecto_dentro_de_otro_no_trae_su_copia_vieja_de_la_memoria(registro_temporal, monkeypatch):
    monkeypatch.setattr(memoria, "MEMORIAS", registro_temporal / "claude-projects")
    monkeypatch.setattr(memoria, "LLEVAR", registro_temporal / "usb")
    madre = registro_temporal / "madre"
    (madre / "hija").mkdir(parents=True)
    monkeypatch.setattr(memoria, "proyectos", lambda: {"hija": {"ruta_abs": str(madre / "hija")},
                                                       "madre": {"ruta_abs": str(madre)}})
    aqui = memoria.carpeta_claude(str(madre))
    aqui.mkdir(parents=True)
    (aqui / "nota.md").write_text("actual", encoding="utf-8")
    (memoria.LLEVAR / "hija").mkdir(parents=True)
    (memoria.LLEVAR / "hija" / "vieja.md").write_text("de la copia vieja", encoding="utf-8")
    memoria.sincronizar()
    assert (memoria.LLEVAR / "madre" / "nota.md").is_file()
    assert not (aqui / "vieja.md").exists()


def test_un_renglon_editado_del_indice_no_vuelve_duplicado(tmp_path):
    origen, destino = tmp_path / "usb", tmp_path / "local"
    origen.mkdir(), destino.mkdir()
    (origen / "MEMORY.md").write_text("- [Decisión](decision.md) — texto viejo\n- [Otra](otra.md)\n", encoding="utf-8")
    (destino / "MEMORY.md").write_text("- [Decisión](decision.md) — texto nuevo\n", encoding="utf-8")
    memoria._fusionar(origen, destino)
    assert (destino / "MEMORY.md").read_text(encoding="utf-8").splitlines() == [
        "- [Decisión](decision.md) — texto nuevo", "- [Otra](otra.md)"]


def test_la_jaula_frena_memoria_red_y_procesos_rezagados(base_temporal, monkeypatch):
    import time as reloj
    import psutil
    from puente import config
    monkeypatch.setitem(config.CONFIG, "laboratorio", {"memoria_mb": 200, "procesos": 32})
    py = f'"{sys.executable}" -c'
    v = laboratorio.correr(base_temporal, f'{py} "b = bytearray(500 * 1024**2); print(\'no se frenó\')"')
    assert v["estado"] == "fallo" and "MemoryError" in v["salida"]
    v = laboratorio.correr(base_temporal, f'{py} "import urllib.request as u; u.urlopen(\'http://example.com\', timeout=5)"')
    assert v["estado"] == "fallo" and "no se frenó" not in v["salida"]
    # Un comando que deja un hijo vivo: termina al instante y el hijo muere con la jaula.
    inicio = reloj.time()
    v = laboratorio.correr(base_temporal, f'{py} "import subprocess,sys; '
                                          f'p = subprocess.Popen([sys.executable, \'-c\', \'import time; time.sleep(60)\']); '
                                          f'print(p.pid)"')
    assert v["estado"] == "paso" and reloj.time() - inicio < 15
    hijo = int(v["salida"].strip().splitlines()[-1])
    reloj.sleep(1)
    assert not psutil.pid_exists(hijo) or psutil.Process(hijo).status() == psutil.STATUS_ZOMBIE


def test_tope_de_gasto(base_temporal, tmp_path, monkeypatch):
    from puente import gasto
    monkeypatch.setattr(gasto, "TOPES", tmp_path / "topes.json")
    assert gasto.es_pago("deepseek/deepseek-v4-pro") and gasto.es_pago("openai/gpt-5.3-codex")
    assert not any(gasto.es_pago(m) for m in ("opencode/deepseek-v4.1-flash-free", "nvidia/z-ai/glm-5.3", "ollama/x"))
    gasto.guardar_topes(0.5, 10)
    registro.actualizar_tarea(registro.conectar(), base_temporal, costo_usd=0.6)
    with pytest.raises(gasto.TopeDeGasto, match="de hoy"):
        gasto.exigir("deepseek/deepseek-v4-pro")
    gasto.exigir("opencode/deepseek-v4.1-flash-free")  # lo gratis nunca se frena
    gasto.guardar_topes(0, 0)
    with pytest.raises(gasto.TopeDeGasto):
        gasto.exigir("openai/gpt-5.3-codex")
    with pytest.raises(ValueError):
        gasto.guardar_topes(-1, 5)


def test_con_el_tope_alcanzado_el_gratis_no_pasa_al_de_pago(base_temporal, tmp_path, monkeypatch):
    from puente import config, gasto
    _git(tmp_path, "init", "-q")
    monkeypatch.setattr(gasto, "TOPES", tmp_path / "topes.json")
    gasto.guardar_topes(0, 0)
    monkeypatch.setitem(config.CONFIG["opencode"], "parar_tras_fallos", 0)  # aquí se prueba el tope de gasto
    monkeypatch.setitem(config.CONFIG["opencode"], "aislar", False)
    monkeypatch.setitem(config.CONFIG["opencode"], "escalera", ["opencode/a-free", "nvidia/nemotron", "deepseek/pago"])
    monkeypatch.setattr(opencode, "iniciar_servidor", lambda: True)
    registro.actualizar_tarea(registro.conectar(), base_temporal, modelo="opencode/a-free")
    usados = []
    monkeypatch.setattr(opencode, "ejecutar", lambda d, e, modelo, t, **kw: usados.append(modelo) or _resultado([]))
    r = laboratorio.delegar_correr(base_temporal)
    # Lo gratis (incluido NVIDIA) se intenta; el de pago lo frena el tope en 0.
    assert usados == ["opencode/a-free", "nvidia/nemotron"] and r["modelo"] == "nvidia/nemotron"
    textos = [f["texto"] for f in registro.conectar().execute("SELECT texto FROM eventos")]
    assert any("no pasó a deepseek/pago" in t for t in textos)


def test_el_broker_no_entrega_llaves_y_frena_con_el_tope(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from puente import broker, gasto
    c = TestClient(broker.app)
    assert c.post("/inventado/v1/x").status_code == 404
    monkeypatch.setattr(broker, "llave", lambda variable: "")
    r = c.post("/deepseek/v1/chat/completions", json={"model": "deepseek-v4-pro"},
               headers={"Authorization": "Bearer neutron-broker"})
    assert r.status_code == 401 and "Tus llaves" in r.json()["error"]["message"]
    assert c.post("/deepseek/v1/chat/completions", headers={"Authorization": "Bearer otra"}).status_code == 401
    monkeypatch.setattr(broker, "llave", lambda variable: "sk-real-que-no-debe-salir")

    def tope(modelo):
        raise gasto.TopeDeGasto("Tope de gasto de hoy alcanzado")
    monkeypatch.setattr(gasto, "exigir", tope)
    r = c.post("/deepseek/v1/chat/completions", json={"model": "deepseek-v4-pro"},
               headers={"Authorization": "Bearer neutron-broker"})
    assert r.status_code == 429 and "Tope" in r.json()["error"]["message"] and "sk-real" not in r.text


def test_opencode_serve_arranca_sin_llaves(tmp_path, monkeypatch):
    import subprocess as sp
    monkeypatch.setattr(opencode, "LOG", tmp_path / "log")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-no")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-no")
    monkeypatch.setenv("OPENCODE_SERVER_PASSWORD", "la-necesita")
    visto = {}
    monkeypatch.setattr(sp, "Popen", lambda comando, **kw: visto.update(kw["env"]))
    opencode._lanzar("opencode.exe", 4096)
    assert "DEEPSEEK_API_KEY" not in visto and "OPENAI_API_KEY" not in visto
    assert visto["OPENCODE_SERVER_PASSWORD"] == "la-necesita" and visto["OPENCODE_CONFIG"].endswith("opencode.json")


def test_pedir_a_neutron_arma_el_pedido_y_valida(registro_temporal, monkeypatch):
    llamados = []
    monkeypatch.setattr(laboratorio, "delegar_inicio", lambda ruta, espec, titulo, modelo, **kw:
                        llamados.append((ruta, espec, titulo, kw)) or 5)
    with pytest.raises(ValueError, match="registrado"):
        laboratorio.pedir("no-existe", "¿dónde se usa vexa en el proyecto?")
    with pytest.raises(ValueError, match="más"):
        laboratorio.pedir("orquestador", "hola")
    with pytest.raises(ValueError, match="modo"):
        laboratorio.pedir("orquestador", "¿dónde se usa vexa en el proyecto?", modo="otro")
    assert laboratorio.pedir("orquestador", "¿Dónde se usa vexa en el proyecto?", modo="informacion") == 5
    ruta, espec, titulo, kw = llamados[0]
    assert "Pedido del dueño" in espec and "No cambies ningún archivo" in espec and titulo.startswith("❓")
    assert kw == {"origen": "dueno", "modo": "informacion"}
    laboratorio.pedir("orquestador", "Cambia vexa por otra librería de voz", modo="desarrollo")
    assert "agrega o actualiza sus tests" in llamados[1][1] and llamados[1][3]["modo"] == "desarrollo"


def test_pausar_guarda_lo_hecho_y_retomar_sigue_en_el_mismo_worktree(base_temporal, monkeypatch):
    con = registro.conectar()
    registro.actualizar_tarea(con, base_temporal, estado="en_curso", rama="neutron/tarea-1", sesion="s1")
    monkeypatch.setattr(opencode, "abortar", lambda sesion, directorio: True)
    laboratorio.pausar(base_temporal)
    assert registro.tarea(con, base_temporal)["estado"] == "pausada"
    monkeypatch.setattr(opencode, "ejecutar", lambda *a, **kw: _resultado(["a.py"]) | {"abortada": True})
    r = laboratorio.delegar_correr(base_temporal)  # el hilo que corría ve el aborto
    assert r["estado"] == "pausada" and registro.tarea(con, base_temporal)["estado"] == "pausada"
    assert any(p["tarea_id"] == base_temporal for p in laboratorio.pendientes())
    capturado = {}
    monkeypatch.setattr(laboratorio, "delegar_inicio", lambda ruta, espec, titulo, modelo, **kw:
                        capturado.update(kw, modelo=modelo, espec=espec) or 77)
    assert laboratorio.preparar_retomar(base_temporal, "sigue con los tests") == 77
    assert capturado["continuar_de"]["rama"] == "neutron/tarea-1" and capturado["modelo"] == "deepseek/deepseek-v4-pro"
    assert "retoma donde quedó" in capturado["espec"] and "sigue con los tests" in capturado["espec"]
    assert registro.tarea(con, base_temporal)["estado"] == "retomada"


def test_un_pedido_de_informacion_no_puede_escribir(base_temporal, monkeypatch):
    registro.actualizar_tarea(registro.conectar(), base_temporal, modo="informacion", origen="dueno",
                              modelo="deepseek/deepseek-v4-pro")
    visto = {}
    monkeypatch.setattr(opencode, "ejecutar", lambda *a, herramientas=None, **kw:
                        visto.update(h=herramientas) or _resultado([]) | {"resumen_ejecutor": "vexa está en 3 sitios"})
    r = laboratorio.delegar_correr(base_temporal)
    assert visto["h"] == opencode.SOLO_LECTURA and r["estado"] == "respondida"
    assert laboratorio.paquete(base_temporal)["respuesta"] == "vexa está en 3 sitios"
    assert any(p["tarea_id"] == base_temporal for p in laboratorio.pendientes())  # espera a Claude


def test_el_perfil_del_proyecto_se_edita_sin_romper_el_yaml(registro_temporal):
    p = catalogo.actualizar("secreto", {"verificacion": "pytest -q", "compilar": "compilar.ps1", "memoria_mb": "4096"})
    assert p["verificacion"] == "pytest -q" and p["compilar"] == "compilar.ps1" and str(p["memoria_mb"]) == "4096"
    catalogo.actualizar("secreto", {"compilar": "otro.ps1", "verificacion": ""})
    p = catalogo.listar()["secreto"]
    assert p["compilar"] == "otro.ps1" and "verificacion" not in p and p["privacidad"] == "solo_local"
    texto = priv.ARCHIVO.read_text(encoding="utf-8")
    assert "# comentario que debe quedar" in texto and "# nota" in texto
    with pytest.raises(ValueError, match="perfil"):
        catalogo.actualizar("secreto", {"ruta": "D:\\otra"})
    with pytest.raises(ValueError, match="número"):
        catalogo.actualizar("secreto", {"memoria_mb": "mucha"})


def test_migrar_a_productivo_desde_una_copia_limpia_y_volver(repo_temporal, registro_temporal, tmp_path, monkeypatch):
    from puente import aislamiento, produccion
    monkeypatch.setattr(produccion, "RELEASES", tmp_path / "releases")
    monkeypatch.setattr(produccion, "WORKTREES", aislamiento.WORKTREES)
    catalogo.agregar("app", str(repo_temporal), "permite_nube")
    compilar = (f'"{sys.executable}" -c "import pathlib; pathlib.Path(\'dist\').mkdir(); '
                f'pathlib.Path(\'dist/app.exe\').write_bytes(pathlib.Path(\'a.py\').read_bytes())"')
    catalogo.actualizar("app", {"compilar": compilar})
    (repo_temporal / "sin_commit.py").write_text("no entra")  # lo que no tiene commit no se compila
    v1 = produccion.migrar("app")
    assert [a["nombre"] for a in v1["artefactos"]] == ["app.exe"] and len(v1["artefactos"][0]["sha256"]) == 64
    assert produccion.actual("app") == v1["version"]
    assert f"neutron/release-{v1['version']}" in aislamiento._git(repo_temporal, "tag")
    assert not any(d.name.startswith("app-release") for d in aislamiento.WORKTREES.iterdir())  # copia borrada
    (repo_temporal / "a.py").write_text("x = 2\n")
    _git(repo_temporal, "commit", "-qam", "segunda versión")
    import time as reloj
    reloj.sleep(1.1)  # la versión lleva la hora con segundos
    v2 = produccion.migrar("app")
    assert [c.split(" ", 1)[1] for c in v2["cambios"]] == ["segunda versión"]
    # Compiló el commit nuevo (git en Windows puede poner CRLF al sacar la copia).
    assert (produccion.carpeta_version("app", v2["version"]) / "app.exe").read_bytes().strip() == b"x = 2"
    produccion.marcar_actual("app", v1["version"])  # rollback
    assert produccion.actual("app") == v1["version"] and len(produccion.versiones("app")) == 2
    catalogo.actualizar("app", {"compilar": f'"{sys.executable}" -c "raise SystemExit(3)"'})
    with pytest.raises(RuntimeError, match="código 3"):
        produccion.migrar("app")
    assert produccion.estado("app")["ultimo_error"] and produccion.actual("app") == v1["version"]


def test_separar_modelo():
    assert opencode.separar_modelo("nvidia/z-ai/glm-5.3") == {"providerID": "nvidia", "modelID": "z-ai/glm-5.3"}


def test_opencode_2_partes_permisos_y_escalera(tmp_path, monkeypatch):
    # OpenCode 2: la herramienta viene en 'name', el archivo en 'path' y la consola se llama 'shell'.
    leer = {"type": "tool", "name": "read", "state": {"status": "completed", "input": {"path": "src/saludo.py"}}}
    assert opencode.describir_parte(leer) == "leyó saludo.py"
    shell = {"type": "tool", "name": "shell", "state": {"status": "running", "input": {"command": "pytest -q"}}}
    assert opencode.describir_parte(shell) == "corriendo: pytest -q"
    # Dentro del worktree se concede; fuera (o una carpeta hermana con el mismo prefijo), se niega.
    wt = tmp_path / "wt-1"
    assert opencode._permiso_v2({"action": "read", "resources": [str(wt / "a.py")]}, str(wt)) == "once"
    assert opencode._permiso_v2({"action": "read", "resources": [str(tmp_path / "wt-10" / "a.py")]}, str(wt)) == "reject"
    assert opencode._permiso_v2({"action": "external_directory", "resources": ["*"]}, str(wt)) == "reject"
    # La versión más nueva del CLI de la app gana a una vieja.
    assert opencode._version(Path("2.10.0-x64")) > opencode._version(Path("2.9.9-x64"))
    # Sin OpenCode 2, la escalera se salta los gratis de OpenCode.
    monkeypatch.setitem(opencode.CONFIG["opencode"], "escalera", ["opencode/deepseek-v4.1-flash-free", "nvidia/z-ai/glm-5.3"])
    monkeypatch.setattr(opencode, "hay_v2", lambda: False)
    assert laboratorio.escalera() == ["nvidia/z-ai/glm-5.3"]
    monkeypatch.setattr(opencode, "hay_v2", lambda: True)
    assert laboratorio.escalera()[0] == "opencode/deepseek-v4.1-flash-free"


def test_una_tarea_no_toca_los_servicios_reales_y_sabe_instalar(tmp_path, monkeypatch):
    from puente import broker, config
    # Lo que corre la IA lleva NEUTRON_EJECUTOR: ni broker ni OpenCode se relanzan desde ahí.
    monkeypatch.setenv("NEUTRON_EJECUTOR", "1")
    assert config.dentro_de_tarea()
    monkeypatch.setattr(broker, "_salud", lambda: {"huella": "otra"})
    monkeypatch.setattr(broker.subprocess, "Popen", lambda *a, **k: pytest.fail("una tarea relanzó el broker"))
    assert broker.asegurar() is True
    monkeypatch.setattr(opencode, "disponible", lambda: False)
    monkeypatch.setattr(opencode, "_lanzar", lambda *a: pytest.fail("una tarea relanzó OpenCode"))
    assert opencode.iniciar_servidor() is False
    # Con .venv propio, la tarea de desarrollo recibe cómo instalar ahí (y solo ahí).
    assert laboratorio.nota_entorno(str(tmp_path)) == ""
    (tmp_path / ".venv" / "Scripts").mkdir(parents=True)
    (tmp_path / ".venv" / "Scripts" / "python.exe").write_text("")
    assert r"uv pip install --python .venv\Scripts\python.exe" in laboratorio.nota_entorno(str(tmp_path))


def test_la_jaula_corta_internet_pero_deja_el_propio_equipo(tmp_path, monkeypatch):
    from puente import jaula
    monkeypatch.setattr(jaula, "carpeta", lambda tid: tmp_path)
    env = jaula.entorno(1)
    assert env["HTTPS_PROXY"] == jaula.PROXY_MUERTO
    assert "127.0.0.1" in env["NO_PROXY"] and "localhost" in env["no_proxy"]


def test_un_comando_en_marcha_no_es_silencio_del_modelo():
    """La tarea 145 terminó bien y el vigilante la cortó justo al acabar los 5 min de su suite de pruebas."""
    assert opencode.comando_corriendo([{"state": {"status": "completed"}}, {"state": {"status": "running"}}])
    assert not opencode.comando_corriendo([{"state": {"status": "completed"}}, {"type": "text"}])
