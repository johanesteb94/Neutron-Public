"""Pruebas de puente/analitica/estadistica.py.

Los valores fijos se comprueban sin scipy. Las comparaciones usan scipy (instalado solo
para las pruebas) con datos al azar, empates de escala Likert, tamaños de 5 a 300, colas
extremas y tablas de contingencia de 2×2 a 4×5.
"""

from __future__ import annotations

import ast
import inspect
import math
import random
from pathlib import Path

import pytest

from puente.analitica import estadistica as est

APROX = {"rel": 1e-6, "abs": 1e-12}


def _igual(a: float, b: float) -> bool:
    """Compara dos números tratando igual los NaN y los infinitos."""
    a = float(a)
    b = float(b)
    if math.isnan(a) or math.isnan(b):
        return math.isnan(a) and math.isnan(b)
    if math.isinf(a) or math.isinf(b):
        return a == b
    return abs(a - b) <= max(APROX["abs"], APROX["rel"] * max(abs(a), abs(b)))


# ---------------------------------------------------------------------------
# Firmas, independencia de numpy/scipy y valores fijos
# ---------------------------------------------------------------------------


def test_firmas_publicas_y_sin_numpy_ni_scipy() -> None:
    firmas = {
        "normal_cdf": ["x"],
        "normal_sf": ["x"],
        "normal_ppf": ["p"],
        "chi2_sf": ["x", "gl"],
        "t_sf": ["t", "gl"],
        "t_ppf": ["p", "gl"],
        "rangos": ["valores"],
        "chi_cuadrado": ["tabla"],
        "fisher_exacta": ["tabla2x2"],
        "spearman": ["x", "y"],
        "mann_whitney": ["a", "b"],
        "holm": ["pvalores"],
        "intervalo_media_ponderada": ["valores", "pesos", "nivel"],
        "intervalo_proporcion": ["exitos", "n", "nivel"],
        "magnitud": ["medida", "valor"],
    }
    for nombre, parametros in firmas.items():
        funcion = getattr(est, nombre)
        assert callable(funcion)
        assert list(inspect.signature(funcion).parameters) == parametros

    kruskal = inspect.signature(est.kruskal).parameters["grupos"]
    assert kruskal.kind is inspect.Parameter.VAR_POSITIONAL
    assert (
        inspect.signature(est.intervalo_media_ponderada).parameters["nivel"].default
        == 0.95
    )
    assert (
        inspect.signature(est.intervalo_proporcion).parameters["nivel"].default == 0.95
    )
    assert inspect.signature(est.intervalo_media_ponderada).parameters["pesos"].default is None

    fuente = Path(inspect.getsourcefile(est)).read_text(encoding="utf-8")
    arbol = ast.parse(fuente)
    for nodo in ast.walk(arbol):
        if isinstance(nodo, ast.Import):
            for alias in nodo.names:
                assert alias.name.split(".")[0] not in {"numpy", "scipy"}
        elif isinstance(nodo, ast.ImportFrom):
            assert (nodo.module or "").split(".")[0] not in {"numpy", "scipy"}


def test_valores_fijos() -> None:
    assert est.normal_cdf(0.0) == pytest.approx(0.5, abs=1e-15)
    assert est.normal_sf(0.0) == pytest.approx(0.5, abs=1e-15)
    assert est.normal_ppf(0.975) == pytest.approx(1.959963984540054, rel=1e-12)
    assert est.chi2_sf(3.841458820694124, 1) == pytest.approx(0.05, rel=1e-10)
    assert est.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert est.magnitud("rho", 0.35) == "mediano"
    assert est.magnitud("rho", 0.05) == "despreciable"
    assert est.magnitud("rho", 0.1) == "pequeño"
    assert est.magnitud("rho", 0.5) == "grande"
    assert est.magnitud("v_cramer", 0.2) == "pequeño"
    assert est.magnitud("epsilon2", 0.07) == "mediano"
    assert est.magnitud("prob_superioridad", 0.44) == "pequeño"
    assert est.rangos([10, 20, 20, 30]) == [1.0, 2.5, 2.5, 4.0]


def test_errores_de_entrada() -> None:
    with pytest.raises(ValueError):
        est.chi2_sf(1.0, 0)
    with pytest.raises(ValueError):
        est.chi_cuadrado([[0, 0], [1, 2]])
    with pytest.raises(ValueError):
        est.chi_cuadrado([[0, 1], [0, 2]])
    with pytest.raises(ValueError):
        est.chi_cuadrado([[1, 2], [3, 4, 5]])
    with pytest.raises(ValueError):
        est.chi_cuadrado([[1]])
    with pytest.raises(ValueError):
        est.chi_cuadrado([[-1, 2], [3, 4]])
    with pytest.raises(ValueError):
        est.fisher_exacta([[1, 2, 3], [4, 5, 6]])
    with pytest.raises(ValueError):
        est.fisher_exacta([[1.5, 2], [3, 4]])
    with pytest.raises(ValueError):
        est.spearman([1, 2, 3], [1, 2])
    with pytest.raises(ValueError):
        est.spearman([1, 2], [3, 4])
    with pytest.raises(ValueError):
        est.spearman([1, 2, 3], [5, 5, 5])
    with pytest.raises(ValueError):
        est.mann_whitney([], [1, 2])
    with pytest.raises(ValueError):
        est.kruskal([1, 2, 3])
    with pytest.raises(ValueError):
        est.kruskal([1, 2], [])
    with pytest.raises(ValueError):
        est.kruskal([1, 1], [1, 1])
    with pytest.raises(ValueError):
        est.holm([0.1, 1.2])
    with pytest.raises(ValueError):
        est.holm([-0.1, 0.2])
    with pytest.raises(ValueError):
        est.intervalo_media_ponderada([1.0])
    with pytest.raises(ValueError):
        est.intervalo_media_ponderada([1.0, 2.0], [1.0, -2.0])
    with pytest.raises(ValueError):
        est.intervalo_media_ponderada([1.0, 2.0], [1.0])
    with pytest.raises(ValueError):
        est.intervalo_media_ponderada([1.0, 2.0], [0.0, 0.0])
    with pytest.raises(ValueError):
        est.intervalo_proporcion(1, 0)
    with pytest.raises(ValueError):
        est.intervalo_proporcion(6, 5)
    with pytest.raises(ValueError):
        est.magnitud("desconocida", 0.3)


# ---------------------------------------------------------------------------
# Comparaciones contra scipy
# ---------------------------------------------------------------------------


def test_normal_contra_scipy() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    for _ in range(60):
        x = rng.uniform(-12.0, 12.0)
        assert est.normal_cdf(x) == pytest.approx(stats.norm.cdf(x), **APROX)
        assert est.normal_sf(x) == pytest.approx(stats.norm.sf(x), **APROX)
    for x in (5.0, 10.0, 20.0, 30.0, 37.0):
        assert est.normal_sf(x) == pytest.approx(stats.norm.sf(x), **APROX)
        assert est.normal_cdf(-x) == pytest.approx(stats.norm.cdf(-x), **APROX)
    for p in (1e-300, 1e-100, 1e-16, 1e-10, 0.001, 0.025, 0.5, 0.975, 1 - 1e-10):
        assert est.normal_ppf(p) == pytest.approx(stats.norm.ppf(p), **APROX)


def test_chi2_sf_contra_scipy_incluye_colas_extremas() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    for gl in range(1, 61):
        for x in (
            1e-6,
            0.01,
            0.5,
            1.0,
            3.841458820694124,
            rng.uniform(0.0, 200.0),
        ):
            assert est.chi2_sf(x, gl) == pytest.approx(stats.chi2.sf(x, gl), **APROX)
        x_extrema = stats.chi2.isf(1e-12, gl)
        p = est.chi2_sf(x_extrema, gl)
        assert p < 1e-10
        assert p == pytest.approx(stats.chi2.sf(x_extrema, gl), **APROX)


def test_t_contra_scipy_incluye_colas_extremas() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    for gl in range(1, 61):
        for t in (-20.0, -2.0, -0.1, 0.0, 0.1, 2.0, rng.uniform(-20.0, 20.0)):
            assert est.t_sf(t, gl) == pytest.approx(stats.t.sf(t, gl), **APROX)
        t_extrema = stats.t.isf(1e-12, gl)
        assert est.t_sf(t_extrema, gl) < 1e-10
        assert est.t_sf(t_extrema, gl) == pytest.approx(
            stats.t.sf(t_extrema, gl), **APROX
        )
        for p in (1e-6, 0.025, 0.5, 0.975):
            assert est.t_ppf(p, gl) == pytest.approx(
                stats.t.ppf(p, gl), rel=1e-10, abs=1e-12
            )
        assert est.t_ppf(1e-12, gl) == pytest.approx(stats.t.ppf(1e-12, gl), **APROX)
        assert est.t_ppf(1 - 1e-12, gl) == pytest.approx(
            stats.t.ppf(1 - 1e-12, gl), **APROX
        )


def test_rangos_contra_scipy_con_empates() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    for _ in range(50):
        n = rng.randint(5, 300)
        valores = [rng.randint(1, 5) for _ in range(n)]
        obtenidos = est.rangos(valores)
        esperados = stats.rankdata(valores, method="average").tolist()
        assert len(obtenidos) == len(esperados)
        assert obtenidos == pytest.approx(esperados, **APROX)


def test_chi_cuadrado_contra_scipy() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    casos = 0
    while casos < 30:
        filas = rng.randint(2, 4)
        columnas = rng.randint(2, 5)
        tabla = [[rng.randint(0, 30) for _ in range(columnas)] for _ in range(filas)]
        if any(sum(fila) == 0 for fila in tabla):
            continue
        if any(sum(tabla[i][j] for i in range(filas)) == 0 for j in range(columnas)):
            continue
        resultado = est.chi_cuadrado(tabla)
        chi2, p, gl, esperadas = stats.chi2_contingency(tabla, correction=False)
        assert resultado["estadistico"] == pytest.approx(chi2, **APROX)
        assert resultado["p"] == pytest.approx(p, **APROX)
        assert resultado["gl"] == gl
        for fila_obtenida, fila_esperada in zip(resultado["esperadas"], esperadas):
            assert fila_obtenida == pytest.approx(fila_esperada, **APROX)
        n = sum(sum(fila) for fila in tabla)
        assert resultado["n"] == n
        assert resultado["v_cramer"] == pytest.approx(
            math.sqrt(chi2 / (n * (min(filas, columnas) - 1))), **APROX
        )
        assert resultado["celdas_bajas"] == sum(
            1 for fila in esperadas for valor in fila if valor < 5
        )
        assert resultado["pct_celdas_bajas"] == pytest.approx(
            100.0 * resultado["celdas_bajas"] / (filas * columnas), **APROX
        )
        casos += 1


def test_fisher_exacta_contra_scipy() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    for _ in range(50):
        tabla = [[rng.randint(0, 15) for _ in range(2)] for _ in range(2)]
        resultado = est.fisher_exacta(tabla)
        esperado = stats.fisher_exact(tabla, alternative="two-sided")
        assert _igual(resultado["p"], float(esperado.pvalue))
        assert _igual(resultado["razon_odds"], float(esperado.statistic))


def test_spearman_contra_scipy_con_empates_likert() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    casos = 0
    while casos < 30:
        n = rng.randint(5, 300)
        x = [rng.randint(1, 5) for _ in range(n)]
        y = [rng.randint(1, 5) for _ in range(n)]
        if max(x) == min(x) or max(y) == min(y):
            continue
        resultado = est.spearman(x, y)
        esperado = stats.spearmanr(x, y)
        assert resultado["rho"] == pytest.approx(float(esperado.statistic), **APROX)
        assert resultado["p"] == pytest.approx(float(esperado.pvalue), **APROX)
        assert resultado["n"] == n
        casos += 1


def test_mann_whitney_contra_scipy_con_empates_likert() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    for _ in range(40):
        n1 = rng.randint(5, 150)
        n2 = rng.randint(5, 150)
        a = [rng.randint(1, 5) for _ in range(n1)]
        b = [rng.randint(1, 5) for _ in range(n2)]
        resultado = est.mann_whitney(a, b)
        esperado = stats.mannwhitneyu(
            a, b, alternative="two-sided", method="asymptotic", use_continuity=True
        )
        assert resultado["u"] == pytest.approx(float(esperado.statistic), **APROX)
        assert resultado["p"] == pytest.approx(float(esperado.pvalue), **APROX)
        assert resultado["prob_superioridad"] == pytest.approx(
            resultado["u"] / (n1 * n2), **APROX
        )
        assert resultado["n1"] == n1
        assert resultado["n2"] == n2


def test_kruskal_contra_scipy_con_empates_likert() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    casos = 0
    while casos < 25:
        cantidad = rng.randint(2, 5)
        grupos = [
            [rng.randint(1, 5) for _ in range(rng.randint(5, 80))]
            for _ in range(cantidad)
        ]
        todos = [valor for grupo in grupos for valor in grupo]
        if max(todos) == min(todos):
            continue
        resultado = est.kruskal(*grupos)
        esperado = stats.kruskal(*grupos)
        assert resultado["h"] == pytest.approx(float(esperado.statistic), **APROX)
        assert resultado["p"] == pytest.approx(float(esperado.pvalue), **APROX)
        assert resultado["gl"] == cantidad - 1
        assert resultado["n"] == len(todos)
        assert resultado["epsilon2"] == pytest.approx(
            resultado["h"] * (len(todos) + 1) / (len(todos) ** 2 - 1), **APROX
        )
        casos += 1


def test_intervalo_media_ponderada_contra_scipy() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)

    for n in (2, 3, 10, 60, 300):
        valores = [rng.uniform(0.0, 10.0) for _ in range(n)]
        for nivel in (0.8, 0.95):
            resultado = est.intervalo_media_ponderada(valores, None, nivel)
            media = sum(valores) / n
            inferior, superior = stats.t.interval(
                nivel, n - 1, loc=media, scale=stats.sem(valores)
            )
            assert resultado["media"] == pytest.approx(media, **APROX)
            assert resultado["n"] == n
            assert resultado["n_efectivo"] == pytest.approx(n, **APROX)
            assert resultado["ee"] == pytest.approx(stats.sem(valores), **APROX)
            assert resultado["inferior"] == pytest.approx(inferior, **APROX)
            assert resultado["superior"] == pytest.approx(superior, **APROX)
            assert resultado["nivel"] == nivel

    for _ in range(25):
        n = rng.randint(2, 120)
        valores = [rng.uniform(0.0, 10.0) for _ in range(n)]
        pesos = [rng.uniform(0.1, 5.0) for _ in range(n)]
        nivel = rng.choice((0.8, 0.9, 0.95, 0.99))
        resultado = est.intervalo_media_ponderada(valores, pesos, nivel)

        suma = sum(pesos)
        media = sum(w * x for w, x in zip(pesos, valores)) / suma
        n_efectivo = suma * suma / sum(w * w for w in pesos)
        varianza = (
            sum(w * (x - media) ** 2 for w, x in zip(pesos, valores))
            / suma
            * n_efectivo
            / (n_efectivo - 1)
        )
        ee = math.sqrt(varianza / n_efectivo)
        critico = stats.t.ppf((1 + nivel) / 2, n_efectivo - 1)
        assert resultado["media"] == pytest.approx(media, **APROX)
        assert resultado["n_efectivo"] == pytest.approx(n_efectivo, **APROX)
        assert resultado["ee"] == pytest.approx(ee, **APROX)
        assert resultado["inferior"] == pytest.approx(media - critico * ee, **APROX)
        assert resultado["superior"] == pytest.approx(media + critico * ee, **APROX)


def test_intervalo_proporcion_contra_scipy_wilson() -> None:
    stats = pytest.importorskip("scipy.stats")
    rng = random.Random(7)
    for _ in range(60):
        n = rng.randint(1, 300)
        exitos = rng.randint(0, n)
        nivel = rng.choice((0.8, 0.9, 0.95, 0.99))
        resultado = est.intervalo_proporcion(exitos, n, nivel)
        esperado = stats.binomtest(exitos, n).proportion_ci(
            confidence_level=nivel, method="wilson"
        )
        assert resultado["p"] == pytest.approx(exitos / n, **APROX)
        assert resultado["inferior"] == pytest.approx(float(esperado.low), **APROX)
        assert resultado["superior"] == pytest.approx(float(esperado.high), **APROX)
        assert resultado["n"] == n

    # n y éxitos decimales (tamaño efectivo): se usa la misma fórmula de Wilson.
    exitos, n, nivel = 3.5, 10.5, 0.95
    z = stats.norm.ppf((1 + nivel) / 2)
    p = exitos / n
    denominador = 1 + z * z / n
    centro = (p + z * z / (2 * n)) / denominador
    mitad = z / denominador * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    resultado = est.intervalo_proporcion(exitos, n, nivel)
    assert resultado["p"] == pytest.approx(p, **APROX)
    assert resultado["inferior"] == pytest.approx(max(0.0, centro - mitad), **APROX)
    assert resultado["superior"] == pytest.approx(min(1.0, centro + mitad), **APROX)


def test_holm_tope_y_orden() -> None:
    assert est.holm([0.04, 0.01, 0.03, 0.5]) == pytest.approx(
        [0.09, 0.04, 0.09, 0.5]
    )
    assert est.holm([0.9, 0.8]) == pytest.approx([1.0, 1.0])
    assert est.holm([]) == []
