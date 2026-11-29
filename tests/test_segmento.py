"""Verificación por segmento de obra y «cortado no es fallido» (lecciones de la obra modo día, 2026-11-04)."""

from puente import laboratorio

BASE = r".venv\Scripts\python.exe -m pytest -q"


def _t(pedido):
    return {"especificacion": pedido, "directorio": "x"}


def test_toma_la_linea_verificacion_del_pedido(monkeypatch):
    monkeypatch.setattr(laboratorio, "verificacion_de", lambda d: BASE)
    pedido = "OBJETIVO: algo\n\nVERIFICACIÓN: " + BASE + " tests/test_tema.py -k simple"
    assert laboratorio.verificacion_segmento(_t(pedido)).endswith("-k simple")


def test_sin_linea_o_con_otro_programa_o_encadenado_no_vale(monkeypatch):
    monkeypatch.setattr(laboratorio, "verificacion_de", lambda d: BASE)
    assert laboratorio.verificacion_segmento(_t("OBJETIVO: algo")) == ""
    assert laboratorio.verificacion_segmento(_t("VERIFICACIÓN: powershell -c borrar-todo")) == ""
    assert laboratorio.verificacion_segmento(
        _t("VERIFICACION: " + BASE + " & del /q *")) == ""


def test_lo_del_intento_anterior_no_cuenta(monkeypatch):
    monkeypatch.setattr(laboratorio, "verificacion_de", lambda d: BASE)
    pedido = "OBJETIVO: algo" + laboratorio.MARCA_INTENTO + "\nVERIFICACIÓN: " + BASE
    assert laboratorio.verificacion_segmento(_t(pedido)) == ""


def test_sin_verificacion_del_proyecto_no_hay_de_segmento(monkeypatch):
    monkeypatch.setattr(laboratorio, "verificacion_de", lambda d: "")
    assert laboratorio.verificacion_segmento(_t("VERIFICACIÓN: python -V")) == ""


def test_la_guia_del_proyecto_llega_a_la_carpeta_de_la_tarea(tmp_path, monkeypatch):
    monkeypatch.setattr(laboratorio.registro, "evento", lambda *a: None)
    repo, tarea = tmp_path / "repo", tmp_path / "tarea"
    (repo / ".neutron" / "guia").mkdir(parents=True)
    (repo / ".neutron" / "guia" / "GUIA.md").write_text("- revisar — abre la página — puente/revisor_web.py\n",
                                                        encoding="utf-8")
    tarea.mkdir()
    nota = laboratorio._llevar_guia(None, 1, {"repo": str(repo), "directorio": str(tarea)})
    assert "grep" in nota and ".neutron/guia/GUIA.md" in nota
    assert "revisor_web.py" in (tarea / ".neutron" / "guia" / "GUIA.md").read_text(encoding="utf-8")
    # Sin guía en el proyecto, nada (la tarea sigue con el mapa).
    assert laboratorio._llevar_guia(None, 1, {"repo": str(tarea / "x"), "directorio": str(tarea)}) == ""


# ---- pruebas en dos velocidades (2026-11-10) -------------------------------------------------

def test_una_cadena_con_el_mismo_programa_vale_y_con_otro_no(monkeypatch):
    """Los encargos con «pytest … && pyflakes …» corrían la suite completa porque el «&&» anulaba la línea."""
    monkeypatch.setattr(laboratorio, "verificacion_de", lambda d: BASE)
    py = BASE.split()[0]
    cadena = f"{py} -m pytest -q tests/test_x.py && {py} -m pyflakes puente/x.py"
    assert laboratorio.verificacion_segmento(_t("VERIFICACIÓN: " + cadena)) == cadena
    assert laboratorio.verificacion_segmento(_t(f"VERIFICACIÓN: {py} -m pytest -q && powershell -c x")) == ""
    assert laboratorio.verificacion_segmento(_t(f"VERIFICACIÓN: {py} -m pytest -q && {py} -c x > salida")) == ""
    assert laboratorio.verificacion_segmento(_t(f"VERIFICACIÓN: {py} -m pytest -q &&")) == ""


def test_la_prueba_rapida_corre_solo_lo_que_toco_la_tarea(tmp_path, monkeypatch):
    py = BASE.split()[0]
    monkeypatch.setattr(laboratorio, "verificacion_de", lambda d: BASE + f" && {py} -m pyflakes puente tests")
    for ruta in ("puente/viaje.py", "puente/sin_prueba.py", "tests/test_viaje.py", "tests/test_otra.py", "LEEME.md"):
        (tmp_path / ruta).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / ruta).write_text("", encoding="utf-8")
    t = {"directorio": str(tmp_path)}
    comando = laboratorio.verificacion_rapida(t, [r"puente\viaje.py", "puente/sin_prueba.py", "tests/test_otra.py",
                                                  "LEEME.md", "puente/borrado.py", "puente/con espacio.py"])
    assert comando == (f"{py} -m pytest -q tests/test_viaje.py tests/test_otra.py && "
                       f"{py} -m pyflakes puente/viaje.py puente/sin_prueba.py tests/test_otra.py")
    # Sin una prueba que le corresponda, no hay rápida: corre la completa.
    assert laboratorio.verificacion_rapida(t, ["puente/sin_prueba.py", "LEEME.md"]) == ""


def test_la_prueba_rapida_no_aplica_sin_pytest_ni_si_se_apaga(tmp_path, monkeypatch):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text("", encoding="utf-8")
    t = {"directorio": str(tmp_path)}
    monkeypatch.setattr(laboratorio, "verificacion_de", lambda d: "npm test")
    assert laboratorio.verificacion_rapida(t, ["tests/test_a.py"]) == ""
    monkeypatch.setattr(laboratorio, "verificacion_de", lambda d: BASE)
    assert laboratorio.verificacion_rapida(t, ["tests/test_a.py"]).endswith("tests/test_a.py")
    monkeypatch.setitem(laboratorio.CONFIG, "laboratorio", {"pruebas_por_area": False})
    assert laboratorio.verificacion_rapida(t, ["tests/test_a.py"]) == ""
