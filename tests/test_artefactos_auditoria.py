"""Laboratorio, Fase 1 (artefactos) y auditoría local. Sin red ni Ollama: los modelos se simulan."""

import json

import pytest

from puente import artefactos, auditoria, modelos, registro

APP_TK = "import tkinter as tk\nraiz = tk.Tk()\nraiz.mainloop()\n"


@pytest.fixture
def tarea(tmp_path, monkeypatch):
    """tareas.db y datos\\artefactos en tmp_path; una tarea de código cuya carpeta es tmp_path\\obra."""
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(artefactos, "CARPETA_NEUTRON", tmp_path / "artefactos")
    obra = tmp_path / "obra"
    (obra / "web").mkdir(parents=True)
    (obra / "web" / "index.html").write_text("<h1>hola</h1>", encoding="utf-8")
    (obra / "app.py").write_text(APP_TK, encoding="utf-8")
    (obra / "util.py").write_text("def suma(a, b):\n    return a + b\n", encoding="utf-8")
    (tmp_path / "fuera.html").write_text("<p>no</p>", encoding="utf-8")
    con = registro.conectar()
    tid = registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="deepseek", directorio=str(obra))
    registro.actualizar_tarea(con, tid, estado="por_revisar",
                              archivos=json.dumps(["web/index.html", "app.py", "util.py"]))
    return tid


def test_detecta_solo_lo_que_se_puede_probar(tarea):
    hechos = artefactos.detectar(tarea)
    assert {(a["ruta"], a["tipo"]) for a in hechos} == {("web/index.html", "html"), ("app.py", "python_gui")}
    assert all(len(a["sha256"]) == 64 and a["origen"] == "detectado" for a in hechos)  # util.py no es artefacto


def test_las_rutas_no_salen_de_la_carpeta_de_la_tarea(tarea):
    for mala in ("../fuera.html", "..\\fuera.html", "C:/Windows/win.ini", "/etc/passwd"):
        with pytest.raises(ValueError):
            artefactos.registrar(tarea, mala, "html")
    with pytest.raises(FileNotFoundError):
        artefactos.registrar(tarea, "no-existe.html")


def test_registrar_dos_veces_actualiza_y_comprobar_ve_cambios(tarea, tmp_path):
    a = artefactos.registrar(tarea, "web/index.html")
    assert artefactos.registrar(tarea, "web/index.html")["id"] == a["id"]  # el mismo, no uno nuevo
    assert artefactos.comprobar(a["id"])["estado"] == "listo"
    (tmp_path / "obra" / "web" / "index.html").write_text("<h1>otra cosa</h1>", encoding="utf-8")
    assert artefactos.comprobar(a["id"])["estado"] == "cambiado"
    (tmp_path / "obra" / "web" / "index.html").unlink()
    assert artefactos.comprobar(a["id"])["estado"] == "falta"


def test_tipo_desconocido_y_paquete_de_revision(tarea):
    with pytest.raises(ValueError):
        artefactos.registrar(tarea, "util.py")  # un módulo sin ventana no es un artefacto
    artefactos.registrar(tarea, "app.py")
    p = artefactos.para_paquete(tarea)
    assert p[0]["tipo"] == "python_gui" and "Fase 2" in p[0]["probar"] and len(p[0]["sha256"]) == 12


def test_informe_de_neutron_va_a_su_propia_carpeta(tarea, tmp_path):
    a = artefactos.guardar_de_neutron(tarea, "auditoria.md", "# Informe")
    assert a["base"] == "neutron" and a["tipo"] == "reporte"
    assert (tmp_path / "artefactos" / str(tarea) / "auditoria.md").read_text(encoding="utf-8") == "# Informe"


def test_el_contrato_tiene_los_campos_del_plan():
    for tipo, a in artefactos.tipos().items():
        assert {"nombre", "extensiones", "abrir", "fase", "red", "riesgo", "verificacion", "salud", "limpieza",
                "probar"} <= set(a), tipo


# ---- Auditoría -----------------------------------------------------------------------

CODIGO = ('import sqlite3\nCLAVE = "sk-prod-9f8a7b6c5d4e3f2a1b0c"\n'
          'def usuario(con, nombre):\n'
          '    return con.execute(f"SELECT * FROM u WHERE n = \'{nombre}\'")\n')


def test_el_buscador_ve_la_llave_y_no_la_muestra_entera():
    h = auditoria.buscar_secretos(CODIGO, "app.py")
    assert len(h) == 1 and h[0]["linea"] == 2 and h[0]["confirmado"]
    assert "9f8a7b6c5d4e3f2a1b0c" not in h[0]["evidencia"]


def test_la_auditoria_confirma_citas_reales_y_marca_las_inventadas(tmp_path, monkeypatch):
    (tmp_path / "app.py").write_text(CODIGO, encoding="utf-8")
    respuestas = {
        "real": {"hallazgos": [{"linea": 4, "severidad": "alta", "tipo": "Inyección SQL",
                                "evidencia": "SELECT * FROM u WHERE n = '{nombre}'"}]},
        "inventa": {"hallazgos": [{"linea": 3, "severidad": "alta", "tipo": "RCE",
                                   "evidencia": "os.system(nombre)"},
                                  {"linea": 4, "severidad": "baja", "tipo": "Inyección SQL",
                                   "evidencia": "con.execute(f\"SELECT"}]},
    }
    monkeypatch.setattr(modelos, "ollama_chat", lambda prompt, modelo, **kw: json.dumps(respuestas[modelo]))
    r = auditoria.auditar(str(tmp_path), modelos_=["real", "inventa"])
    por_tipo = {h["tipo"]: h for h in r["hallazgos"]}
    assert por_tipo["Inyección SQL"]["confirmado"] and por_tipo["Inyección SQL"]["severidad"] == "alta"
    assert set(por_tipo["Inyección SQL"]["fuente"].split(", ")) == {"real", "inventa"}  # dos fuentes, una fila
    assert not por_tipo["RCE"]["confirmado"]  # os.system no está en el archivo
    assert any(h["fuente"] == "buscador" for h in r["hallazgos"])
    texto = auditoria.informe(r, "app.py")
    assert texto.index("Con la cita en el archivo") < texto.index("La cita no está")


def test_la_auditoria_salta_entornos_y_dependencias(tmp_path):
    for d in (".venv", "node_modules", "worktrees"):
        (tmp_path / d).mkdir()
        (tmp_path / d / "x.py").write_text("x = 1", encoding="utf-8")
    (tmp_path / "propio.py").write_text("y = 2", encoding="utf-8")
    assert [f.name for f in auditoria.archivos_de(tmp_path)] == ["propio.py"]
