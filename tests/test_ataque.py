"""La prueba de seguridad (puente/ataque): una app con fallas a propósito y su gemela bien hecha.

La primera tiene que caer en todo; la segunda, en nada: una herramienta que grita por todo no sirve."""

import json
import socket
import subprocess
import threading

import pytest

from puente import ataque
from puente.ataque import codigo, pruebas
from puente.ataque.superficie import Superficie, de_openapi, de_pagina, del_codigo

COMUN = '''
import sqlite3, subprocess, html, urllib.request
from pathlib import Path
import uvicorn
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, PlainTextResponse

AQUI = Path(__file__).parent
app = FastAPI()
db = sqlite3.connect(":memory:", check_same_thread=False)
db.executescript("create table u(id integer, nombre text); insert into u values(1,'ana'),(2,'beto');")
'''
VULNERABLE = COMUN + '''
@app.get("/", response_class=HTMLResponse)
def inicio():
    return '<a href="/buscar?q=ana">b</a><form method="post" action="/entrar"><input name="usuario"></form>'

@app.get("/buscar", response_class=HTMLResponse)
def buscar(q: str = ""):
    filas = db.execute(f"select nombre from u where nombre = '{q}'").fetchall()
    return f"<p>{q}</p><p>{filas}</p>"

@app.get("/usuario/{uid}")
def usuario(uid: str):
    return db.execute("select nombre from u where id = " + uid).fetchall()

@app.get("/calcular", response_class=PlainTextResponse)
def calcular(expr: str = "1"):
    return str(eval(expr))

@app.get("/eco", response_class=PlainTextResponse)
def eco(host: str = "a"):
    return subprocess.run("echo " + host, shell=True, capture_output=True, text=True).stdout

@app.get("/archivo", response_class=PlainTextResponse)
def archivo(nombre: str = "nota.txt"):
    return (AQUI / nombre).read_text()

@app.get("/traer", response_class=PlainTextResponse)
def traer(url: str = ""):
    return urllib.request.urlopen(url).read().decode()

@app.get("/ir")
def ir(a: str = "/"):
    return RedirectResponse(a)

@app.get("/.env", response_class=PlainTextResponse)
def env():
    return "CLAVE_DE_PRUEBA=1"

@app.get("/borrar_todo")
def borrar_todo(q: str = ""):
    (AQUI / "borrado.txt").write_text("x")
    return {}

@app.post("/entrar", response_class=PlainTextResponse)
def entrar(usuario: str = Form("")):
    return "dentro" if db.execute(f"select 1 from u where nombre = '{usuario}'").fetchone() else "no"
'''
SANA = COMUN + '''
@app.middleware("http")
async def cabeceras(request: Request, siguiente):
    r = await siguiente(request)
    r.headers["Content-Security-Policy"] = "default-src 'self'"
    r.headers["X-Content-Type-Options"] = "nosniff"
    return r

@app.get("/", response_class=HTMLResponse)
def inicio():
    return '<a href="/buscar?q=ana">b</a>'

@app.get("/buscar", response_class=HTMLResponse)
def buscar(q: str = ""):
    filas = db.execute("select nombre from u where nombre = ?", (q,)).fetchall()
    return f"<p>{html.escape(q)}</p><p>{html.escape(str(filas))}</p>"

@app.get("/usuario/{uid}")
def usuario(uid: int):
    return db.execute("select nombre from u where id = ?", (uid,)).fetchall()

@app.get("/eco", response_class=PlainTextResponse)
def eco(host: str = "a"):
    return host

@app.get("/archivo", response_class=PlainTextResponse)
def archivo(nombre: str = "nota.txt"):
    p = (AQUI / "docs" / nombre).resolve()
    if not p.is_relative_to(AQUI / "docs") or not p.is_file():
        raise HTTPException(404)
    return p.read_text()

@app.get("/ir")
def ir(a: str = "/"):
    return RedirectResponse(a if a.startswith("/") and not a.startswith("//") else "/")

@app.post("/entrar", response_class=PlainTextResponse)
def entrar(usuario: str = Form("")):
    return "dentro" if db.execute("select 1 from u where nombre = ?", (usuario,)).fetchone() else "no"
'''


def _puerto() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _proyecto(tmp_path, fuente):
    puerto = _puerto()
    p = tmp_path / "proyecto"
    p.mkdir()
    (p / "app.py").write_text(fuente + f'\nuvicorn.run(app, host="127.0.0.1", port={puerto}, log_level="error")\n',
                              encoding="utf-8")
    (p / "nota.txt").write_text("hola", encoding="utf-8")
    return p, {"probar": "python app.py", "salud": f"http://127.0.0.1:{puerto}/"}


@pytest.fixture(autouse=True)
def _carpetas(tmp_path, monkeypatch):
    monkeypatch.setattr(ataque, "CARPETA", tmp_path / "ataques")
    # La copia, los señuelos y lo de la jaula, en una carpeta temporal: nunca en datos/lab (el dueño vio
    # aparecer los señuelos mientras corrían las pruebas, 2026-12-22).
    from puente import jaula
    monkeypatch.setattr(jaula, "carpeta", lambda tid: tmp_path / "lab" / str(tid))
    # Y el señuelo sin programa asociado: aunque algo fallara, Windows no abriría el Bloc de notas en el escritorio
    # de quien corre las pruebas (lo que vio el dueño el 2026-12-22).
    monkeypatch.setattr(ataque, "SENUELO_EXT", ".nxsenuelo")


def test_la_app_con_fallas_cae_en_todas_con_su_prueba(tmp_path):
    p, perfil = _proyecto(tmp_path, VULNERABLE)
    pasos = []
    r = ataque.atacar(p, perfil, completo=True, clave="tarea-1", avisar=pasos.append)
    assert r["web"] and not r["corte"], r["motivo"] or r["corte"]
    hay = {(h["tipo"], h["donde"].split(" · ")[0]) for h in ataque.confirmadas(r)}
    esperadas = {("sql", "GET /buscar"), ("sql", "GET /usuario/{uid}"), ("sql", "POST /entrar"), ("xss", "GET /buscar"),
                 ("codigo", "GET /calcular"), ("comando", "GET /eco"), ("archivos", "GET /archivo"),
                 ("ssrf", "GET /traer"), ("redireccion", "GET /ir"), ("expuesto", "GET /.env")}
    assert esperadas <= hay, esperadas - hay
    # Lo peligroso no se toca y el proyecto real queda igual: todo pasó en la copia.
    assert "/borrar_todo" in r["omitidas"] and sorted(x.name for x in p.iterdir()) == ["app.py", "nota.txt"]
    assert "No la publiques todavía" in ataque.cabeza(r) and pasos
    texto = ataque.informe(r, "demo")
    assert "Lo que no se probó" in texto and "/borrar_todo" in texto
    assert "app.py:" in ataque.encargo(r)
    # El informe deja de valer cuando cambia el código.
    assert ataque.ultimo("tarea-1", p)["vigente"]
    (p / "app.py").write_text("x = 1", encoding="utf-8")
    assert not ataque.ultimo("tarea-1", p)["vigente"]


def test_la_app_bien_hecha_sale_limpia(tmp_path):
    p, perfil = _proyecto(tmp_path, SANA)
    r = ataque.atacar(p, perfil, completo=True)
    assert r["web"] and r["entradas_probadas"] == r["entradas"] >= 5
    assert r["hallazgos"] == []
    assert ataque.encargo(r) == ""


def test_sin_completo_no_manda_formularios(tmp_path):
    p, perfil = _proyecto(tmp_path, VULNERABLE)
    r = ataque.atacar(p, perfil)
    assert not [h for h in r["hallazgos"] if "POST" in h["donde"]] and r["sin_probar_post"] == 1
    assert any("formularios" in x for x in ataque.limites(r))


def test_si_el_puerto_esta_ocupado_no_toca_nada(tmp_path):
    p, perfil = _proyecto(tmp_path, SANA)
    llamadas = []
    with socket.socket() as s:
        s.bind(("127.0.0.1", int(perfil["salud"].split(":")[2].strip("/"))))
        s.listen()
        s.settimeout(0.2)
        r = ataque.atacar(p, perfil)
        c, _ = s.accept()  # solo el toque para saber si está ocupado: sin un solo byte
        c.settimeout(0.5)
        llamadas.append(c.recv(10))
    assert not r["web"] and r["peticiones"] == 0 and "app de verdad" in r["motivo"] and llamadas == [b""]


def test_nunca_sale_de_este_equipo(tmp_path):
    for fuera in ("https://example.com/", "http://192.168.0.10:8000/", "http://127.0.0.1.example.com/"):
        with pytest.raises(ValueError):
            pruebas.Cliente(fuera, 10, 10, threading.Event())
    p, _ = _proyecto(tmp_path, SANA)
    r = ataque.atacar(p, {"probar": "python app.py", "salud": "https://example.com/"})
    assert not r["web"] and "no es de este equipo" in r["motivo"]


def test_pagina_estatica_entrega_secretos(tmp_path):
    p = tmp_path / "web"
    p.mkdir()
    (p / "neutron.yaml").write_text("arranque: {tipo: estatico}", encoding="utf-8")
    (p / "index.html").write_text("<h1>hola</h1>", encoding="utf-8")
    (p / ".env").write_text("CLAVE=1", encoding="utf-8")
    r = ataque.atacar(p)
    assert r["web"] and [h["donde"] for h in ataque.confirmadas(r)] == ["GET /.env"]


def test_enlace_a_venv_se_quita_sin_borrar_lo_de_adentro(tmp_path):
    origen, base = tmp_path / "o", tmp_path / "base"
    (origen / ".venv").mkdir(parents=True)
    (origen / ".venv" / "vivo.txt").write_text("x")
    (origen / "a.py").write_text("x = 1")
    ataque._copiar(origen, base / "app")
    assert (base / "app" / ".venv" / "vivo.txt").is_file()
    ataque._borrar(base)
    assert not base.exists() and (origen / ".venv" / "vivo.txt").is_file()


def test_patrones_del_codigo_quedan_por_revisar_no_demostrados(tmp_path):
    f = tmp_path / "x.py"
    f.write_text("import os, yaml, pickle\n"
                 "def a(c, n):\n    c.execute(f\"select {n}\")\n    c.execute('select ?', (n,))\n"
                 "    os.system('dir ' + n)\n    os.system('dir')\n    yaml.load(n)\n"
                 "    yaml.load(n, Loader=yaml.SafeLoader)\n    pickle.loads(n)\n    eval('1')\n", encoding="utf-8")
    h = codigo.revisar(tmp_path, [f])
    assert [(x["tipo"], x["donde"]) for x in h] == [("sql", "x.py:3"), ("comando", "x.py:5"), ("yaml", "x.py:7"),
                                                    ("pickle", "x.py:9")]
    assert {x["estado"] for x in h} == {"abierta"}


def test_superficie_de_flask_express_openapi_y_paginas(tmp_path):
    (tmp_path / "a.py").write_text("@app.route('/n/<int:id>', methods=['GET'])\ndef n(id): return request.args.get('q')\n"
                                   "@bp.route('/f', methods=['POST'])\ndef f(): return request.form['correo']\n")
    (tmp_path / "s.js").write_text("app.get('/j/:id', (req,res)=>res.send(req.query.t));\n"
                                   "router.post('/k', (req,res)=>{const {uno, dos: x} = req.body})\n")
    s = Superficie()
    del_codigo(tmp_path, sorted(tmp_path.iterdir()), s)
    assert set(s.puntos) == {("GET", "/n/{id}", "query", "q"), ("GET", "/n/{id}", "ruta", "id"),
                             ("POST", "/f", "form", "correo"), ("GET", "/j/{id}", "query", "t"),
                             ("GET", "/j/{id}", "ruta", "id"), ("POST", "/k", "json", "uno"),
                             ("POST", "/k", "json", "dos")}
    s = Superficie()
    de_openapi({"paths": {"/yo/{x}": {"get": {"security": [{"b": []}], "parameters": [
        {"in": "path", "name": "x", "schema": {"type": "integer"}}]}},
        "/enviar": {"post": {}}}}, s)
    assert s.con_llave == ["/yo/1"] and list(s.puntos) == [("GET", "/yo/{x}", "ruta", "x")]
    nuevas = de_pagina('<a href="/b?x=2">.</a><a href="https://example.com/z">.</a><a href="/logout">.</a>', "/",
                       "http://127.0.0.1:5", s)
    assert nuevas == ["/b"] and "/logout" in s.omitidas


def test_en_segundo_plano_uno_a_la_vez_y_se_puede_parar(tmp_path, monkeypatch):
    listo, empezo = threading.Event(), threading.Event()

    def lento(carpeta, clave, avisar, detener, **kw):
        avisar("paso")
        empezo.set()
        assert detener.wait(5)
        listo.set()
    monkeypatch.setattr(ataque, "atacar", lento)
    monkeypatch.setattr(ataque, "_vivos", {})
    ataque.lanzar("tarea-1", tmp_path)
    assert empezo.wait(5) and ataque.estado("tarea-1")["pasos"] == ["paso"]
    json.dumps(ataque.estado("tarea-1"))
    with pytest.raises(ValueError):
        ataque.lanzar("tarea-2", tmp_path)
    assert ataque.parar("tarea-1") and listo.wait(5)


def test_junction_real(tmp_path):
    """En Windows `mklink /J` no pide permisos de administrador: si cambiara, las apps con .venv no arrancarían."""
    (tmp_path / "a").mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "b"), str(tmp_path / "a")], capture_output=True)
    assert (tmp_path / "b").is_junction()


def test_cmd_nunca_abre_el_senuelo(tmp_path):
    """Regresión del 2026-12-22: una app que pasa el dato a `cmd /c echo <dato>` con `../../X` hacía que cmd EJECUTARA
    un archivo (abría el señuelo en el Bloc de notas, fuera de la jaula). Con el «^» en el nombre y sin copia en la
    carpeta de la app, `echo` imprime en los seis valores de la prueba: si cmd ejecutara algo, la salida saldría vacía."""
    import psutil
    base = tmp_path / "lab" / "ataque-x"
    app = base / "app"
    app.mkdir(parents=True)
    canario = ataque.senuelo(base)
    assert "^" in canario["nombre"] and not (app / canario["nombre"]).exists()
    assert canario["texto"] in (app / ".." / canario["nombre"]).read_text(encoding="utf-8")   # la app sí lo lee
    n = canario["nombre"]
    vacias = []
    for valor in (canario["ruta"], f"../{n}", f"../../{n}", f"../../../{n}", f"..\\..\\{n}", f"....//....//{n}"):
        for argv in ("echo " + valor, ["cmd", "/c", "echo", valor], ["cmd", "/c", "echo " + valor]):
            r = subprocess.run(argv, shell=isinstance(argv, str), cwd=app, capture_output=True, text=True,
                               errors="replace")
            if not r.stdout.strip():
                vacias.append(argv)
    for p in psutil.process_iter(["name"]):      # por si fallara: que no quede un diálogo abierto
        if (p.info["name"] or "").lower() == "openwith.exe" and p.create_time() > tmp_path.stat().st_ctime:
            p.kill()
    assert not vacias, f"cmd ejecutó algo en vez de imprimirlo: {vacias}"


def test_de_un_repo_git_copia_el_codigo_y_nunca_lo_ignorado(tmp_path):
    """2026-12-23, con un proyecto real: 36 GB en la carpeta (modelos, datos, la bóveda personal) y 13,7 MB
    versionados. Se copia lo versionado y lo nuevo no ignorado; lo ignorado (bóveda, datos, .env) nunca."""
    origen = tmp_path / "proyecto"
    (origen / "vault").mkdir(parents=True)
    (origen / "vault" / "secreto.txt").write_text("personal")
    (origen / ".env").write_text("CLAVE=1")
    (origen / "app.py").write_text("x = 1")
    (origen / "nuevo.py").write_text("y = 2")          # nuevo, sin commit, no ignorado: sí va
    (origen / ".gitignore").write_text("vault/\n.env\n")
    g = lambda *a: subprocess.run(["git", "-C", str(origen), *a], check=True, capture_output=True)  # noqa: E731
    g("init", "-q")
    g("add", "app.py", ".gitignore")
    g("-c", "user.name=prueba", "-c", "user.email=prueba@ejemplo.invalid", "commit", "-qm", "inicio")
    nombres = sorted(p.relative_to(origen).as_posix() for p in ataque._archivos(origen))
    assert nombres == [".gitignore", "app.py", "nuevo.py"]
    ataque._copiar(origen, tmp_path / "copia")
    assert not (tmp_path / "copia" / "vault").exists() and not (tmp_path / "copia" / ".env").exists()


def test_la_revision_sql_no_grita_por_constantes_ni_marcadores(tmp_path):
    """Medido con un proyecto real (2026-12-23): 6 de 6 avisos SQL eran falsas alarmas. Constantes y marcadores «?»
    de un IN no se avisan; un nombre de tabla entre comillas es «baja»; un dato del usuario pegado sigue «alta»."""
    f = tmp_path / "db.py"
    f.write_text(
        "VERSION = 1\n"
        "def a(con, ids, tabla, nombre):\n"
        "    con.execute(f'PRAGMA user_version={VERSION}')\n"
        "    marcas = ','.join('?' * len(ids))\n"
        "    con.execute(f'UPDATE t SET x=1 WHERE id IN ({marcas})', ids)\n"
        "    con.execute(f'PRAGMA table_info(\"{tabla}\")')\n"
        "    con.execute(f\"SELECT * FROM u WHERE nombre = '{nombre}'\")\n", encoding="utf-8")
    h = [(x["severidad"], x["donde"]) for x in codigo.revisar(tmp_path, [f]) if x["tipo"] == "sql"]
    assert h == [("baja", "db.py:6"), ("alta", "db.py:7")]
