"""Pruebas del segmento «anonimizar» (obra analitica-piloto, #175).

La encuesta de ejemplo se carga aquí mismo (celdas y diccionario insertados con el contrato de
puente/analitica/__init__.py): estas pruebas no dependen de ingesta.py, que es de otro segmento.
"""

import csv
import re
import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from puente.analitica import fuente_id
from puente.analitica.anonimizar import anonimizar, detectar, muestra_escapes
from puente.analitica import conectar, ruta_base

EJEMPLO = Path(__file__).resolve().parents[1] / "plantillas" / "analitica" / "ejemplo"
ENCUESTA = EJEMPLO / "encuesta_servicio.csv"

# Tipo y rol de cada columna de la encuesta de ejemplo (lo que infiere ingesta.py).
COLUMNAS = {
    "marca_temporal": ("fecha", "ignorar"),
    "correo": ("identificador", "identificador"),
    "unidad": ("categoria", "dimension"),
    "sede": ("categoria", "dimension"),
    "jornada": ("categoria", "dimension"),
    "p1_claridad": ("likert", "pregunta_cerrada"),
    "p2_tiempo_respuesta": ("likert", "pregunta_cerrada"),
    "p3_recomendaria_0a10": ("numero", "medida"),
    "p4_que_mejorar": ("texto_abierto", "pregunta_abierta"),
}

# Los patrones falsos del CSV, vistos desde la prueba (sin usar los del módulo, para no dar vueltas).
_CELULAR_CSV = re.compile(r"(?<!\d)(?:\+?57[\s-]?)?3\d{2}[\s-]?\d{3}[\s-]?\d{4}(?!\d)")
_CEDULA_CSV = re.compile(r"(?<!\d)\d{1,3}(?:\.\d{3})+(?!\d)")
_CORREO_CSV = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_NOMBRE_CSV = re.compile(
    r"(?i:soy|me llamo|mi nombre es)\s+([^.,;!?\r\n]+?)(?:[.,;!?]|$)"
)


# --- Carga de la fuente de ejemplo -----------------------------------------------------------------


def _filas_de_ejemplo():
    with ENCUESTA.open(encoding="utf-8-sig", newline="") as archivo:
        return list(csv.DictReader(archivo))


def _insertar(con, tabla, columnas, renglones, tamano=400):
    """Inserta varios renglones de una vez (executemany en DuckDB va de uno en uno y tarda mucho)."""
    for inicio in range(0, len(renglones), tamano):
        trozo = renglones[inicio:inicio + tamano]
        fila = "(" + ", ".join(["?"] * len(columnas)) + ")"
        sql = f"INSERT INTO {tabla} ({', '.join(columnas)}) VALUES " + ", ".join([fila] * len(trozo))
        con.execute(sql, [valor for renglon in trozo for valor in renglon])


def _cargar(tmp_path, nombre="encuesta_servicio", filas=None):
    """Una base analítica con la encuesta de ejemplo cargada. Devuelve (conexión, fuente_id, almacén)."""
    filas = _filas_de_ejemplo() if filas is None else filas
    con = conectar(ruta_base(tmp_path / "proyecto"))
    fid = fuente_id(nombre)

    con.executemany(
        "INSERT INTO fuentes (fuente_id, archivo, hoja, sha256, filas, periodo, cargado) "
        "VALUES (?, ?, NULL, ?, ?, ?, ?)",
        [(fid, str(ENCUESTA), "0" * 64, len(filas), "2026-1", datetime(2026, 6, 1))],
    )

    celdas, diccionario = [], []
    for columna, (tipo, rol) in COLUMNAS.items():
        valores = [fila.get(columna, "") or "" for fila in filas]
        for numero, valor in enumerate(valores, start=1):
            celdas.append((fid, numero, columna, valor))
        distintos = [v for v in valores if v]
        diccionario.append(
            (fid, columna, tipo, rol, sum(1 for v in valores if not v),
             len(set(distintos)), " | ".join(distintos[:3]), f"Columna {columna} de la encuesta.")
        )
    _insertar(con, "celdas", ("fuente_id", "fila", "columna", "valor"), celdas)
    _insertar(con, "diccionario",
              ("fuente_id", "columna", "tipo", "rol", "n_vacios", "n_distintos", "ejemplos",
               "descripcion"), diccionario)
    almacen = tmp_path / "boveda" / "seudonimos.db"
    return con, fid, almacen


def _valores(con, fid, columna):
    return [valor for (valor,) in con.execute(
        "SELECT valor FROM celdas WHERE fuente_id = ? AND columna = ? ORDER BY fila",
        [fid, columna]).fetchall()]


def _instantanea(con):
    return con.execute(
        "SELECT fuente_id, fila, columna, valor, anonimizado FROM celdas "
        "ORDER BY fuente_id, fila, columna").fetchall()


def _personales(filas):
    """Los datos personales falsos del CSV, tal como aparecen escritos."""
    correos, celulares, cedulas, nombres = set(), set(), set(), set()
    for fila in filas:
        for columna, valor in fila.items():
            valor = valor or ""
            correos.update(m.group() for m in _CORREO_CSV.finditer(valor))
            celulares.update(m.group() for m in _CELULAR_CSV.finditer(valor))
            cedulas.update(m.group() for m in _CEDULA_CSV.finditer(valor))
            nombres.update(m.group(1).strip() for m in _NOMBRE_CSV.finditer(valor))
    return correos, celulares, cedulas, nombres


# --- Lo que se detecta (y lo que no) ---------------------------------------------------------------


def test_un_numero_cualquiera_no_es_dato_personal():
    assert detectar("Tengo 10 años y vine en 2026") == []
    assert detectar("Saqué 3,5 de nota y en 2026 entré") == []
    assert detectar("Vivo en la calle 45 #12-34") == []


def test_detecta_celular_y_cedula():
    assert detectar("Llámenme al 300 123 4567") == [("celular", 12, 24)]
    assert detectar("Mi cédula es 12.345.678") == [("cedula", 13, 23)]
    assert detectar("Mi cédula es 1.234.567") == [("cedula", 13, 22)]
    assert detectar("Llame al +57 300-123-4567 hoy") == [("celular", 9, 25)]
    assert detectar("Celular: 3095936467") == [("celular", 9, 19)]
    # Una cédula sin puntos solo vale si el texto la nombra antes.
    assert detectar("mi documento es 98765432") == [("cedula", 16, 24)]
    assert detectar("CC 1234567") == [("cedula", 3, 10)]
    assert detectar("mi cédula es 1234567.") == [("cedula", 13, 20)]
    assert detectar("el número 98765432 no dice nada") == []
    assert detectar("identificación 12345678901") == []  # 11 dígitos: no es cédula


def test_detecta_correo_codigos_y_nombres():
    assert detectar("escríbeme a Usuario.3077@Correo-Ejemplo.CO ya") == [("correo", 12, 42)]
    assert detectar("El código es 202012345.", codigos=(r"\b20\d{7}\b",)) == [("codigo", 13, 22)]
    assert detectar("Laura Gómez llamó", nombres=("laura gómez",)) == [("nombre", 0, 11)]
    assert detectar("Soy Laura Gómez. Nada que agregar.") == [("nombre", 4, 15)]
    assert detectar("Me llamo Ana María Pérez") == [("nombre", 9, 24)]
    # Lo ya anonimizado no se vuelve a detectar (correr dos veces no cambia nada).
    assert detectar("[CELULAR-3] y [NOMBRE-1]") == []


def test_detecciones_sin_solaparse():
    texto = "Correo: ana@x.co, cel 300 123 4567, cédula 12.345.678 y nombre Laura Gómez"
    detecciones = detectar(texto, nombres=("laura gómez",))
    assert [tipo for tipo, _, _ in detecciones] == ["correo", "celular", "cedula", "nombre"]
    for (_, _, fin), (_, inicio, _) in zip(detecciones, detecciones[1:]):
        assert fin <= inicio


# --- La encuesta completa --------------------------------------------------------------------------


def test_no_queda_ningun_dato_personal_en_las_celdas(tmp_path):
    filas = _filas_de_ejemplo()
    con, fid, almacen = _cargar(tmp_path, filas=filas)
    correos, celulares, cedulas, nombres = _personales(filas)

    cuentas = anonimizar(con, fid, almacen, nombres=sorted(nombres))

    assert set(cuentas) == {"correo", "celular", "cedula", "nombre"}
    con_correo = sum(1 for fila in filas if fila["correo"].strip())
    assert cuentas["correo"] == con_correo == 603
    assert cuentas["celular"] == len(celulares) > 0
    assert cuentas["cedula"] == len(cedulas) > 0
    assert cuentas["nombre"] >= len(nombres) > 0

    # Ninguna celda tiene ya nada detectable.
    for valor in _valores(con, fid, "p4_que_mejorar"):
        assert detectar(valor, nombres=sorted(nombres)) == []

    todo = " ".join(_valores(con, fid, "p4_que_mejorar") + _valores(con, fid, "correo"))
    plano = todo.lower()
    for dato in correos:
        assert dato not in todo
    for dato in celulares:
        assert dato not in todo
    for dato in cedulas:
        assert dato not in todo
    for dato in nombres:
        assert dato.lower() not in plano

    # Las celdas con algo que reemplazar quedaron marcadas y el correo es un seudónimo.
    con_deteccion = sum(
        1 for fila in filas
        if detectar(fila["p4_que_mejorar"], nombres=sorted(nombres))
    )
    assert con.execute(
        "SELECT COUNT(*) FROM celdas WHERE fuente_id = ? AND columna = 'p4_que_mejorar' "
        "AND anonimizado", [fid]).fetchone() == (con_deteccion,)
    assert con.execute(
        "SELECT COUNT(*) FROM celdas WHERE fuente_id = ? AND columna = 'correo' "
        "AND NOT anonimizado", [fid]).fetchone() == (0,)
    for valor in _valores(con, fid, "correo"):
        assert re.fullmatch(r"CORREO-\d+", valor)

    # El diccionario cuenta lo anonimizado, sin valores originales.
    ejemplos = dict(con.execute(
        "SELECT columna, ejemplos FROM diccionario WHERE fuente_id = ?", [fid]).fetchall())
    assert "@" not in ejemplos["correo"]
    assert detectar(ejemplos["p4_que_mejorar"], nombres=sorted(nombres)) == []
    for valor in celulares | cedulas | nombres:
        assert valor not in ejemplos["p4_que_mejorar"]

    # `anonimizacion` dice dónde y cuántos, nunca el valor.
    suma = con.execute(
        "SELECT SUM(cantidad) FROM anonimizacion WHERE fuente_id = ?", [fid]).fetchone()[0]
    assert suma == sum(cuentas.values())
    filas_anon = con.execute(
        "SELECT DISTINCT tipo_dato FROM anonimizacion WHERE fuente_id = ?", [fid]).fetchall()
    assert {tipo for (tipo,) in filas_anon} == {"correo", "celular", "cedula", "nombre"}


def test_mismo_valor_mismo_seudonimo_y_dos_corridas_no_cambian_nada(tmp_path):
    con, fid, almacen = _cargar(tmp_path)
    otra = fuente_id("encuesta_repetida")
    con.execute(
        "INSERT INTO fuentes (fuente_id, archivo, hoja, sha256, filas, periodo, cargado) "
        "VALUES (?, ?, NULL, ?, 1, '2026-2', ?)",
        [otra, "copia.csv", "1" * 64, datetime(2026, 7, 1)])
    con.executemany(
        "INSERT INTO celdas (fuente_id, fila, columna, valor) VALUES (?, ?, ?, ?)",
        [(otra, 1, "correo", "usuario3077@correo-ejemplo.co"),
         (otra, 1, "p4_que_mejorar", "Mi cédula es 33.882.608. Llámenme al 3095936467.")])
    con.executemany(
        "INSERT INTO diccionario (fuente_id, columna, tipo, rol, n_vacios, n_distintos, ejemplos, "
        "descripcion) VALUES (?, ?, ?, ?, 0, 1, NULL, 'copia')",
        [(otra, "correo", "identificador", "identificador"),
         (otra, "p4_que_mejorar", "texto_abierto", "pregunta_abierta")])

    anonimizar(con, fid, almacen)
    anonimizar(con, otra, almacen)

    correo_uno = _valores(con, fid, "correo")[0]
    correo_dos = _valores(con, otra, "correo")[0]
    assert correo_uno == correo_dos
    assert "[CELULAR-" in _valores(con, otra, "p4_que_mejorar")[0]
    assert "3095936467" not in _valores(con, otra, "p4_que_mejorar")[0]
    # El mismo celular del CSV (fila que lo trae) da el mismo seudónimo que en la otra fuente.
    textos = _valores(con, fid, "p4_que_mejorar")
    fila_celular = next(t for t in textos if "[CELULAR-" in t)
    assert fila_celular.split("[CELULAR-")[1].split("]")[0] == \
        _valores(con, otra, "p4_que_mejorar")[0].split("[CELULAR-")[1].split("]")[0]

    antes = _instantanea(con)
    with sqlite3.connect(str(almacen)) as bd:
        seudonimos_antes = bd.execute("SELECT COUNT(*) FROM seudonimos").fetchone()[0]

    assert anonimizar(con, fid, almacen) == {}
    assert anonimizar(con, otra, almacen) == {}

    assert _instantanea(con) == antes
    with sqlite3.connect(str(almacen)) as bd:
        assert bd.execute("SELECT COUNT(*) FROM seudonimos").fetchone()[0] == seudonimos_antes
    assert con.execute(
        "SELECT COUNT(*) FROM anonimizacion").fetchone()[0] == \
        con.execute("SELECT COUNT(DISTINCT fuente_id || '|' || fila || '|' || columna || '|' || tipo_dato) "
                    "FROM anonimizacion").fetchone()[0]


def test_los_codigos_propios_tambien_se_anonimizan(tmp_path):
    con, fid, almacen = _cargar(tmp_path)
    con.execute(
        "INSERT INTO celdas (fuente_id, fila, columna, valor) VALUES (?, 604, 'p4_que_mejorar', ?)",
        [fid, "El estudiante 202012345 pidió cita."])

    cuentas = anonimizar(con, fid, almacen, codigos=(r"\b20\d{7}\b",))

    assert cuentas["codigo"] == 1
    texto = _valores(con, fid, "p4_que_mejorar")[-1]
    assert texto == "El estudiante [CODIGO-1] pidió cita."
    assert "202012345" not in texto


def test_el_almacen_queda_donde_se_pide_y_fuera_del_proyecto(tmp_path):
    con, fid, almacen = _cargar(tmp_path)
    assert almacen == tmp_path / "boveda" / "seudonimos.db"

    anonimizar(con, fid, almacen, nombres=["Laura Gómez"])

    assert almacen.is_file()
    with sqlite3.connect(str(almacen)) as bd:
        columnas = [fila[1] for fila in bd.execute("PRAGMA table_info(seudonimos)").fetchall()]
        assert columnas == ["tipo", "valor", "seudonimo", "creado"]
        guardados = bd.execute(
            "SELECT tipo, valor, seudonimo FROM seudonimos ORDER BY seudonimo").fetchall()
    assert guardados and all(seudo.startswith(tipo.upper() + "-") for tipo, _, seudo in guardados)
    assert ("correo", "usuario3077@correo-ejemplo.co", "CORREO-1") in guardados

    # La base analítica (el .duckdb del proyecto) no guarda ningún valor original.
    valores = [str(valor) for (valor,) in con.execute("SELECT valor FROM celdas").fetchall()]
    valores += [str(valor) for (valor,) in con.execute("SELECT ejemplos FROM diccionario").fetchall()]
    for _, original, _ in guardados:
        for valor in valores:
            if original.isdigit():
                assert original not in re.sub(r"\D", "", valor)
            else:
                assert original.lower() not in valor.lower()

    # Y se niega a guardar los seudónimos dentro de la carpeta del proyecto.
    with pytest.raises(ValueError):
        anonimizar(con, fid, tmp_path / "proyecto" / ".analitica" / "boveda.db")


def test_muestra_escapes_deja_revisar_lo_que_se_pudo_escapar(tmp_path):
    con, fid, almacen = _cargar(tmp_path)
    # Filas que se pudieron escapar (sin detecciones) y una de control (con celular: no entra).
    con.executemany(
        "INSERT INTO celdas (fuente_id, fila, columna, valor) VALUES (?, ?, ?, ?)",
        [(fid, 604, "p4_que_mejorar", "Vivo en Calle 45 #12-34 y nunca hay luz."),
         (fid, 605, "p4_que_mejorar", "La Biblioteca Central abre tarde."),
         (fid, 606, "p4_que_mejorar", "El pedido 12345678 llegó incompleto."),
         (fid, 607, "p4_que_mejorar", "Llámenme al 300 123 4567, por favor.")])

    muestra = muestra_escapes(con, fid, n=10, semilla=3)

    assert 0 < len(muestra) <= 10
    for renglon in muestra:
        assert detectar(renglon["valor"]) == []
        assert renglon["motivo"] in ("digitos", "mayusculas", "digitos+mayusculas")
        assert set(renglon) == {"fuente_id", "fila", "columna", "valor", "motivo"}
    filas = {renglon["fila"] for renglon in muestra}
    assert 607 not in filas  # tiene un celular: eso no es un escape, es un acierto
    assert muestra == muestra_escapes(con, fid, n=10, semilla=3)  # misma semilla, misma muestra

    # Después de anonimizar la fuente sigue sirviendo y no propone textos con datos detectables.
    anonimizar(con, fid, almacen)
    despues = muestra_escapes(con, fid, n=5, semilla=1)
    assert len(despues) <= 5
    for renglon in despues:
        assert detectar(renglon["valor"]) == []
        assert "@" not in renglon["valor"]
    assert muestra_escapes(con, fid, n=0) == []
