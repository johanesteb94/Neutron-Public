"""La cola conectada al panel y al MCP (DISENO_NEUTRON_V2.md, sección 6, punto 4):

pedir deja la tarea en_cola en vez de lanzar un hilo suelto; el panel lista la fila
con su título, la pausa y la reanuda con la misma protección que las demás acciones;
y la herramienta MCP encolar_tarea encola sin esperar a que termine."""

import time

import anyio

from puente import cola, laboratorio, registro
import servidor_mcp


def _tarea(con, titulo="Haz X", proyecto="proy"):
    return registro.nueva_tarea(con, proyecto=proyecto, tipo="codigo", titulo=titulo, ejecutor="deepseek")


def test_pedir_encola_sin_lanzar_hilo(tmp_path, monkeypatch):
    """Un pedido del panel deja la tarea en_cola y no corre delegar_correr en un hilo suelto."""
    from fastapi.testclient import TestClient
    from puente import panel

    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setenv("NEUTRON_SIN_TRABAJADOR", "1")
    con = registro.conectar()
    tid = _tarea(con)
    monkeypatch.setattr(laboratorio, "pedir", lambda *a, **k: tid)
    llamadas = []
    monkeypatch.setattr(laboratorio, "delegar_correr", lambda *a, **k: llamadas.append(a) or {})

    r = TestClient(panel.app).post("/api/pedir", json={"proyecto": "proy", "texto": "haz una cosa concreta"},
                                   headers={"X-Orq": "1"})

    assert r.status_code == 200
    assert r.json() == {"tarea_id": tid}
    filas = cola.listar()
    assert [f["estado"] for f in filas] == ["en_cola"]
    assert filas[0]["tarea_id"] == tid and filas[0]["proyecto"] == "proy"
    assert llamadas == []  # nada de delegar_correr: lo correrá el trabajador del panel


def test_cola_lista_con_titulo(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from puente import panel

    monkeypatch.setattr(registro, "DATOS", tmp_path)
    con = registro.conectar()
    tid = _tarea(con, titulo="Agregar botón")
    cola.encolar(tid, "proy")

    filas = TestClient(panel.app).get("/api/cola").json()

    assert len(filas) == 1
    assert filas[0]["tarea_id"] == tid
    assert filas[0]["titulo"] == "Agregar botón"


def test_cola_pausar_reanudar_y_cancelar_protegidos(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from puente import panel

    monkeypatch.setattr(registro, "DATOS", tmp_path)
    cid = cola.encolar(10, "proy")
    c = TestClient(panel.app)

    for accion in ("pausar", "reanudar", "cancelar"):
        assert c.post(f"/api/cola/{cid}/{accion}").status_code == 403

    assert c.post(f"/api/cola/{cid}/pausar", headers={"X-Orq": "1"}).status_code == 200
    assert cola.listar()[0]["estado"] == "pausada"
    assert c.post(f"/api/cola/{cid}/reanudar", headers={"X-Orq": "1"}).status_code == 200
    assert cola.listar()[0]["estado"] == "en_cola"
    assert c.post(f"/api/cola/{cid}/cancelar", headers={"X-Orq": "1"}).status_code == 200
    assert cola.listar()[0]["estado"] == "cancelada"


def test_un_trabajador_real_procesa_la_fila_encolada(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    cola.encolar(10, "proy")
    corridas = []

    def ejecutar(fila):
        corridas.append(fila["tarea_id"])

    t = cola.Trabajador(ejecutar, worker="w", intervalo_s=0.02)
    t.arrancar()
    for _ in range(500):  # hasta 10 s
        if cola.listar()[0]["estado"] == "hecha":
            break
        time.sleep(0.02)
    t.detener()

    assert corridas == [10]
    assert cola.listar()[0]["estado"] == "hecha"


def test_encolar_tarea_mcp_devuelve_al_instante_y_encola(tmp_path, monkeypatch):
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    con = registro.conectar()
    tid = _tarea(con)
    monkeypatch.setattr(servidor_mcp.laboratorio, "delegar_inicio", lambda *a, **k: tid)

    texto = anyio.run(servidor_mcp.encolar_tarea, "ruta", "especificación", "Haz X")

    assert f"Tarea {tid} en la fila" in texto
    assert f"estado_tarea({tid})" in texto and f"esperar_tarea({tid})" in texto
    filas = cola.listar()
    assert len(filas) == 1
    assert filas[0]["estado"] == "en_cola" and filas[0]["tarea_id"] == tid
