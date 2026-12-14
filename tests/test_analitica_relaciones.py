"""Pruebas de puente/analitica/relaciones.py: las seis preguntas sobre una fuente en memoria.

Datos sintéticos, sin red ni datos reales. Las comparaciones con scipy solo corren si scipy está
instalado (`pytest.importorskip`); las cifras del módulo son de Python puro.
"""

import ast
import math
import random
import statistics
from datetime import datetime
from pathlib import Path

import pytest

import puente.analitica as analitica
from puente.analitica import estadistica as est
from puente.analitica import relaciones

ESCALA = ("muy insatisfecho", "insatisfecho", "neutral", "satisfecho", "muy satisfecho")
FUENTE = "encuesta_servicio_2026_1"


# ---------------------------------------------------------------------------
# Ayudas para sembrar la base en memoria
# ---------------------------------------------------------------------------


def _con():
    return analitica.conectar(":memory:")


def _dic(con, columna, tipo="categoria", rol="pregunta_cerrada", fuente=FUENTE):
    con.execute(
        "INSERT INTO diccionario (fuente_id, columna, tipo, rol, n_vacios, n_distintos) "
        "VALUES (?, ?, ?, ?, 0, 0)",
        [fuente, columna, tipo, rol],
    )


def _celda(con, fila, columna, valor, fuente=FUENTE):
    con.execute(
        "INSERT INTO celdas (fuente_id, fila, columna, valor) VALUES (?, ?, ?, ?)",
        [fuente, fila, columna, valor],
    )


def _verificar(con, fuente=FUENTE):
    con.execute(
        "INSERT INTO verificacion (fuente_id, estado, version) VALUES (?, 'verificada', 1)",
        [fuente],
    )


def _sembrar_tabla(con, tabla, fuente=FUENTE):
    """Siembra celdas a partir de una tabla de contingencia r×c (categorías «a», «b», «c»…)."""
    letras = "abcdefghij"
    fila = 0
    for i, conteos in enumerate(tabla):
        for j, cuantos in enumerate(conteos):
            for _ in range(int(cuantos)):
                fila += 1
                _celda(con, fila, "x", letras[i], fuente)
                _celda(con, fila, "y", letras[j], fuente)
    _dic(con, "x")
    _dic(con, "y")


# ---------------------------------------------------------------------------
# a) Fuente sin verificar
# ---------------------------------------------------------------------------


def test_fuente_sin_verificar_falla_y_con_aun_asi_avisa():
    con = _con()
    _sembrar_tabla(con, [[10, 10], [10, 10]])
    # No hay fila en `verificacion`: la fuente está «cargada».
    with pytest.raises(ValueError):
        relaciones.depende(con, FUENTE, "x", "y")

    resultado = relaciones.depende(con, FUENTE, "x", "y", aun_asi=True)
    assert resultado["alcanza"] is True
    assert "no está verificada" in resultado["avisos"][0]


# ---------------------------------------------------------------------------
# b) depende con dos categorías relacionadas (chi-cuadrado)
# ---------------------------------------------------------------------------


def test_depende_chi_cuadrado_igual_a_scipy():
    stats = pytest.importorskip("scipy.stats")
    con = _con()
    tabla = [[40, 15, 5], [10, 45, 10], [5, 10, 60]]
    _sembrar_tabla(con, tabla)
    _verificar(con)

    resultado = relaciones.depende(con, FUENTE, "x", "y")

    chi2, p, _gl, esperadas = stats.chi2_contingency(tabla, correction=False)
    assert min(min(fila) for fila in esperadas) >= 5.0
    v = math.sqrt(chi2 / (200 * (min(3, 3) - 1)))

    assert resultado["prueba"] == "chi_cuadrado"
    assert resultado["n"] == 200
    assert resultado["estadistico"] == pytest.approx(chi2, rel=1e-6)
    assert resultado["p"] == pytest.approx(p, rel=1e-6)
    assert resultado["efecto"]["medida"] == "v_cramer"
    assert resultado["efecto"]["valor"] == pytest.approx(v, rel=1e-6)
    assert relaciones.AVISO_CAUSA in resultado["avisos"]
    assert resultado["efecto"]["palabra"] is not None
    assert resultado["detalle"]["tabla"] == tabla


# ---------------------------------------------------------------------------
# c) depende con una tabla 2×2 pequeña (Fisher)
# ---------------------------------------------------------------------------


def test_depende_dos_por_dos_pequena_usa_fisher():
    stats = pytest.importorskip("scipy.stats")
    con = _con()
    tabla = [[6, 1], [2, 3]]
    _sembrar_tabla(con, tabla)
    _verificar(con)

    resultado = relaciones.depende(con, FUENTE, "x", "y")

    _odds, p = stats.fisher_exact(tabla)
    assert resultado["n"] == 12
    assert resultado["prueba"] == "fisher"
    assert resultado["estadistico"] is None
    assert resultado["p"] == pytest.approx(p, rel=1e-6)
    assert any("celdas" in aviso.lower() for aviso in resultado["avisos"])


# ---------------------------------------------------------------------------
# d) se_mueven_juntas (Spearman)
# ---------------------------------------------------------------------------


def test_se_mueven_juntas_igual_a_scipy():
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    x = [rng.randrange(5) for _ in range(40)]
    y = [min(4, max(0, valor + rng.choice([-1, 0, 0, 1]))) for valor in x]

    con = _con()
    for fila, (valor_x, valor_y) in enumerate(zip(x, y), start=1):
        _celda(con, fila, "x", ESCALA[valor_x])
        _celda(con, fila, "y", ESCALA[valor_y])
    _dic(con, "x", tipo="likert")
    _dic(con, "y", tipo="likert")
    _verificar(con)

    resultado = relaciones.se_mueven_juntas(con, FUENTE, "x", "y", escala=ESCALA)

    rho, p = stats.spearmanr(x, y)
    assert resultado["prueba"] == "spearman"
    assert resultado["n"] == 40
    assert resultado["efecto"]["valor"] == pytest.approx(rho, rel=1e-6)
    assert resultado["p"] == pytest.approx(p, rel=1e-6)
    assert resultado["efecto"]["inferior"] <= rho <= resultado["efecto"]["superior"]
    assert relaciones.AVISO_CAUSA in resultado["avisos"]


# ---------------------------------------------------------------------------
# e) comparar_grupos: Mann-Whitney y Kruskal-Wallis
# ---------------------------------------------------------------------------


def _sembrar_medida_y_grupo(con, grupos, fuente=FUENTE):
    """`grupos` es {nombre: [valores 0..4]} de la medida Likert."""
    fila = 0
    for nombre, valores in grupos.items():
        for valor in valores:
            fila += 1
            _celda(con, fila, "medida", ESCALA[valor], fuente)
            _celda(con, fila, "grupo", nombre, fuente)
    _dic(con, "medida", tipo="likert")
    _dic(con, "grupo")


def test_comparar_dos_grupos_igual_a_scipy():
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    a = [rng.randrange(3) for _ in range(15)]
    b = [2 + rng.randrange(3) for _ in range(15)]

    con = _con()
    _sembrar_medida_y_grupo(con, {"a": a, "b": b})
    _verificar(con)

    resultado = relaciones.comparar_grupos(con, FUENTE, "medida", "grupo", escala=ESCALA)

    _u, p = stats.mannwhitneyu(a, b, alternative="two-sided", method="asymptotic")
    assert resultado["prueba"] == "mann_whitney"
    assert resultado["p"] == pytest.approx(p, rel=1e-6)
    assert resultado["efecto"]["medida"] == "prob_superioridad"
    assert resultado["detalle"]["primero"] == "a"
    assert resultado["detalle"]["segundo"] == "b"


def test_comparar_tres_grupos_igual_a_scipy_y_pares_con_holm():
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    grupos = {
        "a": [rng.randrange(2) for _ in range(12)],
        "b": [1 + rng.randrange(3) for _ in range(12)],
        "c": [2 + rng.randrange(3) for _ in range(12)],
    }

    con = _con()
    _sembrar_medida_y_grupo(con, grupos)
    _verificar(con)

    resultado = relaciones.comparar_grupos(con, FUENTE, "medida", "grupo", escala=ESCALA)

    _h, p = stats.kruskal(*grupos.values())
    assert resultado["prueba"] == "kruskal"
    assert resultado["p"] == pytest.approx(p, rel=1e-6)
    assert resultado["efecto"]["medida"] == "epsilon2"
    assert len(resultado["detalle"]["pares"]) == 3
    for par in resultado["detalle"]["pares"]:
        assert par["p_holm"] >= par["p"]


# ---------------------------------------------------------------------------
# f) Grupos pequeños y grupos con todo igual
# ---------------------------------------------------------------------------


def test_grupo_con_tres_datos_queda_fuera_y_se_nombra():
    con = _con()
    _sembrar_medida_y_grupo(
        con,
        {
            "a": [0, 1, 2, 3, 4, 0, 1, 2, 3, 4],
            "b": [1, 2, 3, 4, 0, 1, 2, 3, 4, 0],
            "c": [2, 2, 2],
        },
    )
    _verificar(con)

    resultado = relaciones.comparar_grupos(con, FUENTE, "medida", "grupo", escala=ESCALA)

    assert resultado["alcanza"] is True
    assert "c" not in resultado["detalle"]["grupos"]
    assert set(resultado["detalle"]["grupos"]) == {"a", "b"}
    assert any("«c» (3)" in aviso for aviso in resultado["avisos"])


def test_grupos_con_todo_igual_no_alcanza():
    con = _con()
    _sembrar_medida_y_grupo(
        con,
        {"a": [2] * 6, "b": [2] * 6},
    )
    _verificar(con)

    resultado = relaciones.comparar_grupos(con, FUENTE, "medida", "grupo", escala=ESCALA)

    assert resultado["alcanza"] is False
    assert resultado["p"] is None
    assert any("todas las respuestas son iguales" in aviso for aviso in resultado["avisos"])


# ---------------------------------------------------------------------------
# g) No aplica, no responde y desconocido se cuentan aparte
# ---------------------------------------------------------------------------


def test_no_aplica_no_responde_y_desconocido_no_entran_a_n():
    con = _con()
    validos = [0, 1, 2, 3, 4, 0, 1, 2]
    fila = 0
    for valor in validos:
        fila += 1
        _celda(con, fila, "satisfaccion", ESCALA[valor])
    for texto in ("no aplica", "no aplica", "no responde", "muy raro"):
        fila += 1
        _celda(con, fila, "satisfaccion", texto)
    _dic(con, "satisfaccion", tipo="likert")
    _verificar(con)

    resultado = relaciones.cuanto(con, FUENTE, "satisfaccion", escala=ESCALA)

    assert resultado["n"] == len(validos)
    assert resultado["no_aplica"] == 2
    assert resultado["no_responde"] == 1
    assert resultado["desconocido"] == 1
    assert resultado["detalle"]["media"] == pytest.approx(
        statistics.mean([valor + 1 for valor in validos])
    )


# ---------------------------------------------------------------------------
# h) Las filas excluidas no entran a las cifras
# ---------------------------------------------------------------------------


def test_fila_excluida_no_entra_a_n():
    con = _con()
    for fila in range(1, 21):
        _celda(con, fila, "satisfaccion", ESCALA[fila % 5])
    _dic(con, "satisfaccion", tipo="likert")
    _verificar(con)
    con.execute(
        "INSERT INTO exclusiones (fuente_id, fila, motivo, version) VALUES (?, ?, 'x', 1)",
        [FUENTE, 3],
    )

    resultado = relaciones.cuanto(con, FUENTE, "satisfaccion", escala=ESCALA)

    assert resultado["n"] == 19
    assert resultado["excluidas"] == 1


# ---------------------------------------------------------------------------
# i) cuanto: media simple, media ponderada y proporciones
# ---------------------------------------------------------------------------


def test_cuanto_media_simple_y_ponderada():
    con = _con()
    valores = [1, 2, 3, 4, 5, 2, 3, 4]
    for fila, valor in enumerate(valores, start=1):
        _celda(con, fila, "satisfaccion", ESCALA[valor - 1])
    _dic(con, "satisfaccion", tipo="likert")
    _verificar(con)

    simple = relaciones.cuanto(con, FUENTE, "satisfaccion", escala=ESCALA)
    assert simple["prueba"] == "media"
    assert simple["detalle"]["media"] == pytest.approx(statistics.mean(valores))

    pesos = [1.0, 1.0, 1.0, 2.0, 2.0, 1.0, 3.0, 1.0]
    for fila, peso in enumerate(pesos, start=1):
        con.execute(
            "INSERT INTO pesos (fuente_id, fila, estrato, peso) VALUES (?, ?, 'e', ?)",
            [FUENTE, fila, peso],
        )

    ponderada = relaciones.cuanto(con, FUENTE, "satisfaccion", escala=ESCALA)
    esperada = sum(v * w for v, w in zip(valores, pesos)) / sum(pesos)
    assert ponderada["detalle"]["media"] == pytest.approx(esperada)
    assert any("Kish" in aviso for aviso in ponderada["avisos"])


def test_cuanto_categorias_suman_uno():
    con = _con()
    respuestas = ["rojo", "azul", "rojo", "verde", "azul", "rojo", "verde", "azul", "rojo", "rojo"]
    for fila, valor in enumerate(respuestas, start=1):
        _celda(con, fila, "color", valor)
    _dic(con, "color", tipo="categoria")
    _verificar(con)

    resultado = relaciones.cuanto(con, FUENTE, "color")

    assert resultado["prueba"] == "proporciones"
    categorias = resultado["detalle"]["categorias"]
    assert set(categorias) == {"rojo", "azul", "verde"}
    assert sum(dato["proporcion"] for dato in categorias.values()) == pytest.approx(1.0, rel=1e-9)


# ---------------------------------------------------------------------------
# j) por_tema: mencionan contra no mencionan
# ---------------------------------------------------------------------------


def test_por_tema_sin_revision_avisa_propuesta_e_igual_a_scipy():
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    valores = [rng.randrange(5) for _ in range(30)]

    con = _con()
    for fila, valor in enumerate(valores, start=1):
        _celda(con, fila, "satisfaccion", ESCALA[valor])
        categoria = "tema_a" if fila % 2 == 1 else "tema_b"
        con.execute(
            "INSERT INTO codificacion (fuente_id, fila, columna, categoria, cita, comprobada, "
            "libro, libro_version, modelo, origen, fecha) "
            "VALUES (?, ?, 'abierta', ?, 'cita', TRUE, 'libro', '1', 'local', 'modelo', ?)",
            [FUENTE, fila, categoria, datetime(2026, 1, 1)],
        )
    _dic(con, "satisfaccion", tipo="likert")
    _dic(con, "abierta", tipo="texto_abierto", rol="pregunta_abierta")
    _verificar(con)

    resultado = relaciones.por_tema(con, FUENTE, "abierta", "tema_a", "satisfaccion", escala=ESCALA)

    mencionan = [valor for i, valor in enumerate(valores) if (i + 1) % 2 == 1]
    no_mencionan = [valor for i, valor in enumerate(valores) if (i + 1) % 2 == 0]
    _u, p = stats.mannwhitneyu(mencionan, no_mencionan, alternative="two-sided", method="asymptotic")

    assert resultado["p"] == pytest.approx(p, rel=1e-6)
    assert resultado["detalle"]["libro_revisado"] is False
    assert any("propuesta" in aviso for aviso in resultado["avisos"])
    assert resultado["detalle"]["mencionan"]["n"] == len(mencionan)
    assert resultado["detalle"]["no_mencionan"]["n"] == len(no_mencionan)


def test_por_tema_con_pocos_que_mencionan_no_alcanza():
    rng = random.Random(7)
    con = _con()
    for fila in range(1, 41):
        _celda(con, fila, "satisfaccion", ESCALA[rng.randrange(5)])
        categoria = "tema_a" if fila <= 3 else "tema_b"
        con.execute(
            "INSERT INTO codificacion (fuente_id, fila, columna, categoria, cita, comprobada, "
            "libro, libro_version, modelo, origen, fecha) "
            "VALUES (?, ?, 'abierta', ?, 'cita', TRUE, 'libro', '1', 'local', 'modelo', ?)",
            [FUENTE, fila, categoria, datetime(2026, 1, 1)],
        )
    _dic(con, "satisfaccion", tipo="likert")
    _dic(con, "abierta", tipo="texto_abierto", rol="pregunta_abierta")
    _verificar(con)

    resultado = relaciones.por_tema(con, FUENTE, "abierta", "tema_a", "satisfaccion", escala=ESCALA)

    assert resultado["alcanza"] is False
    assert resultado["p"] is None
    assert resultado["efecto"]["valor"] is None


def test_sin_conclusion_no_queda_efecto():
    con = _con()
    # 3×3 con casi todas las celdas pequeñas: chi-cuadrado no alcanza y la V de Cramér no debe quedar
    _sembrar_tabla(con, [[6, 1, 1], [1, 2, 1], [1, 1, 2]])
    _verificar(con)

    resultado = relaciones.depende(con, FUENTE, "x", "y")

    assert resultado["alcanza"] is False
    assert resultado["efecto"]["valor"] is None
    assert resultado["efecto"]["palabra"] is None


# ---------------------------------------------------------------------------
# k) ajustar: Holm sobre varios resultados
# ---------------------------------------------------------------------------


def test_ajustar_holm_y_no_cambia_la_entrada():
    entradas = [{"p": 0.01, "avisos": []}, {"p": 0.04, "avisos": []}, {"p": 0.03, "avisos": []}]

    salida = relaciones.ajustar(entradas)

    esperados = est.holm([0.01, 0.04, 0.03])
    for resultado, esperado in zip(salida, esperados):
        assert resultado["p_holm"] == pytest.approx(esperado)
        assert any("Holm" in aviso for aviso in resultado["avisos"])

    # La entrada no cambia.
    assert all("p_holm" not in resultado for resultado in entradas)
    assert all(resultado["avisos"] == [] for resultado in entradas)


# ---------------------------------------------------------------------------
# l) Menos de 10 pares: no alcanza
# ---------------------------------------------------------------------------


def test_menos_de_diez_pares_no_alcanza():
    con = _con()
    for fila, valor in enumerate([0, 1, 2, 3, 4, 1, 2, 3, 4], start=1):
        _celda(con, fila, "x", ESCALA[valor])
        _celda(con, fila, "y", ESCALA[4 - valor])
    _dic(con, "x", tipo="likert")
    _dic(con, "y", tipo="likert")
    _verificar(con)

    resultado = relaciones.se_mueven_juntas(con, FUENTE, "x", "y", escala=ESCALA)

    assert resultado["alcanza"] is False
    assert resultado["p"] is None
    assert any(aviso.startswith("No alcanza para concluir") for aviso in resultado["avisos"])


# ---------------------------------------------------------------------------
# m) El módulo no usa numpy ni scipy
# ---------------------------------------------------------------------------


def test_relaciones_no_importa_numpy_ni_scipy():
    fuente = Path(relaciones.__file__).read_text(encoding="utf-8")
    arbol = ast.parse(fuente)
    modulos = set()
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                modulos.add(alias.name.split(".")[0])
        elif isinstance(nodo, ast.ImportFrom) and nodo.module:
            modulos.add(nodo.module.split(".")[0])
    assert "numpy" not in modulos
    assert "scipy" not in modulos
