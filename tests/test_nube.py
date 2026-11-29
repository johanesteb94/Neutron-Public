"""Las memorias en OneDrive (puente/nube.py, 2026-11-07): qué se lleva, qué se trae y qué nunca sale."""

import os
import sqlite3
import time

import pytest
import yaml

from puente import encuentro, memoria, nube


@pytest.fixture
def equipo(tmp_path, monkeypatch):
    raiz, carpeta = tmp_path / "neutron", tmp_path / "OneDrive" / nube.NOMBRE
    (raiz / "datos").mkdir(parents=True)
    carpeta.mkdir(parents=True)
    for nombre, valor in (("RAIZ", raiz), ("DATOS", raiz / "datos"), ("CONTEXTO", raiz / "contexto"),
                          ("BANDEJA", raiz / "bandeja")):
        monkeypatch.setattr(nube, nombre, valor)
    monkeypatch.setattr(nube, "carpeta", lambda: carpeta)
    monkeypatch.setattr(memoria, "LLEVAR", raiz / "memorias-claude")
    monkeypatch.setattr(memoria, "sincronizar", lambda: [])
    monkeypatch.setattr(nube.priv, "proyectos", lambda: {"tienda": {"privacidad": "permite_nube"},
                                                         "secreto": {"privacidad": "solo_local"}})
    monkeypatch.setattr(nube.priv, "equipo", lambda: "PORTATIL")
    import puente.tablero as tablero
    monkeypatch.setattr(tablero, "fusionar", lambda datos: [])
    monkeypatch.setattr(tablero, "a_json", lambda: {"items": []})
    from puente import lecciones
    monkeypatch.setattr(lecciones, "ARCHIVO", raiz / "datos" / "lecciones.json")
    return raiz, carpeta


def test_las_lecciones_se_juntan_entre_equipos_sin_lo_solo_local(equipo):
    import json
    from puente import lecciones
    raiz, carpeta = equipo
    (carpeta / "lecciones.json").write_text(json.dumps({
        "tienda": [{"texto": "Los .bat van con CRLF", "usos": 3}, {"texto": "Corre armar_panel.py", "usos": 0}]}),
        encoding="utf-8")
    lecciones.agregar("tienda", "los .BAT van  con crlf", "prueba", 1)       # la misma, escrita distinto
    lecciones.agregar("secreto", "algo privado", "prueba", 2)
    assert "Lecciones: 1 traída(s)" in nube.sincronizar()
    aqui = lecciones.listar("tienda")["tienda"]
    assert len(aqui) == 2 and aqui[0]["usos"] == 3
    allá = json.loads((carpeta / "lecciones.json").read_text(encoding="utf-8"))
    assert set(allá) == {"tienda"} and len(allá["tienda"]) == 2


def test_un_equipo_nuevo_trae_las_llaves_y_las_memorias(equipo, monkeypatch):
    raiz, carpeta = equipo
    recargadas = []
    monkeypatch.setattr("puente.config.cargar_env", lambda: recargadas.append(1))
    (carpeta / ".env").write_text("GEMINI_API_KEY=abc\n")
    (carpeta / "memorias-claude" / "tienda").mkdir(parents=True)
    (carpeta / "memorias-claude" / "tienda" / "nota.md").write_text("de qué vamos")
    lineas = nube.sincronizar()
    assert (raiz / ".env").read_text() == "GEMINI_API_KEY=abc\n" and ".env: traído de OneDrive" in lineas
    assert (raiz / "memorias-claude" / "tienda" / "nota.md").read_text() == "de qué vamos"
    assert recargadas   # las llaves se recargan: no hay que reiniciar


def test_gana_la_llave_mas_reciente_y_la_vieja_queda_de_respaldo(equipo):
    raiz, carpeta = equipo
    (carpeta / ".env").write_text("A=vieja\n")
    viejo = time.time() - 3600
    os.utime(carpeta / ".env", (viejo, viejo))
    (raiz / ".env").write_text("A=nueva\n")
    (raiz / "datos" / "nube-equipo.txt").write_text("ya sincronizado")   # la primera vez manda OneDrive
    nube.sincronizar()
    assert (carpeta / ".env").read_text() == "A=nueva\n"


def test_lo_solo_local_no_sale_a_onedrive(equipo):
    raiz, carpeta = equipo
    for p in ("tienda", "secreto"):
        (raiz / "memorias-claude" / p).mkdir(parents=True)
        (raiz / "memorias-claude" / p / "m.md").write_text(p)
        (raiz / "contexto" / p).mkdir(parents=True)
        (raiz / "contexto" / p / "c.md").write_text(p)
    c = sqlite3.connect(raiz / "datos" / "tareas.db")
    c.execute("create table tareas (id integer primary key, proyecto text, titulo text)")
    c.execute("create table eventos (id integer primary key, tarea_id integer, texto text)")
    c.executemany("insert into tareas values (?, ?, ?)", [(1, "tienda", "a"), (2, "secreto", "b")])
    c.executemany("insert into eventos values (?, ?, ?)", [(1, 1, "x"), (2, 2, "y")])
    c.commit()
    c.close()
    nube.sincronizar(al_cerrar=True)
    assert (carpeta / "memorias-claude" / "tienda" / "m.md").is_file()
    assert not (carpeta / "memorias-claude" / "secreto").exists()
    assert (carpeta / "contexto" / "tienda" / "c.md").is_file() and not (carpeta / "contexto" / "secreto").exists()
    c = sqlite3.connect(carpeta / "historial" / "tareas-PORTATIL.db")
    assert [r[0] for r in c.execute("select proyecto from tareas")] == ["tienda"]
    assert [r[0] for r in c.execute("select tarea_id from eventos")] == [1]
    c.close()


def test_un_equipo_sin_tareas_arranca_con_el_historial_mas_reciente(equipo):
    raiz, carpeta = equipo
    (carpeta / "historial").mkdir()
    with sqlite3.connect(carpeta / "historial" / "tareas-OFICINA.db") as c:
        c.execute("create table tareas (id integer primary key, proyecto text, titulo text)")
        c.execute("insert into tareas values (7, 'tienda', 'de la oficina')")
    lineas = nube.sincronizar()
    assert "historial: traído de OFICINA" in lineas
    with sqlite3.connect(raiz / "datos" / "tareas.db") as c:
        assert c.execute("select titulo from tareas").fetchone()[0] == "de la oficina"


def test_sin_onedrive_no_hace_nada(monkeypatch):
    monkeypatch.setattr(nube, "carpeta", lambda: None)
    assert nube.sincronizar() == []
    assert encuentro  # el espejo se reutiliza del encuentro


def test_la_primera_vez_manda_onedrive_aunque_lo_local_sea_mas_nuevo(equipo):
    raiz, carpeta = equipo
    (carpeta / "proyectos.yaml").write_text("tienda:\n  ruta: E:/Tienda\n  verificacion: pytest\n")
    viejo = time.time() - 3600
    os.utime(carpeta / "proyectos.yaml", (viejo, viejo))
    (raiz / "proyectos.yaml").write_text("# ejemplo del instalador\n")   # recién instalado: más nuevo
    nube.sincronizar()
    aqui = yaml.safe_load((raiz / "proyectos.yaml").read_text(encoding="utf-8"))
    alla = yaml.safe_load((carpeta / "proyectos.yaml").read_text(encoding="utf-8"))
    # Los campos (lo que sabe el proyecto) vienen de OneDrive; las rutas no viajan.
    assert aqui == {"tienda": {"verificacion": "pytest"}}
    assert alla == {"tienda": {"verificacion": "pytest"}}
    assert (raiz / "datos" / "nube-equipo.txt").is_file()


def test_los_proyectos_viajan_sin_rutas_y_con_lo_que_saben(equipo):
    raiz, carpeta = equipo
    local, en_nube = raiz / "proyectos.yaml", carpeta / "proyectos.yaml"
    local.write_text(yaml.safe_dump({"tienda": {"ruta": "D:/Tienda", "privacidad": "permite_nube"}},
                                    allow_unicode=True, sort_keys=False), encoding="utf-8")
    en_nube.write_text(yaml.safe_dump({
        "tienda": {"ruta": "E:/Tienda", "privacidad": "permite_nube", "verificacion": "pytest"},
        "nuevo": {"ruta": "X:/n", "privacidad": "permite_nube"},
    }, allow_unicode=True, sort_keys=False), encoding="utf-8")
    viejo = time.time() - 3600
    os.utime(local, (viejo, viejo))   # el de OneDrive es el más reciente: mandan sus campos
    linea = nube._fusionar_proyectos(local, en_nube)
    aqui = yaml.safe_load(local.read_text(encoding="utf-8"))
    alla = yaml.safe_load(en_nube.read_text(encoding="utf-8"))
    assert aqui["tienda"]["ruta"] == "D:/Tienda" and aqui["tienda"]["verificacion"] == "pytest"
    assert "ruta" not in aqui["nuevo"]
    assert all("ruta" not in conf for conf in alla.values())
    assert linea == "proyectos.yaml: 2 traído(s) sin ruta, 2 llevado(s)"


def test_un_solo_local_nunca_aparece_en_onedrive(equipo):
    raiz, carpeta = equipo
    local, en_nube = raiz / "proyectos.yaml", carpeta / "proyectos.yaml"
    local.write_text(yaml.safe_dump({"tienda": {"ruta": "D:/Tienda"},
                                     "secreto": {"ruta": "D:/secreto"}},
                                    allow_unicode=True, sort_keys=False), encoding="utf-8")
    nube._fusionar_proyectos(local, en_nube)
    alla = yaml.safe_load(en_nube.read_text(encoding="utf-8"))
    assert set(alla) == {"tienda"}
    assert "secreto" in yaml.safe_load(local.read_text(encoding="utf-8"))


def test_si_nada_cambio_no_reescribe_los_proyectos(equipo):
    raiz, carpeta = equipo
    local, en_nube = raiz / "proyectos.yaml", carpeta / "proyectos.yaml"
    contenido = {"tienda": {"privacidad": "permite_nube"}}
    for archivo in (local, en_nube):
        archivo.write_text(yaml.safe_dump(contenido, allow_unicode=True, sort_keys=False), encoding="utf-8")
    antes = {archivo: archivo.stat().st_mtime_ns for archivo in (local, en_nube)}
    assert nube._fusionar_proyectos(local, en_nube) == ""
    assert {archivo: archivo.stat().st_mtime_ns for archivo in (local, en_nube)} == antes


def test_los_avances_y_decisiones_viajan_con_el_contexto(equipo, monkeypatch):
    raiz, _ = equipo
    proyectos = {"tienda": {"privacidad": "permite_nube", "ruta_abs": str(raiz / "Tienda")},
                 "secreto": {"privacidad": "solo_local", "ruta_abs": str(raiz / "Secreto")}}
    for nombre in ("Tienda", "Secreto"):
        (raiz / nombre / "decisiones").mkdir(parents=True)
        (raiz / nombre / "PROGRESO.md").write_text(f"avances de {nombre}", encoding="utf-8")
        (raiz / nombre / "decisiones" / "ADR-0001-x.md").write_text(f"decisión de {nombre}", encoding="utf-8")
    monkeypatch.setattr(nube.priv, "proyectos", lambda: proyectos)
    assert nube._conocimiento_de_proyectos({"secreto"}) == 2
    destino = raiz / "contexto" / "tienda" / "proyecto"
    assert (destino / "PROGRESO.md").read_text(encoding="utf-8") == "avances de Tienda"
    assert (destino / "decisiones" / "ADR-0001-x.md").read_text(encoding="utf-8") == "decisión de Tienda"
    assert not (raiz / "contexto" / "secreto").exists()


def test_las_apis_agregadas_viajan_al_otro_equipo(equipo):
    raiz, carpeta = equipo
    (carpeta / "apis.json").write_text('[{"id": "aihubmix"}]', encoding="utf-8")
    lineas = nube.sincronizar()
    assert (raiz / "datos" / "apis.json").read_text(encoding="utf-8") == '[{"id": "aihubmix"}]'
    assert "apis.json: traído de OneDrive" in lineas
    (raiz / "datos" / "asesores.json").write_text("[]", encoding="utf-8")
    assert "asesores.json: llevado a OneDrive" in nube.sincronizar()
