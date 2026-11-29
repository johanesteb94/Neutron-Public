"""Tests del tablero de trabajo compartido (puente/tablero.py y sus rutas/MCP)."""

import anyio
import pytest

from puente import registro, tablero
import servidor_mcp


@pytest.fixture
def tablero_temporal(tmp_path, monkeypatch):
    """registro.DATOS y RAIZ apuntan a tmp_path: base y TABLERO.md aislados por prueba."""
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(tablero, "RAIZ", tmp_path)
    return tmp_path


def test_agregar_y_listar(tablero_temporal):
    iid = tablero.agregar("Primera", detalle="hacer algo", etiqueta="S3.1", prioridad=1)
    assert isinstance(iid, int)
    items = tablero.listar()
    assert len(items) == 1
    it = items[0]
    assert it["titulo"] == "Primera" and it["etiqueta"] == "S3.1" and it["prioridad"] == 1
    assert it["estado"] == "pendiente"
    assert it["notas"][0]["texto"] == "creada por claude" and it["notas"][0]["autor"] == "claude"


def test_tomar_respeta_dependencias_y_no_deja_tomar_dos_veces(tablero_temporal):
    a = tablero.agregar("A")
    b = tablero.agregar("B", depende_de=str(a))
    with pytest.raises(ValueError, match="espera a #"):
        tablero.tomar(b, "dueno")
    tablero.cerrar(a, "dueno", "hecha A")  # queda hecha: se desbloquea B
    item = tablero.tomar(b, "dueno")
    assert item["estado"] == "tomada" and item["quien"] == "dueno"
    with pytest.raises(ValueError, match="la toma"):
        tablero.tomar(b, "opencode")


def test_notas_en_orden(tablero_temporal):
    iid = tablero.agregar("T")
    tablero.nota(iid, "claude", "primero")
    tablero.nota(iid, "dueno", "segundo")
    notas = tablero.listar()[0]["notas"]
    assert [n["texto"] for n in notas] == ["creada por claude", "primero", "segundo"]


def test_cerrar_y_liberar(tablero_temporal):
    iid = tablero.agregar("T")
    with pytest.raises(ValueError, match="hecha, bloqueada o descartada"):
        tablero.cerrar(iid, "dueno", "x", estado="raro")
    tablero.cerrar(iid, "dueno", "listo", estado="hecha")
    it = tablero.listar()[0]
    assert it["estado"] == "hecha" and it["notas"][-1]["texto"] == "listo"
    tablero.liberar(iid, "claude")
    it = tablero.listar()[0]
    assert it["estado"] == "pendiente" and it["notas"][-1]["texto"] == "liberada por claude"


def test_siguiente_elige_por_prioridad_y_dependencias(tablero_temporal):
    dep = tablero.agregar("dep", prioridad=2)
    tablero.tomar(dep, "dueno")  # tomada, aún no hecha: bloquea a quien dependa de ella
    tablero.agregar("baja", prioridad=3)
    tablero.agregar("alta", prioridad=1, depende_de=str(dep))
    # 'alta' espera a 'dep' (tomada, no hecha); lo único tomable es 'baja'.
    assert tablero.siguiente()["titulo"] == "baja"
    tablero.cerrar(dep, "dueno", "hecha")
    # Desbloqueada: 'alta' gana por prioridad 1 frente a 'baja' (3).
    assert tablero.siguiente()["titulo"] == "alta"


def test_tablero_md_se_escribe_con_las_notas(tablero_temporal):
    iid = tablero.agregar("Tarea", detalle="el detalle", etiqueta="S3.4")
    tablero.tomar(iid, "dueno")
    tablero.nota(iid, "dueno", "voy por la mitad")
    ruta = tablero.exportar_md()
    assert ruta == tablero_temporal / "TABLERO.md" and ruta.exists()
    texto = ruta.read_text(encoding="utf-8")
    assert "Se genera solo desde Neutron" in texto and "tablero_*" in texto
    assert "#1" in texto and "S3.4" in texto and "Tarea" in texto and "el detalle" in texto
    assert "creada por claude" in texto and "dueno: voy por la mitad" in texto
    tablero.cerrar(iid, "dueno", "listo")
    texto = ruta.read_text(encoding="utf-8")
    assert "## Hecha" in texto and "dueno: listo" in texto


def test_rutas_403_sin_x_orq(tablero_temporal):
    from fastapi.testclient import TestClient
    from puente import panel
    c = TestClient(panel.app)
    for ruta, cuerpo in [("/api/tablero", {"titulo": "x"}), ("/api/tablero/1/tomar", {}),
                         ("/api/tablero/1/nota", {"texto": "x"}), ("/api/tablero/1/cerrar", {"resumen": "x"}),
                         ("/api/tablero/1/liberar", {})]:
        assert c.post(ruta, json=cuerpo).status_code == 403, ruta
    cabeceras = {"X-Orq": "1", "Origin": "http://127.0.0.1:8000"}
    r = c.post("/api/tablero", json={"titulo": "nueva"}, headers=cabeceras)
    assert r.status_code == 200
    it = tablero.listar()[0]
    assert it["titulo"] == "nueva" and it["notas"][0]["autor"] == "dueno"


def test_herramientas_mcp_devuelven_texto(tablero_temporal, monkeypatch):
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    salida = anyio.run(servidor_mcp.tablero_agregar, "Mi pendiente", "", "S3.2", 2, "", "api-claude")
    assert isinstance(salida, str) and "Mi pendiente" in salida
    assert isinstance(anyio.run(servidor_mcp.tablero_listar, ""), str)
    assert "Mi pendiente" in anyio.run(servidor_mcp.tablero_siguiente, "claude")
    iid = tablero.listar()[0]["id"]
    salida = anyio.run(servidor_mcp.tablero_tomar, iid, "claude")
    assert isinstance(salida, str) and "tomada" in salida
    assert isinstance(anyio.run(servidor_mcp.tablero_nota, iid, "claude", "avance"), str)
    salida = anyio.run(servidor_mcp.tablero_cerrar, iid, "claude", "listo", "hecha")
    assert isinstance(salida, str) and "hecha" in salida


def test_listar_es_corto_y_el_detalle_a_pedido(tablero_temporal, monkeypatch):
    """Ahorro de tokens (2026-10-28): el tablero entero con notas pasaba de 26 000 caracteres y se
    paga en cada turno. Por defecto, solo lo abierto, un renglón y la última nota recortada."""
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    abierto = tablero.agregar("Abierto", detalle="detalle largo " * 50)
    tablero.nota(abierto, "claude", "primera nota")
    tablero.nota(abierto, "opencode", "última " + "x" * 400)
    cerrado = tablero.agregar("Cerrado")
    tablero.cerrar(cerrado, "claude", "hecho")

    corto = anyio.run(servidor_mcp.tablero_listar, "")
    assert "Abierto" in corto and "Cerrado" not in corto
    assert "detalle largo" not in corto and "primera nota" not in corto
    assert "3 nota(s)" in corto and "…" in corto and len(corto) < 600
    assert "Cerrado" in anyio.run(servidor_mcp.tablero_listar, "todos")
    assert "Cerrado" in anyio.run(servidor_mcp.tablero_listar, "hecha")

    completo = anyio.run(servidor_mcp.tablero_ver, abierto)
    assert "detalle largo" in completo and "primera nota" in completo and "x" * 400 in completo
    assert "No hay un #999" in anyio.run(servidor_mcp.tablero_ver, 999)
