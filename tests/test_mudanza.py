"""Pruebas de la mudanza de Neutron (puente/mudanza.py y sus rutas).

Sin red y todo dentro de tmp_path: se cambian RAIZ, DATOS, BANDEJA, CONTEXTO,
memoria.LLEVAR, memoria.MEMORIAS y registro.DATOS con monkeypatch para no tocar
nada real del equipo.
"""

import hashlib
import io
import json
import zipfile
from types import SimpleNamespace

import pytest
import yaml
from fastapi.testclient import TestClient

from puente import config, memoria, mudanza, panel, privacidad, registro, tablero


def _preparar(tmp_path, monkeypatch, nombre):
    """Deja todas las rutas apuntando a tmp_path/<nombre> y devuelve un namespace."""
    raiz = tmp_path / nombre
    datos = raiz / "datos"
    bandeja = raiz / "bandeja"
    contexto = raiz / "contexto"
    llevar = raiz / "memorias-claude"
    claude = tmp_path / f"{nombre}-claude"
    for d in (raiz, datos, bandeja, contexto, llevar, claude):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(config, "RAIZ", raiz)
    monkeypatch.setattr(config, "DATOS", datos)
    monkeypatch.setattr(config, "BANDEJA", bandeja)
    monkeypatch.setattr(config, "CONTEXTO", contexto)
    monkeypatch.setattr(memoria, "LLEVAR", llevar)
    monkeypatch.setattr(memoria, "MEMORIAS", claude)
    monkeypatch.setattr(memoria, "CONTEXTO", contexto)
    monkeypatch.setattr(registro, "DATOS", datos)
    monkeypatch.setattr(tablero, "RAIZ", raiz)
    monkeypatch.setattr(privacidad, "ARCHIVO", raiz / "proyectos.yaml")
    monkeypatch.setattr(memoria, "sincronizar", lambda: [])  # sin tocar Claude real
    (raiz / "proyectos.yaml").write_text("{}\n", encoding="utf-8")
    return SimpleNamespace(raiz=raiz, datos=datos, bandeja=bandeja, contexto=contexto,
                           llevar=llevar, claude=claude)


def _zip_con(archivos, equipo="EQUIPO"):
    """Un .zip de mudanza válido con los archivos dados y su manifiesto."""
    buf = io.BytesIO()
    man = {"version": 1, "equipo": equipo, "fecha": "2026-10-28T00:00:00",
           "archivos": {n: hashlib.sha256(d).hexdigest() for n, d in archivos.items()}}
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n, d in archivos.items():
            z.writestr(n, d)
        z.writestr("manifiesto.json", json.dumps(man))
    return buf.getvalue()


def test_exportar_lleva_todo_y_nada_secreto(tmp_path, monkeypatch):
    env = _preparar(tmp_path, monkeypatch, "raiz")
    (env.llevar / "orquestador").mkdir(parents=True)
    (env.llevar / "orquestador" / "MEMORY.md").write_text("- recuerda esto\n", encoding="utf-8")
    (env.contexto / "general").mkdir(parents=True)
    (env.contexto / "general" / "notas.md").write_text("# notas\n", encoding="utf-8")
    (env.contexto / "general" / ".env").write_text("CLAVE=secreta", encoding="utf-8")
    (env.contexto / "general" / "llave.pem").write_text("-----BEGIN KEY-----", encoding="utf-8")
    (env.bandeja / "consulta.md").write_text("respuesta\n", encoding="utf-8")
    (env.raiz / "TABLERO.md").write_text("# Tablero\n", encoding="utf-8")
    con = registro.conectar()
    registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="t", ejecutor="deepseek")
    con.close()

    destino = mudanza.exportar()
    assert destino.is_file()
    with zipfile.ZipFile(destino) as z:
        nombres = z.namelist()
        man = json.loads(z.read("manifiesto.json"))
    assert "manifiesto.json" in nombres
    assert any(n.startswith("memorias-claude/") for n in nombres)
    assert any(n.startswith("contexto/") for n in nombres)
    assert any(n.startswith("bandeja/") for n in nombres)
    assert "proyectos.yaml" in nombres
    assert "TABLERO.md" in nombres
    assert "datos/tareas.db" in nombres
    assert man["archivos"]["datos/tareas.db"]
    assert not any((".env" in n) or ("llave" in n) or ("pem" in n) for n in nombres)


def test_importar_en_equipo_vacio_trae_tareas_y_tablero(tmp_path, monkeypatch):
    origen = _preparar(tmp_path, monkeypatch, "origen")
    con = registro.conectar()
    registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="Tarea de origen", ejecutor="deepseek")
    con.close()
    tablero.agregar("Pendiente de origen", detalle="detalle", autor="claude")
    (origen.contexto / "g").mkdir(parents=True)
    (origen.contexto / "g" / "x.md").write_text("hola", encoding="utf-8")
    zip_path = mudanza.exportar()

    destino = _preparar(tmp_path, monkeypatch, "destino")
    res = mudanza.importar(zip_path)

    assert res["tareas"]["accion"] == "restaurada"
    con = registro.conectar()
    assert con.execute("SELECT COUNT(*) FROM tareas").fetchone()[0] == 1
    titulos = [f["titulo"] for f in con.execute("SELECT titulo FROM tablero ORDER BY id").fetchall()]
    assert titulos == ["Pendiente de origen"]
    con.close()
    assert (destino.contexto / "g" / "x.md").is_file()
    assert any(p.name.endswith("-tareas-local-respaldo.db")
               for p in (destino.datos / "mudanzas").iterdir())


def test_importar_con_datos_no_pisa_nada(tmp_path, monkeypatch):
    _preparar(tmp_path, monkeypatch, "origen")
    con = registro.conectar()
    registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="Tarea origen", ejecutor="deepseek")
    con.close()
    tablero.agregar("Compartida", autor="claude")
    tablero.agregar("Nueva", autor="claude")
    zip_path = mudanza.exportar()

    destino = _preparar(tmp_path, monkeypatch, "destino")
    con = registro.conectar()
    registro.nueva_tarea(con, proyecto="p", tipo="codigo", titulo="Tarea destino", ejecutor="deepseek")
    con.close()
    tablero.agregar("Compartida", autor="claude")

    res = mudanza.importar(zip_path)

    assert res["tareas"]["accion"] == "agregados"
    assert res["tareas"]["agregados"] == 1  # solo «Nueva»; «Compartida» ya está
    con = registro.conectar()
    assert con.execute("SELECT COUNT(*) FROM tareas").fetchone()[0] == 1  # solo la local
    titulos = [f["titulo"] for f in con.execute("SELECT titulo FROM tablero ORDER BY id").fetchall()]
    assert titulos.count("Compartida") == 1
    assert "Nueva" in titulos
    con.close()
    # la base importada quedó aparte para consultarla
    assert any(p.name.endswith("-tareas.db") for p in (destino.datos / "mudanzas").iterdir())


def test_archivo_distinto_queda_como_importado(tmp_path, monkeypatch):
    env = _preparar(tmp_path, monkeypatch, "raiz")
    (env.contexto / "general").mkdir(parents=True)
    (env.contexto / "general" / "notas.md").write_text("version destino", encoding="utf-8")

    zip_path = tmp_path / "mudanza.zip"
    zip_path.write_bytes(_zip_con({"contexto/general/notas.md": b"version origen"}))

    res = mudanza.importar(zip_path)

    assert (env.contexto / "general" / "notas.md").read_text(encoding="utf-8") == "version destino"
    importados = list((env.contexto / "general").glob("notas-importado-*.md"))
    assert len(importados) == 1
    assert "EQUIPO" in importados[0].name
    assert importados[0].read_text(encoding="utf-8") == "version origen"
    assert res["contexto"]["importados"] == 1


def test_rechaza_zip_slip_y_sha_invalido(tmp_path, monkeypatch):
    env = _preparar(tmp_path, monkeypatch, "raiz")

    mal1 = tmp_path / "mal1.zip"
    mal1.write_bytes(_zip_con({"../fuera.txt": b"secreto"}))
    with pytest.raises(ValueError, match="insegura"):
        mudanza.importar(mal1)
    assert not (tmp_path / "fuera.txt").exists()

    man = {"version": 1, "equipo": "EQ", "fecha": "f",
           "archivos": {"contexto/x.md": hashlib.sha256(b"otro").hexdigest()}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("contexto/x.md", b"contenido real")
        z.writestr("manifiesto.json", json.dumps(man))
    mal2 = tmp_path / "mal2.zip"
    mal2.write_bytes(buf.getvalue())
    with pytest.raises(ValueError, match="sha256"):
        mudanza.importar(mal2)
    assert not (env.contexto / "x.md").exists()


def test_importar_memoria_ia(tmp_path, monkeypatch):
    env = _preparar(tmp_path, monkeypatch, "raiz")
    (env.raiz / "proyectos.yaml").write_text(
        yaml.safe_dump({"general": {"ruta": str(env.raiz / "general-proyecto"), "privacidad": "permite_nube"}}),
        encoding="utf-8")

    res = mudanza.importar_memoria_ia(" ChatGPT ", "Hola, soy Ana", "general")
    archivo = env.contexto / "general" / "memoria-de-chatgpt.md"
    assert archivo.is_file()
    texto = archivo.read_text(encoding="utf-8")
    assert "Lo que ChatGPT recuerda del dueño" in texto
    assert "Hola, soy Ana" in texto
    assert res["grupo"] == "general"

    with pytest.raises(ValueError):
        mudanza.importar_memoria_ia("ChatGPT", "   ", "general")
    with pytest.raises(ValueError):
        mudanza.importar_memoria_ia("ChatGPT", "x" * 200_001, "general")


def test_rutas_exigen_x_orq_y_descargar_segura(tmp_path, monkeypatch):
    env = _preparar(tmp_path, monkeypatch, "raiz")
    c = TestClient(panel.app)

    assert c.post("/api/mudanza/exportar").status_code == 403
    assert c.post("/api/mudanza/memoria_ia", json={"ia": "x", "texto": "y"}).status_code == 403
    assert c.post("/api/mudanza/importar",
                  files={"archivo": ("a.zip", b"x", "application/zip")}).status_code == 403

    assert c.get("/api/mudanza/descargar", params={"archivo": "../algo.zip"}).status_code == 404
    assert c.get("/api/mudanza/descargar", params={"archivo": "notas.txt"}).status_code == 404

    (env.datos / "mudanzas").mkdir(parents=True, exist_ok=True)
    (env.datos / "mudanzas" / "ok.zip").write_bytes(b"PK\x03\x04")
    assert c.get("/api/mudanza/descargar", params={"archivo": "ok.zip"}).status_code == 200


def test_proyectos_importados_se_agregan_sin_borrar_comentarios(tmp_path, monkeypatch):
    """Revisión de Claude (2026-10-28): reescribir proyectos.yaml entero borraba los comentarios del dueño
    y su fin de línea. Se agrega al final, con una nota de dónde vino, y lo raro se salta."""
    env = _preparar(tmp_path, monkeypatch, "raiz")
    original = "# mis proyectos (no borrar este comentario)\r\nlocal:\r\n  ruta: .\r\n  privacidad: solo_local\r\n"
    (env.raiz / "proyectos.yaml").write_bytes(original.encode("utf-8"))
    otro = yaml.safe_dump({"local": {"ruta": "otra", "privacidad": "permite_nube"},
                           "nuevo": {"ruta": "D:/no/existe", "privacidad": "permite_nube"},
                           "sin-privacidad": {"ruta": "."}, "Con Espacios": {"ruta": ".", "privacidad": "solo_local"}})
    archivo = env.raiz / "importado.yaml"
    archivo.write_text(otro, encoding="utf-8")

    r = mudanza._importar_proyectos(archivo, "OTRO", "2026-10-28T10:00:00")

    assert r["agregados"] == ["nuevo"] and r["rutas_faltantes"] == ["nuevo"]
    crudo = (env.raiz / "proyectos.yaml").read_bytes()
    assert crudo.startswith(original.encode("utf-8"))  # lo de antes, intacto y con su CRLF
    assert b"# importado de OTRO el 2026-10-28" in crudo and b"\n" not in crudo.replace(b"\r\n", b"")
    datos = yaml.safe_load(crudo.decode("utf-8"))
    assert datos["local"]["privacidad"] == "solo_local" and datos["nuevo"]["privacidad"] == "permite_nube"


def test_memoria_de_otra_ia_en_general_sin_registrar_nada(tmp_path, monkeypatch):
    """«general» es lo que vale para todos los proyectos: no hace falta que exista un proyecto así."""
    env = _preparar(tmp_path, monkeypatch, "raiz")
    mudanza.importar_memoria_ia("ChatGPT", "Ana prefiere respuestas técnicas.")
    guardado = env.contexto / "general" / "memoria-de-chatgpt.md"
    assert guardado.is_file() and "Ana prefiere" in guardado.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="no está registrado"):
        mudanza.importar_memoria_ia("chatgpt", "x", "no-existe")
