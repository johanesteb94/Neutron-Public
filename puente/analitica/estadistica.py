"""Pruebas estadísticas para encuestas, en Python puro.

Responde dos preguntas del centro de analítica: «¿esto se relaciona con aquello?»
(chi-cuadrado, Fisher, Spearman, Mann-Whitney, Kruskal) y «¿la diferencia es real o es
azar?» (intervalos de media ponderada y de proporción). Cada función devuelve las mismas
cifras que scipy con tolerancia relativa 1e-6; scipy solo se usa en las pruebas.

El módulo es autónomo: solo la biblioteca estándar. No importa numpy, scipy ni nada de
Neutron. Las distribuciones se calculan con series y fracciones continuas (gamma y beta
incompletas), y los mensajes de error están en palabras.
"""

from __future__ import annotations

import math
from statistics import NormalDist

__all__ = [
    "normal_cdf",
    "normal_sf",
    "normal_ppf",
    "chi2_sf",
    "t_sf",
    "t_ppf",
    "rangos",
    "chi_cuadrado",
    "fisher_exacta",
    "spearman",
    "mann_whitney",
    "kruskal",
    "holm",
    "intervalo_media_ponderada",
    "intervalo_proporcion",
    "magnitud",
]

_SQRT2 = math.sqrt(2.0)
_EPS = 1e-15
_MINIMO = 1e-300
_MAX_ITERACIONES = 10000


# ---------------------------------------------------------------------------
# Normal
# ---------------------------------------------------------------------------


def normal_cdf(x: float) -> float:
    """Probabilidad de que una normal estándar sea menor o igual que `x`."""
    x = float(x)
    if math.isnan(x):
        return math.nan
    if x == math.inf:
        return 1.0
    if x == -math.inf:
        return 0.0
    if x >= 0.0:
        return 0.5 * (1.0 + math.erf(x / _SQRT2))
    return 0.5 * math.erfc(-x / _SQRT2)


def normal_sf(x: float) -> float:
    """Probabilidad de que una normal estándar sea mayor que `x` (cola derecha)."""
    x = float(x)
    if math.isnan(x):
        return math.nan
    if x == math.inf:
        return 0.0
    if x == -math.inf:
        return 1.0
    if x >= 0.0:
        return 0.5 * math.erfc(x / _SQRT2)
    return 0.5 * (1.0 + math.erf(-x / _SQRT2))


def normal_ppf(p: float) -> float:
    """Cuantil de la normal estándar: el valor x con normal_cdf(x) = p."""
    p = float(p)
    if math.isnan(p):
        return math.nan
    if p <= 0.0:
        return -math.inf if p == 0.0 else math.nan
    if p >= 1.0:
        return math.inf if p == 1.0 else math.nan
    return NormalDist().inv_cdf(p)


# ---------------------------------------------------------------------------
# Gamma incompleta regularizada (para chi-cuadrado)
# ---------------------------------------------------------------------------


def _gamma_p(a: float, z: float) -> float:
    """Gamma incompleta regularizada P(a, z) por serie (z pequeño frente a a)."""
    if z <= 0.0:
        return 0.0
    ap = a
    suma = 1.0 / a
    termino = suma
    for _ in range(_MAX_ITERACIONES):
        ap += 1.0
        termino *= z / ap
        suma += termino
        if abs(termino) < abs(suma) * 1e-16:
            break
    return suma * math.exp(a * math.log(z) - z - math.lgamma(a))


def _gamma_q(a: float, z: float) -> float:
    """Gamma incompleta regularizada Q(a, z) por fracción continua (z grande)."""
    b = z + 1.0 - a
    c = 1.0 / _MINIMO
    d = 1.0 / b if b != 0.0 else 1.0 / _MINIMO
    h = d
    for i in range(1, _MAX_ITERACIONES + 1):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < _MINIMO:
            d = _MINIMO
        c = b + an / c
        if abs(c) < _MINIMO:
            c = _MINIMO
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return math.exp(a * math.log(z) - z - math.lgamma(a)) * h


def chi2_sf(x: float, gl: float) -> float:
    """Cola derecha de una chi-cuadrado: igual que scipy.stats.chi2.sf."""
    x = float(x)
    gl = float(gl)
    if math.isnan(x) or math.isnan(gl):
        return math.nan
    if gl <= 0.0:
        raise ValueError("Los grados de libertad deben ser mayores que cero.")
    if x <= 0.0:
        return 1.0
    if x == math.inf:
        return 0.0
    a = gl / 2.0
    z = x / 2.0
    if z < a + 1.0:
        return 1.0 - _gamma_p(a, z)
    return _gamma_q(a, z)


# ---------------------------------------------------------------------------
# Beta incompleta regularizada (para la t de Student)
# ---------------------------------------------------------------------------


def _beta_cf(a: float, b: float, x: float) -> float:
    """Fracción continua de la beta incompleta (Lentz)."""
    qab = a + b
    qap = a + 1.0
    qam = a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < _MINIMO:
        d = _MINIMO
    d = 1.0 / d
    h = d
    for m in range(1, _MAX_ITERACIONES + 1):
        m2 = 2 * m
        aa = m * (b - m) * x / ((qam + m2) * (a + m2))
        d = 1.0 + aa * d
        if abs(d) < _MINIMO:
            d = _MINIMO
        c = 1.0 + aa / c
        if abs(c) < _MINIMO:
            c = _MINIMO
        d = 1.0 / d
        h *= d * c
        aa = -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))
        d = 1.0 + aa * d
        if abs(d) < _MINIMO:
            d = _MINIMO
        c = 1.0 + aa / c
        if abs(c) < _MINIMO:
            c = _MINIMO
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) < _EPS:
            break
    return h


def _beta_inc(a: float, b: float, x: float, y: float | None = None) -> float:
    """Beta incompleta regularizada I_x(a, b)."""
    if x <= 0.0:
        return 0.0
    if y is None:
        y = 1.0 - x
    if y <= 0.0:
        return 1.0
    bruto = math.exp(
        math.lgamma(a + b)
        - math.lgamma(a)
        - math.lgamma(b)
        + a * math.log(x)
        + b * math.log(y)
    )
    if x < (a + 1.0) / (a + b + 2.0):
        return bruto * _beta_cf(a, b, x) / a
    return 1.0 - bruto * _beta_cf(b, a, y) / b


def t_sf(t: float, gl: float) -> float:
    """Cola derecha de una t de Student: igual que scipy.stats.t.sf."""
    t = float(t)
    gl = float(gl)
    if math.isnan(t) or math.isnan(gl):
        return math.nan
    if gl <= 0.0:
        raise ValueError("Los grados de libertad deben ser mayores que cero.")
    if t == math.inf:
        return 0.0
    if t == -math.inf:
        return 1.0
    a = gl / 2.0
    if t == 0.0:
        return 0.5
    if abs(t) > 1e150:
        x, y = 0.0, 1.0
    else:
        t2 = t * t
        x = gl / (gl + t2)
        y = t2 / (gl + t2)
    mitad = 0.5 * _beta_inc(a, 0.5, x, y)
    if t > 0.0:
        return mitad
    return 1.0 - mitad


def _t_ppf_positivo(objetivo: float, gl: float) -> float:
    """Cuantil positivo t >= 0 con cola derecha igual a `objetivo` (<= 0,5)."""
    bajo = 0.0
    alto = 1.0
    for _ in range(1024):
        if t_sf(alto, gl) <= objetivo:
            break
        alto *= 2.0
        if alto > 1e300:
            return math.inf
    for _ in range(200):
        medio = (bajo + alto) / 2.0
        if t_sf(medio, gl) > objetivo:
            bajo = medio
        else:
            alto = medio
        if alto - bajo <= 1e-13 * (1.0 + abs(alto)):
            break
    return (bajo + alto) / 2.0


def t_ppf(p: float, gl: float) -> float:
    """Cuantil de la t de Student: el valor t con t_sf(t, gl) = 1 - p."""
    p = float(p)
    gl = float(gl)
    if math.isnan(p) or math.isnan(gl):
        return math.nan
    if gl <= 0.0:
        raise ValueError("Los grados de libertad deben ser mayores que cero.")
    if p <= 0.0:
        return -math.inf if p == 0.0 else math.nan
    if p >= 1.0:
        return math.inf if p == 1.0 else math.nan
    if p == 0.5:
        return 0.0
    if p < 0.5:
        return -_t_ppf_positivo(p, gl)
    return _t_ppf_positivo(1.0 - p, gl)


# ---------------------------------------------------------------------------
# Rangos y pruebas de asociación
# ---------------------------------------------------------------------------


def rangos(valores) -> list[float]:
    """Rangos 1..n con empates promediados (scipy.stats.rankdata, «average»)."""
    datos = [float(v) for v in valores]
    n = len(datos)
    resultado = [0.0] * n
    orden = sorted(range(n), key=lambda i: datos[i])
    i = 0
    while i < n:
        j = i
        while j + 1 < n and datos[orden[j + 1]] == datos[orden[j]]:
            j += 1
        promedio = (i + j + 2) / 2.0
        for k in range(i, j + 1):
            resultado[orden[k]] = promedio
        i = j + 1
    return resultado


def chi_cuadrado(tabla) -> dict:
    """Prueba chi-cuadrado de independencia para una tabla r×c de conteos.

    Igual que scipy.stats.chi2_contingency(tabla, correction=False): estadístico,
    grados de libertad, p, frecuencias esperadas y V de Cramér.
    """
    filas = [[float(v) for v in fila] for fila in tabla]
    r = len(filas)
    if r < 2:
        raise ValueError("La tabla necesita al menos dos filas.")
    c = len(filas[0])
    if c < 2:
        raise ValueError("La tabla necesita al menos dos columnas.")
    if any(len(fila) != c for fila in filas):
        raise ValueError("Todas las filas deben tener la misma cantidad de columnas.")
    for fila in filas:
        for valor in fila:
            if valor < 0:
                raise ValueError("Los conteos no pueden ser negativos.")
    totales_fila = [sum(fila) for fila in filas]
    totales_col = [sum(filas[i][j] for i in range(r)) for j in range(c)]
    if any(total == 0 for total in totales_fila) or any(
        total == 0 for total in totales_col
    ):
        raise ValueError("Hay una fila o una columna sin observaciones.")
    n = sum(totales_fila)
    esperadas = [
        [totales_fila[i] * totales_col[j] / n for j in range(c)] for i in range(r)
    ]
    estadistico = 0.0
    for i in range(r):
        for j in range(c):
            esperada = esperadas[i][j]
            diferencia = filas[i][j] - esperada
            estadistico += diferencia * diferencia / esperada
    gl = (r - 1) * (c - 1)
    p = chi2_sf(estadistico, gl)
    v_cramer = math.sqrt(estadistico / (n * (min(r, c) - 1)))
    celdas_bajas = sum(1 for fila in esperadas for valor in fila if valor < 5.0)
    pct_celdas_bajas = 100.0 * celdas_bajas / (r * c)
    return {
        "estadistico": estadistico,
        "gl": gl,
        "p": p,
        "esperadas": esperadas,
        "v_cramer": v_cramer,
        "n": n,
        "celdas_bajas": celdas_bajas,
        "pct_celdas_bajas": pct_celdas_bajas,
    }


def _log_hipergeometrica(a: float, r1: float, c1: float, n: float) -> float:
    """Logaritmo de la probabilidad hipergeométrica de una tabla 2×2 con margen a."""
    b = r1 - a
    c = c1 - a
    d = n - r1 - c
    if b < 0 or c < 0 or d < 0:
        return -math.inf
    return (
        math.lgamma(c1 + 1.0)
        - math.lgamma(a + 1.0)
        - math.lgamma(c + 1.0)
        + math.lgamma(n - c1 + 1.0)
        - math.lgamma(b + 1.0)
        - math.lgamma(d + 1.0)
        - math.lgamma(n + 1.0)
        + math.lgamma(r1 + 1.0)
        + math.lgamma(n - r1 + 1.0)
    )


def fisher_exacta(tabla2x2) -> dict:
    """Prueba exacta de Fisher bilateral para una tabla 2×2 de conteos enteros."""
    filas = [[float(v) for v in fila] for fila in tabla2x2]
    if len(filas) != 2 or any(len(fila) != 2 for fila in filas):
        raise ValueError("La prueba de Fisher necesita una tabla de 2 filas y 2 columnas.")
    for fila in filas:
        for valor in fila:
            if valor < 0 or valor != int(valor):
                raise ValueError("Los conteos deben ser enteros no negativos.")
    a, b = int(filas[0][0]), int(filas[0][1])
    c, d = int(filas[1][0]), int(filas[1][1])
    r1, r2 = a + b, c + d
    c1, c2 = a + c, b + d
    n = r1 + r2

    if a * d > 0 and b * c == 0:
        razon_odds: float = math.inf
    elif a * d == 0 and b * c == 0:
        razon_odds = math.nan
    else:
        razon_odds = a * d / (b * c)

    if r1 == 0 or r2 == 0 or c1 == 0 or c2 == 0:
        return {"p": 1.0, "razon_odds": math.nan}

    log_observada = _log_hipergeometrica(a, r1, c1, n)
    umbral = log_observada + math.log(1.0 + 1e-7)
    bajo = max(0, c1 - r2)
    alto = min(r1, c1)
    probabilidades = []
    for x in range(bajo, alto + 1):
        log_p = _log_hipergeometrica(x, r1, c1, n)
        if log_p <= umbral:
            probabilidades.append(math.exp(log_p))
    p = math.fsum(probabilidades)
    return {"p": min(p, 1.0), "razon_odds": razon_odds}


def spearman(x, y) -> dict:
    """Correlación de Spearman bilateral: Pearson sobre los rangos promedio."""
    xs = [float(v) for v in x]
    ys = [float(v) for v in y]
    if len(xs) != len(ys):
        raise ValueError("Las dos variables deben tener la misma cantidad de datos.")
    n = len(xs)
    if n < 3:
        raise ValueError("La correlación de Spearman necesita al menos tres pares.")
    rx = rangos(xs)
    ry = rangos(ys)
    if max(rx) == min(rx) or max(ry) == min(ry):
        raise ValueError("Una de las variables no tiene variación.")
    media_x = sum(rx) / n
    media_y = sum(ry) / n
    covarianza = sum((a - media_x) * (b - media_y) for a, b in zip(rx, ry))
    varianza_x = sum((a - media_x) ** 2 for a in rx)
    varianza_y = sum((b - media_y) ** 2 for b in ry)
    rho = covarianza / math.sqrt(varianza_x * varianza_y)
    rho = max(-1.0, min(1.0, rho))
    if abs(rho) >= 1.0:
        p = 0.0
    else:
        t = rho * math.sqrt((n - 2) / (1.0 - rho * rho))
        p = min(1.0, 2.0 * t_sf(abs(t), n - 2))
    return {"rho": rho, "p": p, "n": n}


def _grupos_empatados(datos: list[float]) -> int:
    """Suma de t³ − t para cada grupo de valores empatados."""
    ordenados = sorted(datos)
    total = 0
    i = 0
    n = len(ordenados)
    while i < n:
        j = i
        while j + 1 < n and ordenados[j + 1] == ordenados[j]:
            j += 1
        t = j - i + 1
        total += t * t * t - t
        i = j + 1
    return total


def mann_whitney(a, b) -> dict:
    """Prueba de Mann-Whitney bilateral asintótica con corrección de continuidad."""
    xs = [float(v) for v in a]
    ys = [float(v) for v in b]
    n1 = len(xs)
    n2 = len(ys)
    if n1 < 1 or n2 < 1:
        raise ValueError("Cada grupo necesita al menos un dato.")
    n = n1 + n2
    todos = xs + ys
    r = rangos(todos)
    r1 = sum(r[:n1])
    u = r1 - n1 * (n1 + 1) / 2.0
    mu = n1 * n2 / 2.0
    empates = _grupos_empatados(todos)
    sigma2 = (n1 * n2 / 12.0) * ((n + 1) - empates / (n * (n - 1)))
    sigma = math.sqrt(sigma2) if sigma2 > 0 else 0.0
    if sigma == 0.0:
        z = math.nan
        p = math.nan
    else:
        if u > mu:
            signo = 1.0
        elif u < mu:
            signo = -1.0
        else:
            signo = 0.0
        z = (u - mu - 0.5 * signo) / sigma
        p = min(1.0, 2.0 * normal_sf(abs(z)))
    return {
        "u": u,
        "z": z,
        "p": p,
        "prob_superioridad": u / (n1 * n2),
        "n1": n1,
        "n2": n2,
    }


def kruskal(*grupos) -> dict:
    """Prueba de Kruskal-Wallis con corrección de empates."""
    if len(grupos) < 2:
        raise ValueError("La prueba de Kruskal necesita al menos dos grupos.")
    tamanos = []
    todos: list[float] = []
    for grupo in grupos:
        datos = [float(v) for v in grupo]
        if not datos:
            raise ValueError("Ningún grupo puede estar vacío.")
        tamanos.append(len(datos))
        todos.extend(datos)
    n = len(todos)
    if max(todos) == min(todos):
        raise ValueError("Todos los valores son iguales: no hay nada que comparar.")
    r = rangos(todos)
    suma = 0.0
    inicio = 0
    for tamano in tamanos:
        suma_rangos = sum(r[inicio : inicio + tamano])
        suma += suma_rangos * suma_rangos / tamano
        inicio += tamano
    h = 12.0 / (n * (n + 1)) * suma - 3.0 * (n + 1)
    empates = _grupos_empatados(todos)
    factor = 1.0 - empates / (n * n * n - n)
    if factor <= 0.0:
        raise ValueError("Todos los valores son iguales: no hay nada que comparar.")
    h /= factor
    gl = len(grupos) - 1
    p = chi2_sf(h, gl)
    epsilon2 = h * (n + 1) / (n * n - 1)
    return {"h": h, "gl": gl, "p": p, "epsilon2": epsilon2, "n": n}


def holm(pvalores) -> list[float]:
    """Ajuste de Holm-Bonferroni, devuelto en el mismo orden de la entrada."""
    ps = [float(p) for p in pvalores]
    m = len(ps)
    for p in ps:
        if math.isnan(p) or p < 0.0 or p > 1.0:
            raise ValueError("Cada p-valor debe estar entre 0 y 1.")
    orden = sorted(range(m), key=lambda i: ps[i])
    ajustados = [0.0] * m
    maximo = 0.0
    for rango, indice in enumerate(orden):
        candidato = ps[indice] * (m - rango)
        if candidato > maximo:
            maximo = candidato
        ajustados[indice] = min(1.0, maximo)
    return ajustados


# ---------------------------------------------------------------------------
# Intervalos de confianza y tamaño del efecto
# ---------------------------------------------------------------------------


def intervalo_media_ponderada(valores, pesos=None, nivel: float = 0.95) -> dict:
    """Intervalo de confianza para una media ponderada, con n efectivo de Kish."""
    xs = [float(v) for v in valores]
    n = len(xs)
    if n < 2:
        raise ValueError("Se necesitan al menos dos valores para el intervalo.")
    if pesos is None:
        ws = [1.0] * n
    else:
        ws = [float(w) for w in pesos]
        if len(ws) != n:
            raise ValueError("Debe haber un peso por cada valor.")
    if any(w < 0.0 for w in ws):
        raise ValueError("Los pesos no pueden ser negativos.")
    if not 0.0 < nivel < 1.0:
        raise ValueError("El nivel de confianza debe estar entre 0 y 1.")
    suma_pesos = math.fsum(ws)
    if suma_pesos <= 0.0:
        raise ValueError("La suma de los pesos debe ser mayor que cero.")
    media = math.fsum(w * x for w, x in zip(ws, xs)) / suma_pesos
    suma_pesos2 = math.fsum(w * w for w in ws)
    n_efectivo = suma_pesos * suma_pesos / suma_pesos2
    if n_efectivo <= 1.0:
        raise ValueError("El tamaño efectivo debe ser mayor que uno.")
    varianza = (
        math.fsum(w * (x - media) ** 2 for w, x in zip(ws, xs))
        / suma_pesos
        * n_efectivo
        / (n_efectivo - 1.0)
    )
    varianza = max(0.0, varianza)
    ee = math.sqrt(varianza / n_efectivo)
    critico = t_ppf((1.0 + nivel) / 2.0, n_efectivo - 1.0)
    return {
        "media": media,
        "n": n,
        "n_efectivo": n_efectivo,
        "ee": ee,
        "inferior": media - critico * ee,
        "superior": media + critico * ee,
        "nivel": nivel,
    }


def intervalo_proporcion(exitos, n, nivel: float = 0.95) -> dict:
    """Intervalo de Wilson (sin corrección de continuidad) para una proporción."""
    exitos = float(exitos)
    n = float(n)
    if n <= 0.0:
        raise ValueError("El tamaño de la muestra debe ser mayor que cero.")
    if exitos < 0.0 or exitos > n:
        raise ValueError("Los éxitos deben quedar entre cero y el tamaño de la muestra.")
    if not 0.0 < nivel < 1.0:
        raise ValueError("El nivel de confianza debe estar entre 0 y 1.")
    p = exitos / n
    z = normal_ppf((1.0 + nivel) / 2.0)
    denominador = 1.0 + z * z / n
    centro = (p + z * z / (2.0 * n)) / denominador
    mitad = (
        z
        / denominador
        * math.sqrt(p * (1.0 - p) / n + z * z / (4.0 * n * n))
    )
    return {
        "p": p,
        "inferior": max(0.0, centro - mitad),
        "superior": min(1.0, centro + mitad),
        "n": n,
    }


def magnitud(medida: str, valor: float) -> str:
    """Traduce un tamaño del efecto a palabras: despreciable, pequeño, mediano o grande."""
    valor = float(valor)
    if medida in ("v_cramer", "rho"):
        cortes = (0.1, 0.3, 0.5)
        comparado = abs(valor)
    elif medida == "epsilon2":
        cortes = (0.01, 0.06, 0.14)
        comparado = abs(valor)
    elif medida == "prob_superioridad":
        cortes = (0.06, 0.14, 0.21)
        comparado = abs(valor - 0.5)
    else:
        raise ValueError(f"No se reconoce la medida «{medida}».")
    if comparado < cortes[0]:
        return "despreciable"
    if comparado < cortes[1]:
        return "pequeño"
    if comparado < cortes[2]:
        return "mediano"
    return "grande"
