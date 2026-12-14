"""El contrato común del centro de analítica (puente/analitica/__init__.py): tablas y conversión Likert."""
from puente import analitica


def test_el_esquema_trae_todas_las_tablas_incluidas_las_de_preguntas_abiertas():
    con = analitica.conectar(":memory:")
    tablas = {t for (t,) in con.execute("SHOW TABLES").fetchall()}
    assert {"fuentes", "celdas", "diccionario", "anonimizacion", "codificacion", "revision", "pesos",
            "numeros_abiertos", "vectores", "grupos", "agrupacion"} <= tablas
    assert "numero_abierto" in analitica.TIPOS
    con.execute("INSERT INTO vectores VALUES ('f', 1, 'p', 'embeddinggemma', [0.1, 0.2, 0.3])")
    assert len(con.execute("SELECT vector FROM vectores").fetchone()[0]) == 3


def test_conectar_dos_veces_no_rompe_el_esquema():
    con = analitica.conectar(":memory:")
    con.execute(analitica.ESQUEMA)


def test_likert_no_aplica_y_no_responde_no_son_numeros():
    assert analitica.likert_a_numero("Muy de acuerdo") == (5, "valor")
    assert analitica.likert_a_numero("No aplica") == (None, "no_aplica")
    assert analitica.likert_a_numero("") == (None, "no_responde")
    assert analitica.likert_a_numero("Excelente") == (None, "desconocido")


def test_el_esquema_trae_las_tablas_de_validar():
    import puente.analitica as a
    con = a.conectar(":memory:")
    tablas = {t for (t,) in con.execute("SHOW TABLES").fetchall()}
    assert {"validacion", "verificacion", "exclusiones"} <= tablas
    assert a.ESTADOS[0] == "cargada" and a.ESTADOS[-1] == "verificada"
    assert "en_linea" in a.REVISIONES and "excluir" in a.PROPUESTAS
