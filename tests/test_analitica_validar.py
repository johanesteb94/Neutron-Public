"""Pruebas de la validación de fuentes (puente/analitica/validar.py): 7 revisiones y los 4 estados.

Todo corre con DuckDB en memoria y datos sembrados en la prueba: sin red y sin datos reales.
"""
from pathlib import Path

import pytest

from puente import analitica
from puente.analitica import validar as v
from puente.analitica.ingesta import cargar

RAIZ = Path(__file__).resolve().parents[1]
EJEMPLO = RAIZ / "plantillas" / "analitica" / "ejemplo" / "encuesta_servicio.csv"

COLUMNAS = (
    ("id", "identificador", "identificador"),
    ("grupo", "categoria", "dimension"),
    ("p1", "likert", "pregunta_cerrada"),
    ("p2", "likert", "pregunta_cerrada"),
    ("p3", "likert", "pregunta_cerrada"),
    ("p4", "likert", "pregunta_cerrada"),
    ("n", "numero", "medida"),
    ("abierta", "texto_abierto", "pregunta_abierta"),
    ("categoria_mal", "categoria", "pregunta_abierta"),
)

REGLA = {
    "si": {"columna": "p4", "valor": "No aplica"},
    "entonces_vacias": ["p2"],
    "nombre": "No aplica en p4 deja p2 vacía",
}


def _filas_sembradas() -> list[dict[str, str]]:
    """24 filas: A (1-12) y B (13-24). Cada revisión tiene algo suyo sembrado."""
    filas = []
    ciclo_a = ("En desacuerdo", "Muy de acuerdo", "Ni de acuerdo ni en desacuerdo", "De acuerdo")
    for i in range(1, 25):
        fila = {columna: "" for columna, _, _ in COLUMNAS}
        fila["id"] = f"id{i}"
        fila["grupo"] = "A" if i <= 12 else "B"
        fila["n"] = str(100 + i)
        fila["categoria_mal"] = "x"
        if i <= 12:
            fila["p1"] = ciclo_a[i % len(ciclo_a)]
            fila["p2"], fila["p3"], fila["p4"] = "De acuerdo", "De acuerdo", "Muy de acuerdo"
        elif i % 2:
            fila["p2"], fila["p3"], fila["p4"] = "De acuerdo", "En desacuerdo", "En desacuerdo"
        else:
            fila["p2"], fila["p3"], fila["p4"] = "Muy de acuerdo", "De acuerdo", "Muy de acuerdo"
        filas.append(fila)

    # escala: una likert fuera de la escala y un número que no se puede leer
    filas[2]["p1"] = "Ni de acuerdo ni en desacuerdo"
    filas[2]["p2"], filas[2]["p3"], filas[2]["p4"] = "Excelente", "En desacuerdo", "De acuerdo"
    filas[3]["p1"], filas[3]["p2"] = "Muy de acuerdo", "De acuerdo"
    filas[3]["p3"], filas[3]["p4"] = "De acuerdo", "En desacuerdo"
    filas[3]["n"] = "mucho"
    # coherencia: p4 dice «No aplica» pero p2 trae respuesta
    filas[4]["p1"], filas[4]["p2"] = "En desacuerdo", "De acuerdo"
    filas[4]["p3"], filas[4]["p4"] = "En desacuerdo", "No aplica"
    # en línea: la fila 1 responde cuatro escalas con el mismo número
    filas[0]["p1"] = filas[0]["p2"] = filas[0]["p3"] = filas[0]["p4"] = "De acuerdo"
    # duplicado: la fila 12 repite el contenido de la fila 2 (el id no cuenta)
    for columna in ("p1", "p2", "p3", "p4", "n"):
        filas[11][columna] = filas[1][columna]
    return filas


def _sembrar(con, fuente: str = "prueba") -> None:
    for columna, tipo, rol in COLUMNAS:
        con.execute(
            "INSERT INTO diccionario (fuente_id, columna, tipo, rol, n_vacios, n_distintos) "
            "VALUES (?, ?, ?, ?, 0, 0)",
            [fuente, columna, tipo, rol],
        )
    for numero, fila in enumerate(_filas_sembradas(), 1):
        for columna, _, _ in COLUMNAS:
            con.execute(
                "INSERT INTO celdas (fuente_id, fila, columna, valor) VALUES (?, ?, ?, ?)",
                [fuente, numero, columna, fila[columna]],
            )


def _hallazgos(con, fuente: str = "prueba") -> list[dict]:
    version = con.execute(
        "SELECT max(version) FROM validacion WHERE fuente_id = ?", [fuente]
    ).fetchone()[0]
    filas = con.execute(
        "SELECT revision, fila, columna, detalle, propuesta FROM validacion "
        "WHERE fuente_id = ? AND version = ? ORDER BY hallazgo",
        [fuente, version],
    ).fetchall()
    claves = ("revision", "fila", "columna", "detalle", "propuesta")
    return [dict(zip(claves, fila)) for fila in filas]


def _de(hallazgos, revision):
    return [h for h in hallazgos if h["revision"] == revision]


# --- el ejemplo cargado: versiones y estado -------------------------------------------------------------


def test_el_ejemplo_valida_en_version_1_y_luego_en_version_2():
    con = analitica.conectar(":memory:")
    cargar(con, EJEMPLO, fuente="encuesta_servicio")

    primero = v.validar(con, "encuesta_servicio")
    assert primero["version"] == 1
    assert v.estado(con, "encuesta_servicio")["estado"] == "validada"
    assert set(primero["por_revision"]) == set(analitica.REVISIONES)
    assert primero["hallazgos"] == sum(primero["por_revision"].values())

    segundo = v.validar(con, "encuesta_servicio")
    assert segundo["version"] == 2
    assert segundo["hallazgos"] > 0


def test_una_fuente_sin_celdas_no_se_puede_validar():
    con = analitica.conectar(":memory:")
    with pytest.raises(ValueError):
        v.validar(con, "vacia")


# --- las 7 revisiones encuentran lo sembrado con su propuesta -------------------------------------------


def test_cada_revision_encuentra_lo_suyo_con_la_propuesta_correcta():
    con = analitica.conectar(":memory:")
    _sembrar(con)
    resultado = v.validar(con, "prueba", reglas=[REGLA])
    assert resultado["version"] == 1
    hallazgos = _hallazgos(con)

    # a) roles: una columna categoria usada como pregunta abierta
    roles = _de(hallazgos, "roles")
    assert len(roles) == 1
    assert roles[0]["columna"] == "categoria_mal"
    assert roles[0]["propuesta"] == "corregir_rol"

    # b) escala: la likert con «Excelente» y el número «mucho»
    escala = _de(hallazgos, "escala")
    assert escala and all(h["propuesta"] == "revisar" for h in escala)
    assert any(h["fila"] == 3 and h["columna"] == "p2" and "Excelente" in h["detalle"] for h in escala)
    assert any(h["fila"] == 4 and h["columna"] == "n" and "mucho" in h["detalle"] for h in escala)

    # c) vacíos: la columna p1 se vacía en todo el grupo B
    vacios = _de(hallazgos, "vacios")
    assert vacios and all(h["propuesta"] == "marcar" for h in vacios)
    assert any(
        h["columna"] == "p1" and "se concentra en B" in h["detalle"] for h in vacios
    )

    # d) duplicados: la fila 12 repite la fila 2; la primera se conserva
    duplicados = _de(hallazgos, "duplicados")
    assert len(duplicados) == 1
    assert duplicados[0]["fila"] == 12
    assert duplicados[0]["propuesta"] == "excluir"
    assert "igual a la fila 2" in duplicados[0]["detalle"]

    # f) en línea: la fila 1 responde igual cuatro escalas
    en_linea = _de(hallazgos, "en_linea")
    assert len(en_linea) == 1
    assert en_linea[0]["fila"] == 1
    assert en_linea[0]["propuesta"] == "marcar"

    # g) coherencia: p4 «No aplica» con p2 respondida
    coherencia = _de(hallazgos, "coherencia")
    assert len(coherencia) == 1
    assert coherencia[0]["fila"] == 5
    assert coherencia[0]["propuesta"] == "excluir"

    # a) una columna limpia (el grupo, que es solo dimension) no tiene hallazgos
    assert not any(h["columna"] == "grupo" for h in hallazgos)
    # sin población no se revisa población
    assert _de(hallazgos, "poblacion") == []


def test_una_regla_con_una_columna_inexistente_falla():
    con = analitica.conectar(":memory:")
    _sembrar(con)
    regla = {"si": {"columna": "p4", "valor": "No aplica"},
             "entonces_vacias": ["no_existe"], "nombre": "rota"}
    with pytest.raises(ValueError):
        v.validar(con, "prueba", reglas=[regla])


# --- población: una combinación sin respuestas y una que no está en la población -----------------------


def test_poblacion_encuentra_las_dos_descuadradas(tmp_path):
    con = analitica.conectar(":memory:")
    _sembrar(con)
    poblacion = tmp_path / "poblacion.csv"
    poblacion.write_text("grupo,total\nA,30\nC,5\n", encoding="utf-8-sig")

    resultado = v.validar(con, "prueba", poblacion_csv=poblacion, estratos=["grupo"])

    assert resultado["por_revision"]["poblacion"] == 2
    poblacion_hallazgos = _de(_hallazgos(con), "poblacion")
    assert all(h["propuesta"] == "revisar" for h in poblacion_hallazgos)
    detalles = " ".join(h["detalle"] for h in poblacion_hallazgos)
    assert "B" in detalles  # en la encuesta pero no en la población
    assert "C" in detalles  # en la población pero sin respuestas


# --- flujo de estados: nadie se salta un paso y quien aprueba no es quien revisó -----------------------


def test_flujo_completo_con_aprobacion_y_exclusion(tmp_path):
    con = analitica.conectar(":memory:")
    _sembrar(con)
    assert v.estado(con, "prueba")["estado"] == "cargada"

    with pytest.raises(ValueError):
        v.aprobar(con, "prueba", "dueño")

    v.validar(con, "prueba", reglas=[REGLA])
    assert v.estado(con, "prueba")["estado"] == "validada"

    with pytest.raises(ValueError):
        v.revisar(con, "prueba", "claude", "   ")

    v.revisar(con, "prueba", "claude", "Propongo corregir el rol y excluir la fila 12.")
    assert v.estado(con, "prueba")["estado"] == "revisada"

    with pytest.raises(ValueError):
        v.aprobar(con, "prueba", "claude", excluir=[12])

    antes = con.execute(
        "SELECT count(*) FROM celdas WHERE fuente_id = 'prueba'"
    ).fetchone()[0]
    resultado = v.aprobar(con, "prueba", "dueño", excluir=[12])
    assert resultado == {"estado": "verificada", "excluidas": [12]}
    assert v.estado(con, "prueba")["estado"] == "verificada"
    assert 12 in v.filas_excluidas(con, "prueba")

    # nada se borra: las celdas siguen igual y la exclusión solo queda anotada con su motivo
    despues = con.execute(
        "SELECT count(*) FROM celdas WHERE fuente_id = 'prueba'"
    ).fetchone()[0]
    assert despues == antes
    motivo = con.execute(
        "SELECT motivo FROM exclusiones WHERE fuente_id = 'prueba' AND fila = 12"
    ).fetchone()[0]
    assert motivo.startswith("duplicados: ")

    # excluir una fila sin hallazgo no se permite
    otro = analitica.conectar(":memory:")
    _sembrar(otro)
    v.validar(otro, "prueba", reglas=[REGLA])
    v.revisar(otro, "prueba", "claude", "Sin exclusiones por ahora.")
    with pytest.raises(ValueError):
        v.aprobar(otro, "prueba", "dueño", excluir=[6])

    # validar de nuevo vuelve a «validada» y borra la revisión y la aprobación
    v.validar(con, "prueba", reglas=[REGLA])
    de_nuevo = v.estado(con, "prueba")
    assert de_nuevo["estado"] == "validada"
    assert de_nuevo["version"] == 2
    assert de_nuevo["revisado_por"] is None
    assert de_nuevo["aprobado_por"] is None

    # la aprobación nueva manda: sin excluir nada, la fila 12 de la aprobación anterior deja de estar excluida
    v.revisar(con, "prueba", "claude", "Esta vez la fila 12 se conserva.")
    v.aprobar(con, "prueba", "dueño")
    assert v.filas_excluidas(con, "prueba") == set()


def test_exigir_verificada_avisa_o_falla():
    con = analitica.conectar(":memory:")
    _sembrar(con)
    with pytest.raises(ValueError):
        v.exigir_verificada(con, "prueba")
    aviso = v.exigir_verificada(con, "prueba", aun_asi=True)
    assert "sin verificar" in aviso

    v.validar(con, "prueba")
    v.revisar(con, "prueba", "claude", "Revisado: propongo corregir el rol.")
    v.aprobar(con, "prueba", "dueño")
    assert v.exigir_verificada(con, "prueba") == ""


# --- el informe en palabras no copia textos abiertos ----------------------------------------------------


def test_el_informe_trae_la_version_y_no_textos_abiertos():
    con = analitica.conectar(":memory:")
    cargar(con, EJEMPLO, fuente="encuesta_servicio")
    v.validar(con, "encuesta_servicio")

    informe = v.informe_md(con, "encuesta_servicio")
    assert "encuesta_servicio" in informe
    assert "versión 1" in informe
    assert "Siguiente paso: una IA revisa y propone; la persona aprueba en el panel." in informe

    import csv

    with EJEMPLO.open(encoding="utf-8-sig", newline="") as archivo:
        respuestas = [fila["p4_que_mejorar"] for fila in csv.DictReader(archivo)]
    abiertas = [respuesta for respuesta in respuestas if respuesta.strip()]
    assert abiertas
    assert all(respuesta not in informe for respuesta in abiertas)
