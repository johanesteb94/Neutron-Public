"""Encargos que se arman solos (2026-11-11): el modelo local propone, el código decide qué llega al encargo."""

import json
import subprocess

import pytest
from fastapi.testclient import TestClient

from puente import encargos, panel


@pytest.fixture
def repo(tmp_path, monkeypatch):
    r = tmp_path / "repo"
    (r / "puente").mkdir(parents=True)
    (r / "tests").mkdir()
    (r / "puente" / "salud.py").write_text("import json\n\n\ndef medir(dias=30):\n    tareas = []\n    return tareas\n",
                                           encoding="utf-8")
    (r / "puente" / "broker.py").write_text("def salud():\n    return 'ok'\n", encoding="utf-8")
    (r / "puente" / "otro.py").write_text("proyecto = 1\ntareas = 2\n", encoding="utf-8")
    (r / "tests" / "test_salud.py").write_text("def test_x():\n    assert True\n", encoding="utf-8")
    (r / "AGENTS.md").write_text("- `puente/salud.py` — mide aciertos por modelo\n- otra cosa\n", encoding="utf-8")
    (r / "plantilla.html").write_text("<!-- Generado por scripts/armar.py -->\nsalud\n", encoding="utf-8")
    for c in (["init", "-q"], ["add", "-A"], ["-c", "user.email=a@b", "-c", "user.name=a", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(r), *c], check=True, capture_output=True)
    monkeypatch.setattr(encargos, "ARCHIVO", tmp_path / "encargos.json")
    monkeypatch.setattr(encargos.privacidad, "exigir_para_cliente", lambda p: p)
    monkeypatch.setattr(encargos.privacidad, "proyectos", lambda: {"p": {"ruta_abs": str(r)}})
    monkeypatch.setattr("puente.lecciones.para_encargo", lambda p, t: "")
    return r


def _modelo(monkeypatch, *respuestas):
    cola = list(respuestas)
    llamadas = []

    def falso(prompt, *a, **k):
        llamadas.append(prompt)
        r = cola.pop(0) if len(cola) > 1 else cola[0]
        return r if isinstance(r, str) else json.dumps(r)
    monkeypatch.setattr(encargos.modelos, "ollama_chat", falso)
    return llamadas


def test_ubicar_prefiere_el_archivo_que_se_llama_como_el_pedido(repo, monkeypatch):
    _modelo(monkeypatch, {"buscar": ["health check", "medir"]})  # una frase se descarta: inflaría a cualquiera
    u = encargos.ubicar(repo, "Que la herramienta salud muestre solo las tareas del proyecto")
    rutas = list(dict.fromkeys(x["ruta"] for x in u))
    assert rutas[0] == "puente/salud.py" and "plantilla.html" not in rutas  # el generado no se toca


def test_validar_quita_lo_que_no_existe_junta_lo_que_choca_y_exige_criterios(repo):
    crudo = {"piezas": [
        {"titulo": "A", "objetivo": "a", "archivos": ["puente/salud.py", "no/existe.py", "../fuera.py"],
         "pasos": ["x"], "criterios": ["c1"]},
        {"titulo": "B", "objetivo": "b", "archivos": ["puente/salud.py", "tests/test_nuevo.py"], "pasos": ["y"],
         "criterios": ["c2"]},
        {"titulo": "C", "objetivo": "c", "archivos": ["puente/broker.py"], "pasos": [], "criterios": []}]}
    piezas, errores, notas = encargos.validar(crudo, repo)
    assert len(piezas) == 1 and piezas[0]["titulo"] == "A + B"
    assert piezas[0]["archivos"] == ["puente/salud.py", "tests/test_nuevo.py"] and piezas[0]["criterios"] == ["c1", "c2"]
    assert any("no existe" in n for n in notas) and any("criterios" in e for e in errores)


def test_armar_redacta_con_la_plantilla_y_pide_otra_vez_si_falla(repo, monkeypatch):
    llamadas = _modelo(monkeypatch, {"buscar": ["medir"]},
                       {"piezas": [{"titulo": "Sin archivos", "archivos": [], "criterios": ["x"]}]},
                       {"piezas": [{"titulo": "Filtrar por proyecto", "objetivo": "Que medir acepte proyecto.",
                                    "archivos": ["puente/salud.py", "tests/test_salud.py"],
                                    "pasos": ["puente/salud.py: medir(proyecto)"],
                                    "criterios": ["medir(proyecto='p') → solo tareas de p"]}],
                        "dudas": ["¿Y si el proyecto no existe?"]})
    monkeypatch.setattr("puente.laboratorio.verificacion_rapida", lambda t, a: "py -m pytest -q tests/test_salud.py")
    plan = encargos.armar("p", "Que la herramienta salud acepte un proyecto")
    assert plan["estado"] == "por_aprobar" and len(llamadas) == 3 and "no nombra ningún archivo" in llamadas[2]
    assert "mide aciertos por modelo" in llamadas[1]          # las instrucciones del proyecto van al modelo
    t = plan["piezas"][0]["texto"]
    for parte in ("OBJETIVO: Que medir acepte proyecto.", "ARCHIVOS PERMITIDOS: puente/salud.py, tests/test_salud.py",
                  "def medir(dias=30):", "a) medir(proyecto='p')", "VERIFICACIÓN: py -m pytest -q tests/test_salud.py"):
        assert parte in t
    assert "¿Y si el proyecto no existe?" in encargos.texto(plan)


def test_sin_modelo_local_lo_dice(repo, monkeypatch):
    def caido(*a, **k):
        raise ConnectionError("apagado")
    monkeypatch.setattr(encargos.modelos, "ollama_chat", caido)
    with pytest.raises(RuntimeError, match="Ollama"):
        encargos.armar("p", "Que la herramienta salud acepte un proyecto")
    with pytest.raises(ValueError, match="un poco más"):
        encargos.armar("p", "salud")


def test_una_carpeta_sin_git_lo_dice_claro(repo, monkeypatch, tmp_path):
    """La app instalada tenía «orquestador» apuntando a su propia carpeta, sin git (2026-11-11)."""
    monkeypatch.setattr(encargos.privacidad, "proyectos", lambda: {"p": {"ruta_abs": str(tmp_path)}})
    with pytest.raises(ValueError, match="no es un repositorio git"):
        encargos.armar("p", "Que la herramienta salud acepte un proyecto")


def test_lanzar_encola_cada_pieza_una_vez(repo, monkeypatch):
    _modelo(monkeypatch, {"buscar": []}, {"piezas": [
        {"titulo": "Uno", "archivos": ["puente/salud.py"], "criterios": ["a"]},
        {"titulo": "Dos", "archivos": ["puente/broker.py"], "criterios": ["b"]}]})
    monkeypatch.setattr("puente.laboratorio.verificacion_rapida", lambda t, a: "")
    plan = encargos.armar("p", "Cambia salud y también el broker")
    inicios, fila = [], []
    monkeypatch.setattr("puente.laboratorio.delegar_inicio",
                        lambda ruta, texto, titulo, **k: inicios.append((titulo, k)) or 100 + len(inicios))
    monkeypatch.setattr("puente.cola.encolar", lambda tid, proyecto, con=None, grupo=None: fila.append(tid))
    monkeypatch.setattr("puente.registro.evento", lambda *a: None)
    assert encargos.lanzar(plan["id"], [2]) == [101] and inicios[0][0] == "Dos" and fila == [101]
    assert inicios[0][1]["origen"] == "encargos"
    with pytest.raises(ValueError, match="lanzado"):
        encargos.lanzar(plan["id"])


def test_las_rutas_del_panel(repo, monkeypatch):
    _modelo(monkeypatch, {"buscar": []}, {"piezas": [{"titulo": "Uno", "archivos": ["puente/salud.py"], "criterios": ["a"]}]})
    monkeypatch.setattr("puente.laboratorio.verificacion_rapida", lambda t, a: "")
    c = TestClient(panel.app)
    h = {"X-Orq": "1"}
    r = c.post("/api/encargos/armar", headers=h, json={"proyecto": "p", "pedido": "Cambia la salud del proyecto"})
    assert r.status_code == 200 and r.json()["estado"] == "por_aprobar"
    assert c.get("/api/encargos", headers=h).json()[0]["id"] == r.json()["id"]
    assert c.post("/api/encargos/armar", headers=h, json={"proyecto": "p", "pedido": "x"}).status_code == 400
    assert c.post("/api/encargos/descartar", headers=h, json={"id": r.json()["id"]}).json() == {"ok": True}
