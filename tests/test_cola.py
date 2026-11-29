"""Tests para puente/cola.py: la fila de tareas durable de Neutron v2
(DISENO_NEUTRON_V2.md, sección 6.4 y Anexo B)."""

import threading
import time

import pytest

from puente import cola, registro


@pytest.fixture
def base(tmp_path, monkeypatch):
    """tareas.db en tmp_path, con la tabla cola lista."""
    monkeypatch.setattr(registro, "DATOS", tmp_path)
    cola.listar()  # crea la base y la tabla
    return tmp_path


def test_encolar_no_duplica(base):
    a = cola.encolar(10, "proy")
    b = cola.encolar(10, "proy")
    assert a == b
    assert len(cola.listar()) == 1


def test_encolar_tras_terminar_crea_otra(base):
    a = cola.encolar(10, "proy")
    fila = cola.tomar("w1")
    cola.terminar(fila["id"], "w1", ok=True)
    b = cola.encolar(10, "proy")  # ya no está en_cola ni corriendo: es otra fila
    assert b != a
    assert len(cola.listar()) == 2


def test_una_por_proyecto(base):
    cola.encolar(1, "A")
    cola.encolar(2, "A")
    cola.encolar(3, "B")
    f1 = cola.tomar("w1")
    f2 = cola.tomar("w2")
    assert f1 is not None and f2 is not None
    assert {f1["proyecto"], f2["proyecto"]} == {"A", "B"}
    assert f1["id"] != f2["id"]
    # La segunda de A sigue en_cola, pero A ya tiene una corriendo: nada más sale.
    assert cola.tomar("w3") is None


def test_dos_hilos_no_toman_la_misma_fila(base):
    for i in range(1, 9):
        cola.encolar(i, f"p{i}")  # proyectos distintos: todas pueden correr
    tomados = []
    candado = threading.Lock()

    def tomar_hasta_vaciar():
        while True:
            fila = cola.tomar(f"w-{threading.get_ident()}")
            if fila is None:
                return
            with candado:
                tomados.append(fila["id"])

    hilos = [threading.Thread(target=tomar_hasta_vaciar) for _ in range(2)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    assert len(tomados) == 8
    assert len(set(tomados)) == 8  # ninguna fila tomada dos veces


def test_lease_vencido_pasa_a_pausada_y_reanudar_la_devuelve(base):
    cola.encolar(1, "A")
    f = cola.tomar("w1", lease_s=1)
    assert f["estado"] == "corriendo"

    ids = cola.recuperar(ahora=time.time() + 60)
    assert ids == [f["id"]]
    fila = cola.listar()[0]
    assert fila["estado"] == "pausada"
    assert "Neutron se cerró" in fila["ultimo_error"]

    # No se vuelve a correr sola: pausada, no en_cola.
    assert cola.tomar("w2") is None
    assert cola.recuperar(ahora=time.time() + 60) == []  # no hay lease vencido

    cola.reanudar(f["id"])
    f2 = cola.tomar("w2")
    assert f2 is not None and f2["id"] == f["id"]
    assert f2["intentos"] == 2


def test_renovar_solo_del_worker(base):
    cola.encolar(1, "A")
    f = cola.tomar("w1", lease_s=100)
    assert cola.renovar(f["id"], "w1", lease_s=100)
    assert not cola.renovar(f["id"], "otro", lease_s=100)  # no es de ese worker
    cola.terminar(f["id"], "w1", ok=True)
    assert not cola.renovar(f["id"], "w1", lease_s=100)  # ya no está corriendo


def test_listar_filtra_por_proyecto(base):
    cola.encolar(1, "A")
    cola.encolar(2, "B")
    assert [f["proyecto"] for f in cola.listar("A")] == ["A"]
    assert len(cola.listar()) == 2


def test_trabajador_corre_tres_y_la_que_falla_queda_con_su_error(base):
    cola.encolar(1, "A")
    cola.encolar(2, "B")
    cola.encolar(3, "C")
    corridas = []

    def ejecutar(fila):
        corridas.append(fila["tarea_id"])
        if fila["tarea_id"] == 2:
            raise RuntimeError("se rompió")

    t = cola.Trabajador(ejecutar, worker="w", intervalo_s=0.02)
    t.arrancar()
    for _ in range(500):  # hasta 10 s
        filas = cola.listar()
        if len(filas) == 3 and all(f["estado"] in ("hecha", "fallida") for f in filas):
            break
        time.sleep(0.02)
    t.detener()

    assert not t.hilo.is_alive()  # detener() terminó el hilo
    assert sorted(corridas) == [1, 2, 3]
    por_tarea = {f["tarea_id"]: f for f in cola.listar()}
    assert por_tarea[1]["estado"] == "hecha"
    assert por_tarea[3]["estado"] == "hecha"
    assert por_tarea[2]["estado"] == "fallida"
    assert "se rompió" in por_tarea[2]["ultimo_error"]


# --- C4: segmentos de una obra a la vez (DISENO_COLABORATIVO.md) ---

def test_segmentos_de_una_obra_corren_juntos_y_las_sueltas_esperan(base):
    cola.encolar(1, "A", grupo="modo-dia")
    cola.encolar(2, "A", grupo="modo-dia")
    cola.encolar(3, "A")                    # suelta del mismo proyecto
    cola.encolar(4, "A", grupo="otra-obra")
    f1, f2 = cola.tomar("w"), cola.tomar("w")
    assert {f1["tarea_id"], f2["tarea_id"]} == {1, 2}
    # Ni la suelta ni la de otra obra entran mientras corre modo-dia en A.
    assert cola.tomar("w") is None
    cola.terminar(f1["id"], "w", ok=True)
    cola.terminar(f2["id"], "w", ok=True)
    assert cola.tomar("w")["tarea_id"] == 3


def test_una_suelta_corriendo_frena_a_la_obra(base):
    cola.encolar(1, "A")
    cola.encolar(2, "A", grupo="modo-dia")
    assert cola.tomar("w")["tarea_id"] == 1
    assert cola.tomar("w") is None


def test_base_vieja_sin_columna_grupo_se_migra(base):
    con = registro.conectar()
    con.execute("DROP TABLE cola")
    con.execute("CREATE TABLE cola (id INTEGER PRIMARY KEY, tarea_id INTEGER, proyecto TEXT, estado TEXT, "
                "worker TEXT, lease_hasta REAL, intentos INTEGER DEFAULT 0, ultimo_error TEXT, "
                "creada TEXT, iniciada TEXT, terminada TEXT)")
    con.commit()
    cola.encolar(1, "A", grupo="g")
    assert cola.listar()[0]["grupo"] == "g"


def test_trabajador_corre_la_obra_en_paralelo_sin_pasarse_del_maximo(base):
    for i in range(1, 6):
        cola.encolar(i, "A", grupo="obra")
    a_la_vez, maximo_visto = [0], [0]
    candado = threading.Lock()

    def ejecutar(fila):
        with candado:
            a_la_vez[0] += 1
            maximo_visto[0] = max(maximo_visto[0], a_la_vez[0])
        time.sleep(0.3)
        with candado:
            a_la_vez[0] -= 1

    t = cola.Trabajador(ejecutar, worker="w", intervalo_s=0.02, maximo=3)
    inicio = time.time()
    t.arrancar()
    for _ in range(500):
        if all(f["estado"] == "hecha" for f in cola.listar()):
            break
        time.sleep(0.02)
    t.detener()
    assert all(f["estado"] == "hecha" for f in cola.listar())
    assert maximo_visto[0] == 3            # corrieron juntas, pero nunca más de 3
    assert time.time() - inicio < 1.2      # en serie serían 1,5 s
