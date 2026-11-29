"""Pruebas de las rutas del panel «modo experto» (puente/rutas/experto.py).

Se montan sobre registro.DATOS en tmp_path y se simulan laboratorio.preparar_reintento,
laboratorio.pausar y consejo.consultar. Nunca se llama a un modelo.
"""

import shutil
import socket
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from puente import cola, consejo, gasto, laboratorio, panel, registro, sala

RAIZ = Path(__file__).resolve().parent.parent
ARCHIVOS = RAIZ / "plantillas" / "programa-archivos"
JUEGO = RAIZ / "plantillas" / "juego-web"


@pytest.fixture
def base(tmp_path, monkeypatch):
    """tareas.db y topes.json en tmp_path, sin tocar los del equipo."""
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(gasto, "TOPES", tmp_path / "topes.json")
    return tmp_path


def _tarea(con, directorio, proyecto="p"):
    return registro.nueva_tarea(con, proyecto=proyecto, tipo="codigo", titulo="tarea",
                                ejecutor="deepseek", modelo="deepseek/deepseek-v4-pro",
                                directorio=str(directorio))


def test_comprobar_copia_de_programa_archivos_devuelve_los_checks_con_paso(base):
    copia = base / "programa-archivos"
    shutil.copytree(ARCHIVOS, copia)
    tid = _tarea(registro.conectar(), copia)
    c = TestClient(panel.app)
    r = c.post(f"/api/experto/tareas/{tid}/comprobar", headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    datos = r.json()
    assert datos["checks"]
    assert all(ch["estado"] == "paso" for ch in datos["checks"])


def test_sala_juego_web_devuelve_url_que_responde_200(base):
    copia = base / "juego-web"
    shutil.copytree(JUEGO, copia)
    tid = _tarea(registro.conectar(), copia)
    c = TestClient(panel.app)
    r = c.post(f"/api/experto/tareas/{tid}/sala", headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    datos = r.json()
    assert datos["url"]
    try:
        assert httpx.get(datos["url"], timeout=5).status_code == 200
        r2 = c.post(f"/api/experto/salas/{datos['id']}/detener", headers={"X-Orq": "1"})
        assert r2.status_code == 200
    finally:
        sala.detener(datos["id"])


def test_sala_de_tarea_con_probar_en_el_perfil_levanta_y_se_detiene(base, monkeypatch):
    carpeta = base / "web"
    carpeta.mkdir()
    (carpeta / "index.html").write_text("<h1>hola</h1>", encoding="utf-8")
    tid = _tarea(registro.conectar(), carpeta)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        puerto = s.getsockname()[1]
    url = f"http://127.0.0.1:{puerto}/"
    monkeypatch.setattr(laboratorio, "perfil",
                        lambda p: {"probar": f"python -m http.server {puerto}", "salud": url})
    c = TestClient(panel.app)
    r = c.post(f"/api/experto/tareas/{tid}/sala", headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    datos = r.json()
    assert datos["tipo"] == "perfil"
    assert datos["url"] == url
    try:
        assert httpx.get(url, timeout=5).status_code == 200
        assert c.post(f"/api/experto/salas/{datos['id']}/detener", headers={"X-Orq": "1"}).status_code == 200
    finally:
        sala.detener(datos["id"])


def test_arranque_guarda_probar_y_salud_y_da_403(base, monkeypatch):
    from puente import privacidad
    archivo = base / "proyectos.yaml"
    archivo.write_text(f"p:\n  ruta: '{base}'\n  privacidad: permite_nube\n", encoding="utf-8")
    monkeypatch.setattr(privacidad, "ARCHIVO", archivo)
    c = TestClient(panel.app)
    assert c.post("/api/experto/proyectos/p/arranque",
                  json={"tipo": "comando", "valor": "python app.py"}).status_code == 403
    r = c.post("/api/experto/proyectos/p/arranque",
               json={"tipo": "comando", "valor": "python app.py", "salud": "http://127.0.0.1:8000/"},
               headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    conf = privacidad.proyectos()["p"]
    assert conf["probar"] == "python app.py"
    assert conf["salud"] == "http://127.0.0.1:8000/"


def test_arranque_web_en_mis_proyectos_escribe_neutron_yaml(base, monkeypatch):
    import yaml
    from puente import config, privacidad
    raiz = base / "mis-proyectos" / "web"
    (raiz / "pagina").mkdir(parents=True)
    (raiz / "pagina" / "index.html").write_text("hola", encoding="utf-8")
    archivo = base / "proyectos.yaml"
    archivo.write_text(f"web:\n  ruta: '{raiz}'\n  privacidad: permite_nube\n", encoding="utf-8")
    monkeypatch.setattr(privacidad, "ARCHIVO", archivo)
    monkeypatch.setattr(config, "RAIZ", base)
    c = TestClient(panel.app)
    r = c.post("/api/experto/proyectos/web/arranque", json={"tipo": "web", "valor": "pagina"},
               headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    cfg = yaml.safe_load((raiz / "neutron.yaml").read_text(encoding="utf-8"))
    assert cfg["arranque"] == {"tipo": "estatico", "carpeta": "pagina", "inicio": "index.html"}


def test_plantilla_tiene_los_botones_de_sin_arranque():
    html = (RAIZ / "puente" / "panel" / "plantilla.html").read_text(encoding="utf-8")
    assert "Es una página o carpeta web" in html
    assert "Es un comando" in html
    assert "Neutron aún no sabe cómo arrancar este proyecto" in html


def test_cambio_encola_una_tarea_nueva(base, monkeypatch):
    con = registro.conectar()
    tid = _tarea(con, base)
    registro.actualizar_tarea(con, tid, estado="por_revisar")
    monkeypatch.setattr(laboratorio, "preparar_reintento", lambda t, modelo, nota: 100)
    c = TestClient(panel.app)
    r = c.post(f"/api/experto/tareas/{tid}/cambio", json={"texto": "cambia el color del botón"},
               headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    assert r.json()["tarea_id"] == 100
    filas = cola.listar()
    assert len(filas) == 1 and filas[0]["tarea_id"] == 100 and filas[0]["proyecto"] == "p"


def test_revision_y_adjuntar_dejan_su_evento(base):
    con = registro.conectar()
    tid = _tarea(con, base)
    c = TestClient(panel.app)
    r1 = c.post(f"/api/experto/tareas/{tid}/revision", json={"texto": "mira la paginación"},
                headers={"X-Orq": "1"})
    r2 = c.post(f"/api/experto/tareas/{tid}/adjuntar",
                json={"asesor": "DeepSeek", "texto": "repite la cabecera en cada página"},
                headers={"X-Orq": "1"})
    assert r1.status_code == 200 and r2.status_code == 200
    textos = [e["texto"] for e in registro.eventos(con, tid)]
    assert any("envió a revisión" in t for t in textos)
    assert any("Asesoría de DeepSeek" in t for t in textos)


def test_consejo_devuelve_las_respuestas(base, monkeypatch):
    monkeypatch.setattr(consejo, "consultar",
                        lambda pregunta, proyecto: {"proyecto": proyecto, "respuestas": [
                            {"modelo": "nvidia/x", "texto": "usa repeatRows", "segundos": 1, "error": ""}]})
    c = TestClient(panel.app)
    r = c.post("/api/experto/consejo", json={"pregunta": "¿cómo pagino?", "proyecto": "p"},
               headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    assert r.json()["respuestas"][0]["modelo"] == "nvidia/x"


def test_parar_todo_pausa_la_fila(base, monkeypatch):
    con = registro.conectar()
    tid1 = _tarea(con, base)
    tid2 = _tarea(con, base)
    registro.actualizar_tarea(con, tid1, estado="por_revisar")
    registro.actualizar_tarea(con, tid2, estado="por_revisar")
    cola.encolar(tid1, "p")
    cola.encolar(tid2, "p")
    pausadas = []
    monkeypatch.setattr(laboratorio, "pausar", lambda tid: pausadas.append(tid))
    c = TestClient(panel.app)
    r = c.post("/api/experto/parar_todo", headers={"X-Orq": "1"})
    assert r.status_code == 200, r.text
    assert r.json()["paradas"] == 2
    assert all(f["estado"] == "pausada" for f in cola.listar())
    assert pausadas == []  # no había tareas en curso


def test_hoy_devuelve_los_numeros(base):
    con = registro.conectar()
    tid = _tarea(con, base)
    registro.actualizar_tarea(con, tid, estado="correcta", costo_usd=0.5)
    c = TestClient(panel.app)
    r = c.get("/api/experto/hoy")
    assert r.status_code == 200, r.text
    datos = r.json()
    assert datos["terminadas_hoy"] >= 1
    assert "hoy" in datos["gasto"]["gastado"] and "diario_usd" in datos["gasto"]["topes"]
    assert isinstance(datos["fila"], list)


def test_las_post_dan_403_sin_x_orq(base):
    c = TestClient(panel.app)
    urls = ["/api/experto/tareas/1/sala", "/api/experto/salas/x/detener",
            "/api/experto/tareas/1/comprobar", "/api/experto/tareas/1/cambio",
            "/api/experto/tareas/1/revision", "/api/experto/consejo",
            "/api/experto/tareas/1/adjuntar", "/api/experto/parar_todo",
            "/api/experto/proyectos/p/arranque"]
    for u in urls:
        assert c.post(u).status_code == 403, u
