"""Las seis preguntas del centro de analítica sobre una fuente ya guardada en DuckDB.

Ninguna cifra la calcula un modelo: este módulo es solo código determinista. Arma los datos desde las tablas
(`celdas`, `diccionario`, `pesos`, `codificacion`, `revision`, `verificacion`, `exclusiones`), llama a
`puente/analitica/estadistica.py` (Python puro, sin numpy ni scipy) y devuelve un diccionario con n, la prueba,
el valor p, el tamaño del efecto en palabras y los avisos.

Preguntas:

a) `depende` — ¿una categoría depende de otra? (chi-cuadrado o Fisher).
b) `se_mueven_juntas` — ¿dos ordinales suben y bajan juntos? (Spearman).
c) `comparar_grupos` — ¿los grupos califican distinto? (Mann-Whitney o Kruskal-Wallis).
d) `cuanto` — ¿cuánto vale una columna? (media o proporciones, con su intervalo).
e) `por_tema` — ¿quienes mencionan un tema califican distinto? (Mann-Whitney).
f) `ajustar` — Holm sobre los valores p de una misma sesión.

Reglas comunes: la fuente debe estar verificada (o se pasa `aun_asi=True`), las filas excluidas nunca entran a
las cifras, un «no aplica» no es un «no responde» y ninguno se promedia, y un nan nunca sale en el resultado.
"""

from __future__ import annotations

import copy
import itertools
import math
import statistics

from puente.analitica import NO_APLICA, NO_RESPONDE
from puente.analitica import estadistica as est
from puente.analitica.ponderar import _interpretar, _modo_columna
from puente.analitica.revision import metricas
from puente.analitica.validar import exigir_verificada, filas_excluidas

# Un n válido total menor que esto no alcanza para concluir nada.
MIN_N = 10
# Un grupo con menos datos que esto se deja fuera de la comparación.
MIN_GRUPO = 5
# Más que este porcentaje de celdas con menos de 5 esperadas invalida el chi-cuadrado.
MAX_PCT_CELDAS_BAJAS = 20.0
# El libro de códigos solo cuenta como revisado si la muestra de personas llega a estos umbrales.
KAPPA_MIN = 0.75
F1_MIN = 0.80
# Nivel de confianza de los intervalos.
NIVEL = 0.95

AVISO_CAUSA = "Una relación no prueba que una cosa cause la otra."
AVISO_SIN_PESAR = (
    "Las pruebas de relación usan los datos sin ponderar; los pesos solo entran en los intervalos."
)


# ---------------------------------------------------------------------------
# Resultado común
# ---------------------------------------------------------------------------


def _base(pregunta: str, variables: list[str]) -> dict:
    """El diccionario que devuelven todas las funciones públicas, con todas sus claves."""
    return {
        "pregunta": pregunta,
        "prueba": "",
        "variables": list(variables),
        "n": 0,
        "no_aplica": 0,
        "no_responde": 0,
        "desconocido": 0,
        "excluidas": 0,
        "estadistico": None,
        "p": None,
        "efecto": {
            "medida": None,
            "valor": None,
            "inferior": None,
            "superior": None,
            "palabra": None,
        },
        "alcanza": True,
        "avisos": [],
        "detalle": {},
    }


def _avisos_base(res: dict, aviso: str, con, fuente_id: str, *, relacion: bool) -> None:
    """Los avisos que van siempre: primero el de la verificación, después los de la prueba."""
    if aviso:
        res["avisos"].append(aviso)
    if relacion:
        if _pesos(con, fuente_id):
            res["avisos"].append(AVISO_SIN_PESAR)
        res["avisos"].append(AVISO_CAUSA)


def _no_alcanza(res: dict, razon: str) -> dict:
    """Marca el resultado como insuficiente y deja la razón en un aviso."""
    res["alcanza"] = False
    res["estadistico"] = None
    res["p"] = None
    # Sin conclusión tampoco hay efecto: un número suelto se leería como resultado.
    res["efecto"] = {"medida": None, "valor": None, "inferior": None, "superior": None, "palabra": None}
    res["avisos"].append(f"No alcanza para concluir: {razon}")
    return res


def _sin_nan(valor):
    """Convierte cualquier nan (o infinito) en None: nunca sale un nan en un resultado."""
    if isinstance(valor, dict):
        return {clave: _sin_nan(dato) for clave, dato in valor.items()}
    if isinstance(valor, list):
        return [_sin_nan(dato) for dato in valor]
    if isinstance(valor, float) and not math.isfinite(valor):
        return None
    return valor


def _efecto(res: dict, medida: str, valor, inferior=None, superior=None) -> None:
    """Llena el tamaño del efecto con su medida, su intervalo y la palabra que lo traduce."""
    palabra = None
    if valor is not None and math.isfinite(float(valor)):
        palabra = est.magnitud(medida, float(valor))
    res["efecto"] = {
        "medida": medida,
        "valor": valor,
        "inferior": inferior,
        "superior": superior,
        "palabra": palabra,
    }


# ---------------------------------------------------------------------------
# Lectura de datos (privadas)
# ---------------------------------------------------------------------------


def _columna(con, fuente_id: str, columna: str) -> dict[int, str]:
    """{fila: valor} de una columna, sin las filas excluidas. Falla en palabras si no existe."""
    existe = con.execute(
        "SELECT 1 FROM diccionario WHERE fuente_id = ? AND columna = ?", [fuente_id, columna]
    ).fetchone()
    filas = con.execute(
        "SELECT fila, valor FROM celdas WHERE fuente_id = ? AND columna = ? ORDER BY fila",
        [fuente_id, columna],
    ).fetchall()
    if not existe and not filas:
        raise ValueError(
            f"La columna «{columna}» no existe en la fuente «{fuente_id}»: revisa el nombre."
        )
    excluidas = filas_excluidas(con, fuente_id)
    return {
        int(fila): ("" if valor is None else str(valor))
        for fila, valor in filas
        if int(fila) not in excluidas
    }


def _ordinal(
    con, fuente_id: str, columna: str, escala=None
) -> tuple[dict[int, float], dict[str, int]]:
    """{fila: número} solo de las respuestas válidas, y el conteo de las que no lo son."""
    datos = _columna(con, fuente_id, columna)
    modo = _modo_columna(con, fuente_id, columna, list(datos.values()), escala)
    numeros: dict[int, float] = {}
    conteo = {"no_aplica": 0, "no_responde": 0, "desconocido": 0}
    for fila, valor in datos.items():
        numero, estado = _interpretar(valor, modo, escala)
        if estado == "valor" and numero is not None:
            numeros[fila] = numero
        elif estado in conteo:
            conteo[estado] += 1
        else:
            conteo["desconocido"] += 1
    return numeros, conteo


def _categoria(con, fuente_id: str, columna: str) -> tuple[dict[int, str], dict[str, int]]:
    """{fila: categoría} con el texto limpio; no aplica y no responde se cuentan aparte."""
    datos = _columna(con, fuente_id, columna)
    categorias: dict[int, str] = {}
    conteo = {"no_aplica": 0, "no_responde": 0, "desconocido": 0}
    for fila, valor in datos.items():
        texto = str(valor or "").strip()
        normal = " ".join(texto.lower().split())
        if normal in NO_APLICA:
            conteo["no_aplica"] += 1
        elif normal in NO_RESPONDE:
            conteo["no_responde"] += 1
        else:
            categorias[fila] = texto
    return categorias, conteo


def _pesos(con, fuente_id: str) -> dict[int, float]:
    """{fila: peso} de la fuente; {} si la fuente no está ponderada."""
    filas = con.execute(
        "SELECT fila, peso FROM pesos WHERE fuente_id = ?", [fuente_id]
    ).fetchall()
    return {int(fila): float(peso) for fila, peso in filas}


def _sumar_conteos(conteos: list[dict[str, int]]) -> dict[str, int]:
    """Suma los conteos de no aplica, no responde y desconocido de varias columnas."""
    total = {"no_aplica": 0, "no_responde": 0, "desconocido": 0}
    for conteo in conteos:
        for clave in total:
            total[clave] += conteo[clave]
    return total


def _intervalo_superioridad(a: float, n1: int, n2: int) -> tuple[float, float]:
    """Intervalo de Hanley-McNeil para la probabilidad de superioridad."""
    q1 = a / (2.0 - a)
    q2 = 2.0 * a * a / (1.0 + a)
    varianza = (
        a * (1.0 - a) + (n1 - 1) * (q1 - a * a) + (n2 - 1) * (q2 - a * a)
    ) / (n1 * n2)
    critico = est.normal_ppf((1.0 + NIVEL) / 2.0)
    ee = math.sqrt(max(0.0, varianza))
    return max(0.0, a - critico * ee), min(1.0, a + critico * ee)


# ---------------------------------------------------------------------------
# a) ¿Una categoría depende de otra?
# ---------------------------------------------------------------------------


def depende(con, fuente_id: str, x: str, y: str, *, aun_asi=False) -> dict:
    """¿La respuesta de `x` depende de la de `y`? Tabla de contingencia con chi-cuadrado o Fisher.

    Usa las filas con valor en las dos columnas. Con menos de `MIN_N` respuestas, o con menos de dos
    categorías en una de las dos, no alcanza. En una tabla 2×2 con alguna esperada menor que 5 usa la
    prueba exacta de Fisher; en una mayor de 2×2 con más de `MAX_PCT_CELDAS_BAJAS` por ciento de celdas
    bajas no alcanza (hay que juntar categorías). El efecto es la V de Cramér, sin intervalo.
    """
    aviso = exigir_verificada(con, fuente_id, aun_asi=aun_asi)
    res = _base("¿Una variable depende de la otra?", [x, y])
    _avisos_base(res, aviso, con, fuente_id, relacion=True)
    res["excluidas"] = len(filas_excluidas(con, fuente_id))

    datos_x, conteo_x = _categoria(con, fuente_id, x)
    datos_y, conteo_y = _categoria(con, fuente_id, y)
    conteos = _sumar_conteos([conteo_x, conteo_y])
    res.update({clave: conteos[clave] for clave in ("no_aplica", "no_responde", "desconocido")})

    comunes = sorted(set(datos_x) & set(datos_y))
    res["n"] = len(comunes)
    categorias_x = sorted({datos_x[fila] for fila in comunes})
    categorias_y = sorted({datos_y[fila] for fila in comunes})

    if len(comunes) < MIN_N:
        return _sin_nan(
            _no_alcanza(
                res,
                f"hay {len(comunes)} respuestas con las dos variables y hacen falta {MIN_N}.",
            )
        )
    if len(categorias_x) < 2 or len(categorias_y) < 2:
        return _sin_nan(
            _no_alcanza(
                res,
                f"«{x}» tiene {len(categorias_x)} categoría(s) y «{y}» {len(categorias_y)}: "
                "hacen falta al menos dos en cada una.",
            )
        )

    cuenta: dict[tuple[str, str], int] = {}
    for fila in comunes:
        clave = (datos_x[fila], datos_y[fila])
        cuenta[clave] = cuenta.get(clave, 0) + 1
    tabla = [[cuenta.get((cx, cy), 0) for cy in categorias_y] for cx in categorias_x]
    res["detalle"] = {"tabla": tabla, "filas": categorias_x, "columnas": categorias_y}

    chi = est.chi_cuadrado(tabla)
    _efecto(res, "v_cramer", chi["v_cramer"])

    if len(tabla) == 2 and len(tabla[0]) == 2 and min(min(f) for f in chi["esperadas"]) < 5.0:
        fisher = est.fisher_exacta(tabla)
        res["prueba"] = "fisher"
        res["estadistico"] = None
        res["p"] = fisher["p"]
        res["avisos"].append(
            "Celdas pequeñas: hay menos de 5 casos esperados, así que se usó la prueba exacta de Fisher."
        )
        return _sin_nan(res)

    if chi["pct_celdas_bajas"] > MAX_PCT_CELDAS_BAJAS:
        res["p"] = None
        return _sin_nan(
            _no_alcanza(
                res,
                f"el {chi['pct_celdas_bajas']:.0f} % de las celdas tiene menos de 5 casos esperados; "
                "junta categorías parecidas antes de comparar.",
            )
        )

    res["prueba"] = "chi_cuadrado"
    res["estadistico"] = chi["estadistico"]
    res["p"] = chi["p"]
    return _sin_nan(res)


# ---------------------------------------------------------------------------
# b) ¿Dos ordinales se mueven juntos?
# ---------------------------------------------------------------------------


def se_mueven_juntas(con, fuente_id: str, x: str, y: str, *, escala=None, aun_asi=False) -> dict:
    """¿Cuando sube `x` sube `y`? Correlación de Spearman con las filas que tienen valor en las dos.

    Con menos de `MIN_N` pares, o si una de las dos no tiene variación, no alcanza. El efecto es rho con
    su intervalo por la transformación de Fisher.
    """
    aviso = exigir_verificada(con, fuente_id, aun_asi=aun_asi)
    res = _base("¿Las dos variables se mueven juntas?", [x, y])
    _avisos_base(res, aviso, con, fuente_id, relacion=True)
    res["excluidas"] = len(filas_excluidas(con, fuente_id))

    datos_x, conteo_x = _ordinal(con, fuente_id, x, escala)
    datos_y, conteo_y = _ordinal(con, fuente_id, y, escala)
    conteos = _sumar_conteos([conteo_x, conteo_y])
    res.update({clave: conteos[clave] for clave in ("no_aplica", "no_responde", "desconocido")})

    comunes = sorted(set(datos_x) & set(datos_y))
    res["n"] = len(comunes)
    if len(comunes) < MIN_N:
        return _sin_nan(
            _no_alcanza(
                res,
                f"hay {len(comunes)} pares con las dos variables y hacen falta {MIN_N}.",
            )
        )

    xs = [datos_x[fila] for fila in comunes]
    ys = [datos_y[fila] for fila in comunes]
    try:
        resultado = est.spearman(xs, ys)
    except ValueError:
        return _sin_nan(
            _no_alcanza(res, "una de las variables no tiene variación (todas las respuestas son iguales).")
        )

    rho = resultado["rho"]
    res["prueba"] = "spearman"
    res["estadistico"] = rho
    res["p"] = resultado["p"]

    if abs(rho) >= 1.0:
        inferior, superior = rho, rho
    else:
        z = math.atanh(rho)
        ee = 1.0 / math.sqrt(len(comunes) - 3)
        critico = est.normal_ppf((1.0 + NIVEL) / 2.0)
        inferior = math.tanh(z - critico * ee)
        superior = math.tanh(z + critico * ee)
    _efecto(res, "rho", rho, inferior, superior)
    res["detalle"] = {"pares": len(comunes)}
    return _sin_nan(res)


# ---------------------------------------------------------------------------
# c) ¿Los grupos califican distinto?
# ---------------------------------------------------------------------------


def comparar_grupos(
    con, fuente_id: str, medida: str, grupo: str, *, escala=None, aun_asi=False
) -> dict:
    """¿La medida ordinal cambia según el grupo? Mann-Whitney con 2 grupos, Kruskal-Wallis con 3 o más.

    Los grupos con menos de `MIN_GRUPO` datos se dejan fuera con un aviso que los nombra; si quedan menos
    de dos, no alcanza. Con dos grupos el efecto es la probabilidad de superioridad (del primero en orden
    alfabético sobre el segundo) con su intervalo de Hanley-McNeil. Con tres o más el efecto es epsilon²
    sin intervalo y cada par trae su Mann-Whitney con el p ajustado por Holm.
    """
    aviso = exigir_verificada(con, fuente_id, aun_asi=aun_asi)
    res = _base("¿Los grupos califican distinto?", [medida, grupo])
    _avisos_base(res, aviso, con, fuente_id, relacion=True)
    res["excluidas"] = len(filas_excluidas(con, fuente_id))

    datos_medida, conteo_m = _ordinal(con, fuente_id, medida, escala)
    datos_grupo, conteo_g = _categoria(con, fuente_id, grupo)
    conteos = _sumar_conteos([conteo_m, conteo_g])
    res.update({clave: conteos[clave] for clave in ("no_aplica", "no_responde", "desconocido")})

    comunes = sorted(set(datos_medida) & set(datos_grupo))
    por_grupo: dict[str, list[float]] = {}
    for fila in comunes:
        por_grupo.setdefault(datos_grupo[fila], []).append(datos_medida[fila])

    fuera = sorted((nombre, len(v)) for nombre, v in por_grupo.items() if len(v) < MIN_GRUPO)
    for nombre, tamano in fuera:
        del por_grupo[nombre]
    if fuera:
        nombres = ", ".join(f"«{nombre}» ({tamano})" for nombre, tamano in fuera)
        res["avisos"].append(
            f"Se dejaron fuera los grupos con menos de {MIN_GRUPO} respuestas: {nombres}."
        )

    nombres = sorted(por_grupo)
    res["n"] = sum(len(por_grupo[nombre]) for nombre in nombres)
    if len(nombres) < 2:
        return _sin_nan(
            _no_alcanza(
                res,
                f"quedan {len(nombres)} grupo(s) con al menos {MIN_GRUPO} respuestas y hacen falta 2.",
            )
        )

    res["detalle"]["grupos"] = {
        nombre: {"n": len(por_grupo[nombre]), "mediana": statistics.median(por_grupo[nombre])}
        for nombre in nombres
    }

    if len(nombres) == 2:
        primero, segundo = nombres
        valores_a, valores_b = por_grupo[primero], por_grupo[segundo]
        resultado = est.mann_whitney(valores_a, valores_b)
        if not math.isfinite(resultado["p"]):
            return _sin_nan(
                _no_alcanza(res, "todas las respuestas son iguales: no hay nada que comparar.")
            )
        res["prueba"] = "mann_whitney"
        res["estadistico"] = resultado["u"]
        res["p"] = resultado["p"]
        a = resultado["prob_superioridad"]
        inferior, superior = _intervalo_superioridad(a, len(valores_a), len(valores_b))
        _efecto(res, "prob_superioridad", a, inferior, superior)
        res["detalle"]["primero"] = primero
        res["detalle"]["segundo"] = segundo
        return _sin_nan(res)

    grupos = [por_grupo[nombre] for nombre in nombres]
    try:
        resultado = est.kruskal(*grupos)
    except ValueError:
        return _sin_nan(
            _no_alcanza(res, "todas las respuestas son iguales: no hay nada que comparar.")
        )

    res["prueba"] = "kruskal"
    res["estadistico"] = resultado["h"]
    res["p"] = resultado["p"]
    _efecto(res, "epsilon2", resultado["epsilon2"])

    pares = []
    for nombre_a, nombre_b in itertools.combinations(nombres, 2):
        par = est.mann_whitney(por_grupo[nombre_a], por_grupo[nombre_b])
        pares.append(
            {
                "a": nombre_a,
                "b": nombre_b,
                "p": par["p"],
                "prob_superioridad": par["prob_superioridad"],
            }
        )
    finitos = [i for i, par in enumerate(pares) if math.isfinite(par["p"])]
    for par in pares:
        par["p_holm"] = None
    if finitos:
        ajustados = est.holm([pares[i]["p"] for i in finitos])
        for i, ajustado in zip(finitos, ajustados):
            pares[i]["p_holm"] = ajustado
    res["detalle"]["pares"] = pares
    return _sin_nan(res)


# ---------------------------------------------------------------------------
# d) ¿Cuánto vale una columna?
# ---------------------------------------------------------------------------


def cuanto(con, fuente_id: str, columna: str, *, escala=None, aun_asi=False) -> dict:
    """La media (o las proporciones de cada categoría) de una columna, con su intervalo.

    Si el diccionario dice que la columna es una categoría, devuelve el porcentaje de cada categoría con
    su intervalo (Wilson sin pesos; con pesos, un indicador 0/1 ponderado). Si no, devuelve la media con
    intervalo. Con pesos, el intervalo usa el tamaño efectivo de Kish, que es una aproximación. Sin
    `AVISO_CAUSA`: describir una columna no es afirmar una relación.
    """
    aviso = exigir_verificada(con, fuente_id, aun_asi=aun_asi)
    res = _base("¿Cuánto vale la columna?", [columna])
    if aviso:
        res["avisos"].append(aviso)
    res["excluidas"] = len(filas_excluidas(con, fuente_id))

    fila_dic = con.execute(
        "SELECT tipo FROM diccionario WHERE fuente_id = ? AND columna = ?", [fuente_id, columna]
    ).fetchone()
    tipo = fila_dic[0] if fila_dic else None
    pesos = _pesos(con, fuente_id)

    if tipo == "categoria":
        datos, conteo = _categoria(con, fuente_id, columna)
        res.update({clave: conteo[clave] for clave in ("no_aplica", "no_responde", "desconocido")})
        filas = sorted(datos)
        res["n"] = len(filas)
        if len(filas) < 2:
            return _sin_nan(
                _no_alcanza(
                    res,
                    f"hay {len(filas)} respuesta(s) válida(s) y hacen falta al menos 2 para un intervalo.",
                )
            )

        if pesos:
            faltan = [fila for fila in filas if fila not in pesos]
            if faltan:
                raise ValueError(
                    f"Falta el peso de la fila {faltan[0]}: no se pueden ponderar las proporciones."
                )
            res["avisos"].append(_aviso_kish([pesos[fila] for fila in filas]))

        detalle: dict[str, dict] = {}
        for categoria in sorted(set(datos.values())):
            indicador = [1.0 if datos[fila] == categoria else 0.0 for fila in filas]
            if pesos:
                intervalo = est.intervalo_media_ponderada(
                    indicador, [pesos[fila] for fila in filas], NIVEL
                )
                proporcion = intervalo["media"]
            else:
                intervalo = est.intervalo_proporcion(sum(indicador), len(filas), NIVEL)
                proporcion = intervalo["p"]
            detalle[categoria] = {
                "n": int(sum(indicador)),
                "proporcion": proporcion,
                "inferior": intervalo["inferior"],
                "superior": intervalo["superior"],
            }
        res["prueba"] = "proporciones"
        res["detalle"] = {"categorias": detalle}
        return _sin_nan(res)

    numeros, conteo = _ordinal(con, fuente_id, columna, escala)
    res.update({clave: conteo[clave] for clave in ("no_aplica", "no_responde", "desconocido")})
    filas = sorted(numeros)
    res["n"] = len(filas)
    if len(filas) < 2:
        return _sin_nan(
            _no_alcanza(
                res,
                f"hay {len(filas)} respuesta(s) válida(s) y hacen falta al menos 2 para un intervalo.",
            )
        )

    valores = [numeros[fila] for fila in filas]
    if pesos:
        faltan = [fila for fila in filas if fila not in pesos]
        if faltan:
            raise ValueError(
                f"Falta el peso de la fila {faltan[0]}: no se puede ponderar la media."
            )
        lista_pesos = [pesos[fila] for fila in filas]
        intervalo = est.intervalo_media_ponderada(valores, lista_pesos, NIVEL)
        res["avisos"].append(_aviso_kish(lista_pesos))
    else:
        intervalo = est.intervalo_media_ponderada(valores, None, NIVEL)

    res["prueba"] = "media"
    res["detalle"] = {
        "media": intervalo["media"],
        "inferior": intervalo["inferior"],
        "superior": intervalo["superior"],
        "n_efectivo": intervalo["n_efectivo"],
    }
    return _sin_nan(res)


def _aviso_kish(pesos: list[float]) -> str:
    """El aviso que explica el tamaño efectivo de Kish del intervalo ponderado."""
    suma = math.fsum(pesos)
    suma2 = math.fsum(peso * peso for peso in pesos)
    n_efectivo = suma * suma / suma2 if suma2 > 0.0 else float(len(pesos))
    return (
        f"El intervalo usa el tamaño efectivo de Kish (n efectivo = {n_efectivo:.1f}), "
        "una aproximación."
    )


# ---------------------------------------------------------------------------
# e) ¿Quienes mencionan un tema califican distinto?
# ---------------------------------------------------------------------------


def por_tema(
    con, fuente_id: str, abierta: str, tema: str, medida: str, *, escala=None, aun_asi=False
) -> dict:
    """¿Quienes mencionan `tema` en la pregunta abierta califican distinto en `medida`?

    El universo son las filas codificadas en la abierta que además tienen valor en la medida. Mencionan
    las que tienen esa categoría y la cita comprobada o la codificó una persona. Compara mencionan contra
    no mencionan con Mann-Whitney, como `comparar_grupos` con dos grupos. `libro_revisado` dice si la
    muestra de personas llegó a `KAPPA_MIN` y `F1_MIN`; si no, las categorías son solo una propuesta.
    """
    aviso = exigir_verificada(con, fuente_id, aun_asi=aun_asi)
    res = _base("¿Quienes mencionan el tema califican distinto?", [abierta, tema, medida])
    _avisos_base(res, aviso, con, fuente_id, relacion=True)
    res["excluidas"] = len(filas_excluidas(con, fuente_id))

    codificadas = con.execute(
        "SELECT DISTINCT fila FROM codificacion WHERE fuente_id = ? AND columna = ?",
        [fuente_id, abierta],
    ).fetchall()
    if not codificadas:
        raise ValueError(
            f"No hay codificación para la columna abierta «{abierta}» en la fuente «{fuente_id}»."
        )
    universo = {int(fila) for (fila,) in codificadas}
    mencionan_filas = {
        int(fila)
        for (fila,) in con.execute(
            "SELECT DISTINCT fila FROM codificacion WHERE fuente_id = ? AND columna = ? "
            "AND categoria = ? AND (origen = 'humano' OR comprobada)",
            [fuente_id, abierta, tema],
        ).fetchall()
    }

    datos_medida, conteo = _ordinal(con, fuente_id, medida, escala)
    res.update({clave: conteo[clave] for clave in ("no_aplica", "no_responde", "desconocido")})

    validas = sorted(universo & set(datos_medida))
    mencionan = [datos_medida[fila] for fila in validas if fila in mencionan_filas]
    no_mencionan = [datos_medida[fila] for fila in validas if fila not in mencionan_filas]
    res["n"] = len(validas)
    res["detalle"] = {
        "mencionan": {
            "n": len(mencionan),
            "mediana": statistics.median(mencionan) if mencionan else None,
        },
        "no_mencionan": {
            "n": len(no_mencionan),
            "mediana": statistics.median(no_mencionan) if no_mencionan else None,
        },
    }

    revisado = con.execute(
        "SELECT DISTINCT muestra FROM revision WHERE fuente_id = ? AND columna = ? "
        "ORDER BY muestra DESC LIMIT 1",
        [fuente_id, abierta],
    ).fetchone()
    libro_revisado = False
    if revisado:
        medicion = metricas(con, str(revisado[0]), fuente_id, abierta)
        kappa = medicion.get("kappa")
        f1 = medicion.get("f1_macro")
        libro_revisado = (
            kappa is not None and kappa >= KAPPA_MIN and f1 is not None and f1 >= F1_MIN
        )
    if not libro_revisado:
        res["avisos"].append(
            "Las categorías no han pasado la revisión de personas: tómalo como propuesta."
        )
    res["detalle"]["libro_revisado"] = libro_revisado

    if len(mencionan) < MIN_GRUPO or len(no_mencionan) < MIN_GRUPO:
        return _sin_nan(
            _no_alcanza(
                res,
                f"hacen falta al menos {MIN_GRUPO} respuestas con el tema y {MIN_GRUPO} sin él; "
                f"hay {len(mencionan)} que lo mencionan y {len(no_mencionan)} que no.",
            )
        )

    resultado = est.mann_whitney(mencionan, no_mencionan)
    if not math.isfinite(resultado["p"]):
        return _sin_nan(
            _no_alcanza(res, "todas las respuestas son iguales: no hay nada que comparar.")
        )
    res["prueba"] = "mann_whitney"
    res["estadistico"] = resultado["u"]
    res["p"] = resultado["p"]
    a = resultado["prob_superioridad"]
    inferior, superior = _intervalo_superioridad(a, len(mencionan), len(no_mencionan))
    _efecto(res, "prob_superioridad", a, inferior, superior)
    return _sin_nan(res)


# ---------------------------------------------------------------------------
# f) Ajuste de Holm para una sesión con varias preguntas
# ---------------------------------------------------------------------------


def ajustar(resultados: list[dict]) -> list[dict]:
    """Ajusta por Holm los valores p de varios resultados de una misma sesión (devuelve copias).

    A cada resultado le agrega «p_holm» (None si su p es None). Si hay dos o más valores p, cada uno
    recibe el aviso de que el p se ajustó. Los resultados de entrada no se tocan.
    """
    copias = [copy.deepcopy(resultado) for resultado in resultados]
    validos = [
        (indice, resultado["p"])
        for indice, resultado in enumerate(copias)
        if resultado.get("p") is not None and math.isfinite(float(resultado["p"]))
    ]
    for resultado in copias:
        resultado["p_holm"] = None
    if not validos:
        return copias

    ajustados = est.holm([p for _, p in validos])
    for (indice, _), ajustado in zip(validos, ajustados):
        copias[indice]["p_holm"] = ajustado

    if len(validos) >= 2:
        aviso = f"Se hicieron {len(validos)} comparaciones: el valor p se ajustó (Holm)."
        for resultado in copias:
            resultado["avisos"].append(aviso)
    return copias
