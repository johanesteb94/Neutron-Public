"""Fila de tareas durable de Neutron v2 (DISENO_NEUTRON_V2.md, sección 6.4 y Anexo B).

Una tarea sigue aunque se cierre Claude o la ventana: queda en SQLite y, al
reiniciar, se recupera sin correr dos veces. Una tarea a la vez por proyecto, salvo los
segmentos de una misma obra (DISENO_COLABORATIVO.md, C4): esos corren juntos, porque su contrato
reparte los archivos y cada uno trabaja en su propia carpeta. El trabajador corre hasta
`maximo` tareas a la vez.
"""

import threading
import time

from . import registro

# Vive en la misma base que registro (datos/tareas.db), en modo WAL.
ESQUEMA = """
CREATE TABLE IF NOT EXISTS cola (
  id INTEGER PRIMARY KEY, tarea_id INTEGER, proyecto TEXT, estado TEXT,
  worker TEXT, lease_hasta REAL, intentos INTEGER DEFAULT 0, ultimo_error TEXT,
  creada TEXT, iniciada TEXT, terminada TEXT
);
"""

# Lo que queda escrito cuando Neutron se cierra a mitad de una tarea.
MSG_CIERRE = "Neutron se cerró mientras corría: revisa antes de seguir"


def _con(con=None):
    """La conexión de registro, con la tabla cola ya creada (y la columna grupo, que llegó con C4)."""
    con = con or registro.conectar()
    con.execute(ESQUEMA)
    if "grupo" not in {f[1] for f in con.execute("PRAGMA table_info(cola)")}:
        con.execute("ALTER TABLE cola ADD COLUMN grupo TEXT")
        con.commit()
    return con


def _filas(cur):
    return [dict(f) for f in cur.fetchall()]


def encolar(tarea_id, proyecto, con=None, grupo=None) -> int:
    """Pone una tarea en la fila; si ya está en_cola o corriendo, devuelve su id. grupo: la obra a la
    que pertenece (sus segmentos pueden correr a la vez); None, una tarea suelta."""
    con = _con(con)
    ya = con.execute("SELECT id FROM cola WHERE tarea_id = ? AND estado IN ('en_cola', 'corriendo')",
                     (tarea_id,)).fetchone()
    if ya:
        return ya["id"]
    cur = con.execute("INSERT INTO cola (tarea_id, proyecto, estado, creada, grupo) VALUES (?,?,?,?,?)",
                      (tarea_id, proyecto, "en_cola", registro.ahora(), grupo or None))
    con.commit()
    return cur.lastrowid


def tomar(worker, lease_s=900, con=None):
    """Toma la más antigua en_cola que pueda correr ya (atómico): su proyecto no tiene otra
    corriendo, o todas las que corren en él son de su misma obra.

    La marca corriendo con este worker, lease_hasta = ahora + lease_s, iniciada e
    intentos + 1. Devuelve la fila o None si no hay nada libre.
    """
    con = _con(con)
    con.execute("BEGIN IMMEDIATE")
    try:
        f = con.execute(
            "SELECT * FROM cola c WHERE c.estado = 'en_cola' AND NOT EXISTS ("
            " SELECT 1 FROM cola o WHERE o.estado = 'corriendo' AND o.proyecto = c.proyecto"
            " AND (c.grupo IS NULL OR o.grupo IS NULL OR o.grupo != c.grupo)) ORDER BY c.id LIMIT 1"
        ).fetchone()
        if f is None:
            con.execute("ROLLBACK")
            return None
        con.execute(
            "UPDATE cola SET estado = 'corriendo', worker = ?, lease_hasta = ?, "
            "iniciada = ?, intentos = intentos + 1 WHERE id = ?",
            (worker, time.time() + lease_s, registro.ahora(), f["id"]),
        )
        con.commit()
        return dict(con.execute("SELECT * FROM cola WHERE id = ?", (f["id"],)).fetchone())
    except BaseException:
        con.execute("ROLLBACK")
        raise


def renovar(id, worker, lease_s=900, con=None) -> bool:
    """Renueva el lease; solo si sigue siendo de ese worker y está corriendo."""
    con = _con(con)
    cur = con.execute(
        "UPDATE cola SET lease_hasta = ? WHERE id = ? AND worker = ? AND estado = 'corriendo'",
        (time.time() + lease_s, id, worker),
    )
    con.commit()
    return cur.rowcount > 0


def terminar(id, worker, ok, error="", con=None) -> None:
    """Pasa a hecha (ok) o a fallida (con su error) y escribe terminada."""
    con = _con(con)
    con.execute(
        "UPDATE cola SET estado = ?, ultimo_error = ?, terminada = ? WHERE id = ? AND worker = ?",
        ("hecha" if ok else "fallida", error, registro.ahora(), id, worker),
    )
    con.commit()


def pausar(id, con=None) -> None:
    con = _con(con)
    con.execute("UPDATE cola SET estado = 'pausada' WHERE id = ?", (id,))
    con.commit()


def cancelar(id, con=None) -> None:
    con = _con(con)
    con.execute("UPDATE cola SET estado = 'cancelada' WHERE id = ?", (id,))
    con.commit()


def reanudar(id, con=None) -> None:
    """Vuelve una pausada a la fila (en_cola)."""
    con = _con(con)
    con.execute("UPDATE cola SET estado = 'en_cola' WHERE id = ? AND estado = 'pausada'", (id,))
    con.commit()


def recuperar(ahora=None, con=None) -> list[int]:
    """Las corriendo con el lease vencido pasan a pausada; no se vuelven a correr solas."""
    con = _con(con)
    ahora = ahora if ahora is not None else time.time()
    filas = con.execute("SELECT id FROM cola WHERE estado = 'corriendo' AND lease_hasta < ?",
                        (ahora,)).fetchall()
    ids = [f["id"] for f in filas]
    if ids:
        con.execute("UPDATE cola SET estado = 'pausada', ultimo_error = ? "
                    "WHERE estado = 'corriendo' AND lease_hasta < ?", (MSG_CIERRE, ahora))
        con.commit()
    return ids


def listar(proyecto=None, con=None) -> list[dict]:
    con = _con(con)
    if proyecto:
        return _filas(con.execute("SELECT * FROM cola WHERE proyecto = ? ORDER BY id", (proyecto,)))
    return _filas(con.execute("SELECT * FROM cola ORDER BY id"))


class Trabajador:
    """Un hilo daemon que va tomando tareas de la fila y corre hasta `maximo` a la vez, cada una
    en su hilo. Mientras corre una, otro hilo renueva su lease cada lease_s/3; si ejecutar lanza
    una excepción, la tarea queda fallida con su texto y el trabajador sigue vivo.
    """

    def __init__(self, ejecutar, worker, intervalo_s=2.0, lease_s=900, maximo=1):
        self.ejecutar = ejecutar
        self.worker = worker
        self.intervalo_s = intervalo_s
        self.lease_s = lease_s
        self.maximo = max(1, int(maximo or 1))
        self._parar = threading.Event()
        self._cupos = threading.Semaphore(self.maximo)
        self._activos: list[threading.Thread] = []
        self.hilo = None

    def arrancar(self) -> None:
        if self.hilo and self.hilo.is_alive():
            return
        self._parar.clear()
        self.hilo = threading.Thread(target=self._bucle, name=f"cola-{self.worker}", daemon=True)
        self.hilo.start()

    def detener(self) -> None:
        """Pide parar y espera hasta 5 s (menos si no hay tareas corriendo). Las que siguen
        corriendo terminan solas; si Neutron se cierra antes, recuperar() las deja pausadas."""
        self._parar.set()
        if self.hilo:
            self.hilo.join(timeout=5)
        for h in list(self._activos):
            h.join(timeout=5)

    def _bucle(self) -> None:
        while not self._parar.is_set():
            if not self._cupos.acquire(timeout=self.intervalo_s):
                continue  # todos los cupos ocupados
            fila = None
            try:
                fila = tomar(self.worker, self.lease_s)
            finally:
                if fila is None:
                    self._cupos.release()
            if fila is None:
                self._parar.wait(self.intervalo_s)
                continue
            h = threading.Thread(target=self._procesar, args=(fila,), name=f"tarea-{fila['tarea_id']}", daemon=True)
            self._activos = [x for x in self._activos if x.is_alive()] + [h]
            h.start()

    def _procesar(self, fila) -> None:
        fin = threading.Event()
        renovador = threading.Thread(target=self._renovar, args=(fila["id"], fin), daemon=True)
        renovador.start()
        try:
            self.ejecutar(fila)
            terminar(fila["id"], self.worker, ok=True)
        except Exception as e:
            terminar(fila["id"], self.worker, ok=False, error=str(e))
        finally:
            fin.set()
            renovador.join()
            self._cupos.release()

    def _renovar(self, id, fin) -> None:
        while not fin.wait(self.lease_s / 3.0):
            renovar(id, self.worker, self.lease_s)
