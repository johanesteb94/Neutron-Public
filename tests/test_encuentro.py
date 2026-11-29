"""Encuentro entre equipos (puente/encuentro.py) y fusión del tablero (puente/tablero.py).

Los repositorios son git de verdad en tmp_path: lo importante es que dos copias del mismo
proyecto se pongan al día sin pisarse. El tablero usa dos bases SQLite distintas para
comprobar que se fusiona por uid, no por número.
"""

import os
import shutil
import sqlite3
import subprocess

import pytest

from puente import encuentro, registro, tablero
from puente import privacidad as priv
from puente.config import CONFIG, RAIZ

GIT = ["git", "-c", "user.name=prueba", "-c", "user.email=prueba@ejemplo.com"]


def _git(repo, *args, check=True):
    """Git sin ventana, con una identidad fija (los commits de las pruebas no dependen del equipo)."""
    r = subprocess.run([*GIT, "-C", str(repo), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check:
        assert r.returncode == 0, f"git {' '.join(args)}: {r.stdout}{r.stderr}"
    return r


def _clonar(origen, destino):
    r = subprocess.run(["git", "clone", "-q", "--branch", "main", str(origen), str(destino)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert r.returncode == 0, r.stdout + r.stderr


def _escribir(repo, nombre, texto):
    (repo / nombre).write_text(texto, encoding="utf-8")


def _commit(repo, mensaje):
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", mensaje)


@pytest.fixture
def clones(tmp_path):
    """Un origen común y dos clones: «oficina» y «casa», cada uno con su identidad de git."""
    origen = tmp_path / "origen"
    origen.mkdir()
    _git(origen, "init", "-q", "-b", "main")
    _git(origen, "config", "core.autocrlf", "false")  # igual en cualquier equipo
    for nombre, texto in {"comun.txt": "linea\n", "a.txt": "a\n", "b.txt": "b\n",
                          "TABLERO.md": "tablero base\n"}.items():
        _escribir(origen, nombre, texto)
    _commit(origen, "base")
    equipos = []
    for nombre in ("oficina", "casa"):
        destino = tmp_path / nombre
        _clonar(origen, destino)
        _git(destino, "config", "user.name", nombre)
        _git(destino, "config", "user.email", f"{nombre}@ejemplo.com")
        _git(destino, "config", "core.autocrlf", "false")
        equipos.append(destino)
    return tuple(equipos)


@pytest.fixture
def disco(tmp_path):
    """La carpeta del encuentro como queda en el disco: repos/ y datos/."""
    enc = tmp_path / "disco" / "Neutron-encuentro"
    (enc / "repos").mkdir(parents=True)
    (enc / "datos").mkdir()
    return enc


# --- sincronizar_repo -------------------------------------------------------------------------

def test_la_primera_copia_llega_al_disco(clones, disco):
    oficina, _ = clones
    r = encuentro.sincronizar_repo("orquestador", oficina, disco)
    assert "primera copia en el disco" in r["linea"]
    assert (disco / "repos" / "orquestador.git").is_dir()
    assert "base" in _git(oficina, "log", "--format=%s").stdout


def test_un_commit_de_oficina_viaja_a_casa_por_avance_rapido(clones, disco):
    oficina, casa = clones
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    encuentro.sincronizar_repo("orquestador", casa, disco)
    _escribir(oficina, "a.txt", "de oficina\n")
    _commit(oficina, "cambio de oficina")
    r = encuentro.sincronizar_repo("orquestador", oficina, disco)
    assert "llevé 1 cambio" in r["linea"]
    r = encuentro.sincronizar_repo("orquestador", casa, disco)
    assert r["traidos"] == ["cambio de oficina"] and "traje 1" in r["linea"]
    assert (casa / "a.txt").read_text(encoding="utf-8") == "de oficina\n"
    assert not _git(casa, "log", "--merges", "--format=%s").stdout.strip()  # fue avance rápido


def test_si_los_dos_avanzan_se_fusionan_y_los_dos_quedan_con_todo(clones, disco):
    oficina, casa = clones
    for repo in (oficina, casa):
        encuentro.sincronizar_repo("orquestador", repo, disco)
    _escribir(oficina, "a.txt", "de oficina\n")
    _commit(oficina, "cambio de oficina")
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    _escribir(casa, "b.txt", "de casa\n")
    _commit(casa, "cambio de casa")
    r = encuentro.sincronizar_repo("orquestador", casa, disco)
    assert r["traidos"] == ["cambio de oficina"]
    assert (casa / "a.txt").read_text(encoding="utf-8") == "de oficina\n"
    assert (casa / "b.txt").read_text(encoding="utf-8") == "de casa\n"
    # El siguiente trae a oficina el commit de fusión que hizo casa.
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    assert (oficina / "a.txt").read_text(encoding="utf-8") == "de oficina\n"
    assert (oficina / "b.txt").read_text(encoding="utf-8") == "de casa\n"


def test_si_los_dos_cambian_la_misma_linea_choca_y_casa_queda_como_estaba(clones, disco):
    oficina, casa = clones
    for repo in (oficina, casa):
        encuentro.sincronizar_repo("orquestador", repo, disco)
    _escribir(oficina, "comun.txt", "de oficina\n")
    _commit(oficina, "cambio de oficina")
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    _escribir(casa, "comun.txt", "de casa\n")
    _commit(casa, "cambio de casa")
    r = encuentro.sincronizar_repo("orquestador", casa, disco)
    assert "choca" in r["linea"]
    assert r["traidos"] == [] and r["archivos"] == []
    assert (casa / "comun.txt").read_text(encoding="utf-8") == "de casa\n"
    assert not (casa / ".git" / "MERGE_HEAD").exists()
    assert _git(casa, "status", "--porcelain").stdout.strip() == ""


def test_un_archivo_con_cambios_sin_commit_se_avisa_y_no_viaja(clones, disco):
    oficina, _ = clones
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    _escribir(oficina, "a.txt", "sin commit\n")
    r = encuentro.sincronizar_repo("orquestador", oficina, disco)
    assert "sin commit" in r["linea"]
    assert _git(disco / "repos" / "orquestador.git", "show", "main:a.txt").stdout == "a\n"


def test_un_tablero_md_local_no_impide_traer_el_que_lo_cambia(clones, disco):
    """TABLERO.md se regenera solo (GENERADOS): la versión local sin commit no frena la fusión."""
    oficina, casa = clones
    for repo in (oficina, casa):
        encuentro.sincronizar_repo("orquestador", repo, disco)
    _escribir(oficina, "TABLERO.md", "de oficina\n")
    _escribir(oficina, "a.txt", "de oficina\n")
    _commit(oficina, "tablero y a")
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    _escribir(casa, "TABLERO.md", "local sin commit\n")
    r = encuentro.sincronizar_repo("orquestador", casa, disco)
    assert r["traidos"] == ["tablero y a"]
    assert (casa / "TABLERO.md").read_text(encoding="utf-8") == "de oficina\n"
    assert (casa / "a.txt").read_text(encoding="utf-8") == "de oficina\n"


def test_archivo_sin_commit_igual_a_lo_que_llega_no_frena_la_fusion(clones, disco):
    """El mismo contenido sin commit (la carpeta se copió de un equipo al otro): se trae y queda limpio."""
    oficina, casa = clones
    for repo in (oficina, casa):
        encuentro.sincronizar_repo("orquestador", repo, disco)
    _escribir(oficina, "a.txt", "nuevo contenido\n")
    _commit(oficina, "cambio de oficina")
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    _escribir(casa, "a.txt", "nuevo contenido\n")  # sin commit, ya igual a lo que llega
    r = encuentro.sincronizar_repo("orquestador", casa, disco)
    assert r["traidos"] == ["cambio de oficina"]
    assert "1 archivo(s) sin commit ya eran iguales a lo que llegó" in r["linea"]
    assert (casa / "a.txt").read_text(encoding="utf-8") == "nuevo contenido\n"
    assert _git(casa, "status", "--porcelain").stdout.strip() == ""


def test_archivo_sin_commit_distinto_sigue_frenando_y_conserva_lo_suyo(clones, disco):
    oficina, casa = clones
    for repo in (oficina, casa):
        encuentro.sincronizar_repo("orquestador", repo, disco)
    _escribir(oficina, "a.txt", "de oficina\n")
    _commit(oficina, "cambio de oficina")
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    _escribir(casa, "a.txt", "distinto y sin commit\n")
    r = encuentro.sincronizar_repo("orquestador", casa, disco)
    assert r["traidos"] == [] and r["archivos"] == []
    assert "no se trajo nada" in r["linea"]
    assert (casa / "a.txt").read_text(encoding="utf-8") == "distinto y sin commit\n"
    assert not (casa / ".git" / "MERGE_HEAD").exists()


def test_archivo_nuevo_sin_seguimiento_igual_al_que_llega_se_trae(clones, disco):
    oficina, casa = clones
    for repo in (oficina, casa):
        encuentro.sincronizar_repo("orquestador", repo, disco)
    _escribir(oficina, "nuevo.txt", "de oficina\n")
    _commit(oficina, "nuevo de oficina")
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    _escribir(casa, "nuevo.txt", "de oficina\n")  # nuevo, sin seguimiento, ya igual
    r = encuentro.sincronizar_repo("orquestador", casa, disco)
    assert r["traidos"] == ["nuevo de oficina"]
    assert "1 archivo(s) sin commit ya eran iguales a lo que llegó" in r["linea"]
    assert (casa / "nuevo.txt").read_text(encoding="utf-8") == "de oficina\n"
    assert _git(casa, "ls-files", "nuevo.txt").stdout.strip() == "nuevo.txt"
    assert _git(casa, "status", "--porcelain").stdout.strip() == ""


def test_si_la_fusion_choca_por_otro_archivo_lo_apartado_vuelve_a_su_sitio(clones, disco):
    oficina, casa = clones
    for repo in (oficina, casa):
        encuentro.sincronizar_repo("orquestador", repo, disco)
    _escribir(oficina, "comun.txt", "de oficina\n")
    _escribir(oficina, "a.txt", "nuevo a\n")
    _commit(oficina, "cambio de oficina")
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    _escribir(casa, "comun.txt", "de casa\n")
    _git(casa, "add", "comun.txt")
    _git(casa, "commit", "-q", "-m", "cambio de casa")
    _escribir(casa, "a.txt", "nuevo a\n")  # idéntico a lo que llega, pero sin commit
    r = encuentro.sincronizar_repo("orquestador", casa, disco)
    assert "choca" in r["linea"] and r["traidos"] == []
    assert not (casa / ".git" / "MERGE_HEAD").exists()
    assert (casa / "comun.txt").read_text(encoding="utf-8") == "de casa\n"
    assert (casa / "a.txt").read_text(encoding="utf-8") == "nuevo a\n"
    assert _git(casa, "status", "--porcelain", "--", "a.txt").stdout.strip() != ""


def test_un_nombre_con_tildes_tambien_se_reconoce(clones, disco):
    """Sin -z, git escribe «\"d\\303\\255a.md\"» y la ruta no coincidiría con el archivo."""
    oficina, casa = clones
    for repo in (oficina, casa):
        encuentro.sincronizar_repo("orquestador", repo, disco)
    _escribir(oficina, "notas del día.md", "igual\n")
    _commit(oficina, "notas de oficina")
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    _escribir(casa, "notas del día.md", "igual\n")
    r = encuentro.sincronizar_repo("orquestador", casa, disco)
    assert r["traidos"] == ["notas de oficina"] and r["archivos"] == ["notas del día.md"]
    assert "1 archivo(s) sin commit ya eran iguales a lo que llegó" in r["linea"]


def test_crlf_local_y_lf_que_llega_cuentan_como_iguales(clones, disco):
    oficina, casa = clones
    for repo in (oficina, casa):
        encuentro.sincronizar_repo("orquestador", repo, disco)
    (oficina / "comun.txt").write_bytes(b"linea nueva\n")  # el que llega, con LF
    _commit(oficina, "cambio de oficina")
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    _git(casa, "config", "core.autocrlf", "true")
    (casa / "comun.txt").write_bytes(b"linea nueva\r\n")  # mismo texto, finales CRLF
    r = encuentro.sincronizar_repo("orquestador", casa, disco)
    assert r["traidos"] == ["cambio de oficina"]
    assert "1 archivo(s) sin commit ya eran iguales a lo que llegó" in r["linea"]
    assert (casa / "comun.txt").read_text(encoding="utf-8").replace("\r\n", "\n") == "linea nueva\n"


def test_si_el_disco_cambia_de_letra_corrige_la_url_del_remoto(clones, tmp_path, disco):
    oficina, _ = clones
    encuentro.sincronizar_repo("orquestador", oficina, disco)
    nueva = tmp_path / "otro-disco" / "Neutron-encuentro"
    nueva.parent.mkdir()
    shutil.move(str(disco), str(nueva))  # el disco amanece con otra letra
    r = encuentro.sincronizar_repo("orquestador", oficina, nueva)
    url = subprocess.run(["git", "-C", str(oficina), "remote", "get-url", "encuentro"],
                         capture_output=True, text=True, encoding="utf-8").stdout.strip()
    bare = nueva / "repos" / "orquestador.git"
    assert os.path.normcase(os.path.normpath(url)) == os.path.normcase(str(bare))
    assert "al día" in r["linea"]


# --- tablero.fusionar / a_json ----------------------------------------------------------------

@pytest.fixture
def bases(tmp_path, monkeypatch):
    """Dos bases del tablero separadas (y TABLERO.md en tmp_path). Arranca apuntando a la primera."""
    monkeypatch.setattr(tablero, "RAIZ", tmp_path)
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    monkeypatch.setattr(registro, "DATOS", a)
    return a, b


def test_lo_creado_en_una_base_aparece_en_la_otra(bases, monkeypatch):
    a, b = bases
    monkeypatch.setattr(registro, "DATOS", a)
    tablero.agregar("revisar la bomba", detalle="con cuidado", etiqueta="urgente", prioridad=1)
    datos = tablero.a_json()
    monkeypatch.setattr(registro, "DATOS", b)
    cambios = tablero.fusionar(datos)
    items = tablero.listar()
    assert [i["titulo"] for i in items] == ["revisar la bomba"]
    assert items[0]["detalle"] == "con cuidado" and items[0]["prioridad"] == 1
    assert items[0]["notas"][0]["texto"] == "creada por claude"
    assert any("nuevo" in c for c in cambios)


def test_de_un_pendiente_que_ya_existe_gana_el_actualizado_mas_tarde(bases, monkeypatch):
    a, b = bases
    monkeypatch.setattr(registro, "DATOS", a)
    tablero.agregar("uno")
    con = tablero.conectar()
    con.execute("UPDATE tablero SET actualizada = '2020-01-01T00:00:00'")
    con.commit()
    viejo = tablero.a_json()
    monkeypatch.setattr(registro, "DATOS", b)
    tablero.fusionar(viejo)
    # En la primera base el pendiente avanzó después.
    monkeypatch.setattr(registro, "DATOS", a)
    con = tablero.conectar()
    con.execute("UPDATE tablero SET estado = 'tomada', quien = 'casa', "
                "actualizada = '2025-01-01T00:00:00'")
    con.commit()
    nuevo = tablero.a_json()
    monkeypatch.setattr(registro, "DATOS", b)
    assert tablero.fusionar(nuevo)  # hay algo que actualizar
    item = tablero.listar()[0]
    assert item["estado"] == "tomada" and item["quien"] == "casa"
    # La versión vieja ya no puede pisar la nueva.
    assert tablero.fusionar(viejo) == []
    item = tablero.listar()[0]
    assert item["estado"] == "tomada" and item["quien"] == "casa"


def test_las_notas_se_suman_sin_duplicarse_al_fusionar_dos_veces(bases, monkeypatch):
    a, b = bases
    monkeypatch.setattr(registro, "DATOS", a)
    ident = tablero.agregar("uno")
    tablero.nota(ident, "casa", "avance")
    datos = tablero.a_json()
    monkeypatch.setattr(registro, "DATOS", b)
    tablero.fusionar(datos)
    tablero.fusionar(datos)
    notas = tablero.listar()[0]["notas"]
    textos = [n["texto"] for n in notas]
    assert textos == ["creada por claude", "avance"]  # ni una repetida


def test_depende_de_llega_con_los_numeros_de_la_base_que_recibe(bases, monkeypatch):
    a, b = bases
    monkeypatch.setattr(registro, "DATOS", a)
    base = tablero.agregar("base")
    depende = tablero.agregar("depende", depende_de=str(base))
    datos = tablero.a_json()
    assert datos["items"][1]["depende_de"] == [datos["items"][0]["uid"]]
    monkeypatch.setattr(registro, "DATOS", b)
    tablero.agregar("relleno")  # ocupa el #1 de esta base: los números no coinciden
    tablero.fusionar(datos)
    items = {i["titulo"]: i for i in tablero.listar()}
    assert items["base"]["id"] != base
    assert items["depende"]["depende_de"] == str(items["base"]["id"])
    assert items["depende"]["id"] == depende + 1  # en la base que recibe, corrido por «relleno»


def test_dos_copias_de_la_misma_base_dan_los_mismos_uid(bases, tmp_path, monkeypatch):
    a, b = bases
    monkeypatch.setattr(registro, "DATOS", a)
    ident = tablero.agregar("uno")
    tablero.agregar("dos")
    tablero.nota(ident, "casa", "con su nota")
    original = tablero.a_json()
    copia = tmp_path / "copia"
    copia.mkdir()
    fuente = sqlite3.connect(str(a / "tareas.db"))
    destino = sqlite3.connect(str(copia / "tareas.db"))
    with destino:
        fuente.backup(destino)
    fuente.close()
    destino.close()
    monkeypatch.setattr(registro, "DATOS", copia)
    duplicada = tablero.a_json()
    assert [i["uid"] for i in duplicada["items"]] == [i["uid"] for i in original["items"]]
    assert [[n["uid"] for n in i["notas"]] for i in duplicada["items"]] == \
           [[n["uid"] for n in i["notas"]] for i in original["items"]]


# --- _espejo / repos --------------------------------------------------------------------------

def test_espejo_copia_lo_que_falta_o_es_mas_viejo_y_nunca_borra(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    (a / "sub").mkdir(parents=True)
    (b / "sub").mkdir(parents=True)
    (a / "nuevo.txt").write_text("nuevo", encoding="utf-8")
    (a / "sub" / "viejo.txt").write_text("de a, más nuevo", encoding="utf-8")
    (b / "sub" / "viejo.txt").write_text("de b, más viejo", encoding="utf-8")
    (a / "sub" / "atrasado.txt").write_text("de a, más viejo", encoding="utf-8")
    (b / "sub" / "atrasado.txt").write_text("de b, más nuevo", encoding="utf-8")
    (b / "solo_aqui.txt").write_text("no se borra", encoding="utf-8")
    os.utime(a / "sub" / "viejo.txt", (3000, 3000))
    os.utime(b / "sub" / "viejo.txt", (1000, 1000))
    os.utime(a / "sub" / "atrasado.txt", (1000, 1000))
    os.utime(b / "sub" / "atrasado.txt", (3000, 3000))
    copiados = encuentro._espejo(a, b)
    assert copiados == 2
    assert (b / "nuevo.txt").read_text(encoding="utf-8") == "nuevo"
    assert (b / "sub" / "viejo.txt").read_text(encoding="utf-8") == "de a, más nuevo"
    assert (b / "sub" / "atrasado.txt").read_text(encoding="utf-8") == "de b, más nuevo"
    assert (b / "solo_aqui.txt").read_text(encoding="utf-8") == "no se borra"


def test_repos_excluye_el_sandbox_y_los_solo_local_sin_sincronizar(tmp_path, monkeypatch):
    def proyecto(nombre, privacidad, sincronizar=None, git=True):
        ruta = tmp_path / nombre
        ruta.mkdir()
        if git:
            (ruta / ".git").mkdir()
        conf = {"ruta_abs": str(ruta), "privacidad": privacidad}
        if sincronizar is not None:
            conf["sincronizar"] = sincronizar
        return conf

    proyectos = {
        "normal": proyecto("normal", "permite_nube"),
        "orq-sandbox": proyecto("orq-sandbox", "permite_nube"),
        "privado": proyecto("privado", "solo_local"),
        "compartido": proyecto("compartido", "solo_local", sincronizar="si"),
        "sin_git": proyecto("sin_git", "permite_nube", git=False),
    }
    monkeypatch.setattr(priv, "proyectos", lambda: proyectos)
    monkeypatch.setitem(CONFIG, "encuentro", {})
    lista = encuentro.repos()
    nombres = [nombre for nombre, _ in lista]
    assert nombres[0] == "orquestador" and lista[0][1] == RAIZ
    assert "orq-sandbox" not in nombres
    assert "privado" not in nombres
    assert "sin_git" not in nombres
    assert {"normal", "compartido"} <= set(nombres)


# --- buscar -----------------------------------------------------------------------------------

def test_buscar_sin_encuentro_devuelve_none(tmp_path, monkeypatch):
    monkeypatch.setitem(CONFIG, "encuentro", {"ruta": str(tmp_path / "no-existe")})
    monkeypatch.setattr(os, "listdrives", lambda: [str(tmp_path / "sin-disco")], raising=False)
    assert encuentro.buscar() is None


def test_buscar_usa_la_ruta_configurada_y_si_no_las_unidades(tmp_path, monkeypatch):
    enc = tmp_path / "disco" / "Neutron-encuentro"
    enc.mkdir(parents=True)
    (enc / encuentro.MARCA).write_text("x", encoding="utf-8")
    monkeypatch.setitem(CONFIG, "encuentro", {"ruta": str(enc)})
    monkeypatch.setattr(os, "listdrives", lambda: [], raising=False)
    assert encuentro.buscar() == enc
    # Sin ruta configurada, la encuentra en la primera unidad que la tenga.
    monkeypatch.setitem(CONFIG, "encuentro", {})
    monkeypatch.setattr(os, "listdrives", lambda: [str(tmp_path / "disco")], raising=False)
    assert encuentro.buscar() == enc


def test_las_herramientas_viajan_sin_sus_datos_y_solo_si_cambian(tmp_path, monkeypatch):
    aqui, disco = tmp_path / "herramientas", tmp_path / "enc"
    monkeypatch.setattr(encuentro, "HERRAMIENTAS", aqui)
    (aqui / "herramienta" / "node_modules" / "herramienta").mkdir(parents=True)
    (aqui / "herramienta" / "node_modules" / "herramienta" / "package.json").write_text('{"version": "1"}')
    (aqui / "herramienta" / "datos").mkdir()
    (aqui / "herramienta" / "datos" / ".env").write_text("CUENTA=secreta")
    (aqui / "herramienta" / "registro.log").write_text("registro")
    lineas = encuentro.sincronizar_herramientas(disco)
    assert lineas and "llevada al disco" in lineas[0]
    llego = disco / "herramientas" / "herramienta"
    assert (llego / "node_modules" / "herramienta" / "package.json").is_file()
    assert not (llego / "datos").exists() and not (llego / "registro.log").exists()
    assert encuentro.sincronizar_herramientas(disco) == []  # sin cambios no copia nada
    # Lo que llega de otro equipo (un modelo nuevo de Colibri) se trae, y aquí no se borra nada.
    (disco / "herramientas" / "colibri" / "modelos").mkdir(parents=True)
    (disco / "herramientas" / "colibri" / "modelos" / "m.bin").write_bytes(b"x" * 10)
    lineas = encuentro.sincronizar_herramientas(disco)
    assert any("colibri" in l and "traída" in l for l in lineas)
    assert (aqui / "colibri" / "modelos" / "m.bin").is_file() and (aqui / "herramienta" / "datos" / ".env").is_file()
