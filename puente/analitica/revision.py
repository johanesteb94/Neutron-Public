"""Muestra a ciegas para revisión humana y acuerdo entre codificadores (segmento D, tablero #175).

El modelo codifica respuestas abiertas (tabla `codificacion`); aquí se saca una muestra para que
personas las codifiquen SIN ver la categoría del modelo, se cargan sus respuestas en `revision` y
se mide el acuerdo: primero entre las personas (kappa de Cohen o de Fleiss) y después el modelo
contra el consenso humano (precisión, recall y F1 por categoría).

Reglas del proyecto que se respetan aquí:
- Las cifras las calcula código determinista; ninguna llamada a la nube ni a un modelo.
- Solo biblioteca estándar + DuckDB (ya instalado), sin dependencias nuevas.
- La muestra es A CIEGAS: el CSV nunca lleva la categoría del modelo.
"""

from __future__ import annotations

import csv as _csv
import random
from collections import Counter
from pathlib import Path

from . import fuente_id as _fuente_id

# Columnas del CSV que NO son codificadores (procedencia y texto).
_COLUMNAS_FIJAS = ("muestra", "fuente_id", "columna", "fila", "texto")


def _categorias_del_modelo(con, fuente_id: str, columna: str) -> list[tuple[int, str, str]]:
    """[(fila, texto, categoría)] del último codificado por el modelo, en orden de fila."""
    filas = con.execute(
        """
        WITH ultima AS (
            SELECT fila, categoria,
                   ROW_NUMBER() OVER (PARTITION BY fila ORDER BY fecha DESC, modelo DESC) AS rn
            FROM codificacion
            WHERE fuente_id = ? AND columna = ? AND origen = 'modelo'
        )
        SELECT u.fila, c.valor, u.categoria
        FROM ultima u
        JOIN celdas c
          ON c.fuente_id = ? AND c.columna = ? AND c.fila = u.fila
        WHERE u.rn = 1
        ORDER BY u.fila
        """,
        [fuente_id, columna, fuente_id, columna],
    ).fetchall()
    return [(int(f), "" if v is None else str(v), str(cat)) for f, v, cat in filas]


def _mayores_restos(pesos: dict[str, float], cupos: int) -> dict[str, int]:
    """Reparte `cupos` enteros de forma proporcional a `pesos` (método del mayor resto)."""
    total = sum(pesos.values())
    if cupos <= 0 or total <= 0:
        return {c: 0 for c in pesos}
    cuotas = {c: pesos[c] * cupos / total for c in pesos}
    reparto = {c: int(cuotas[c]) for c in pesos}
    sobra = cupos - sum(reparto.values())
    orden = sorted(pesos, key=lambda c: (-(cuotas[c] - reparto[c]), -pesos[c], c))
    for c in orden[:sobra]:
        reparto[c] += 1
    return reparto


def _reparto(cuenta: dict[str, int], n: int, rng: random.Random, minimo: int = 5) -> dict[str, int]:
    """Cuántas filas sacar de cada categoría: mínimo 5 si existe, el resto proporcional."""
    total = sum(cuenta.values())
    if n >= total:
        return dict(cuenta)
    categorias = sorted(cuenta)
    if n <= 0:
        return {c: 0 for c in categorias}

    base = {c: min(minimo, cuenta[c]) for c in categorias}
    if sum(base.values()) > n:
        # No alcanza para el mínimo: al menos una por categoría, elegidas al azar con la semilla.
        elegidas = rng.sample(categorias, n)
        return {c: 1 if c in elegidas else 0 for c in categorias}

    resto = n - sum(base.values())
    while resto > 0:
        capacidad = {c: cuenta[c] - base[c] for c in categorias}
        if sum(capacidad.values()) == 0:
            break
        asignado = _mayores_restos(capacidad, resto)
        movido = 0
        for c in categorias:
            extra = min(asignado[c], capacidad[c])
            base[c] += extra
            movido += extra
        if movido == 0:
            break
        resto -= movido
    return base


def preparar_muestra(
    con,
    fuente_id: str,
    columna: str,
    salida_csv,
    n: int = 200,
    semilla: int = 1,
    codificadores=("persona_1", "persona_2"),
    muestra: str | None = None,
) -> dict:
    """Saca una muestra estratificada por la categoría del modelo y la deja en un CSV a ciegas.

    Estratifica por la categoría del modelo para que las categorías pequeñas también salgan
    (mínimo 5 por categoría si existen; el resto, proporcional). Es reproducible con `semilla`.

    El CSV (utf-8-sig) lleva `muestra`, `fuente_id`, `columna`, `fila`, `texto` y una columna
    vacía por codificador. NUNCA lleva la categoría del modelo.

    Devuelve {"muestra": nombre, "filas": cuántas, "archivo": ruta}.
    """
    if n <= 0:
        raise ValueError("n debe ser mayor que cero.")
    codificadores = tuple(codificadores)
    if not codificadores:
        raise ValueError("Hace falta al menos un codificador.")
    if muestra is None:
        muestra = _fuente_id(f"{fuente_id}_{columna}")

    filas = _categorias_del_modelo(con, fuente_id, columna)
    if not filas:
        raise ValueError(
            f"No hay codificaciones del modelo para «{columna}» en la fuente «{fuente_id}»: "
            "primero hay que codificar y después sacar la muestra."
        )

    por_categoria: dict[str, list[tuple[int, str]]] = {}
    for fila, texto, categoria in filas:
        por_categoria.setdefault(categoria, []).append((fila, texto))

    rng = random.Random(semilla)
    reparto = _reparto({c: len(v) for c, v in por_categoria.items()}, n, rng)
    elegidas: list[tuple[int, str]] = []
    for categoria in sorted(por_categoria):
        disponibles = por_categoria[categoria]
        cuantas = min(reparto.get(categoria, 0), len(disponibles))
        if cuantas > 0:
            elegidas.extend(rng.sample(disponibles, cuantas))
    elegidas.sort(key=lambda par: par[0])

    destino = Path(salida_csv)
    destino.parent.mkdir(parents=True, exist_ok=True)
    with destino.open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = _csv.writer(archivo)
        escritor.writerow(["muestra", "fuente_id", "columna", "fila", "texto", *codificadores])
        for fila, texto in elegidas:
            escritor.writerow([muestra, fuente_id, columna, fila, texto, *([""] * len(codificadores))])

    return {"muestra": muestra, "filas": len(elegidas), "archivo": str(destino)}


def cargar_revision(con, muestra: str, csv, categorias_validas) -> int:
    """Carga en `revision` lo que codificaron las personas (devuelve cuántas filas cargó).

    `categorias_validas` son las categorías del libro de códigos (incluidos «otro» y «ambiguo» si
    aplican). Una categoría que no esté allí es un error que dice la fila del CSV y el valor:
    una etiqueta inventada no se guarda nunca.
    """
    validas = {str(c) for c in categorias_validas}
    destino = Path(csv)
    with destino.open("r", encoding="utf-8-sig", newline="") as archivo:
        lector = _csv.DictReader(archivo)
        campos = [c for c in (lector.fieldnames or []) if c is not None]
        if "fila" not in campos:
            raise ValueError("El CSV no tiene la columna «fila».")
        codificadores = [c for c in campos if c not in _COLUMNAS_FIJAS]

        cargadas: list[tuple[str, str, int, str, str, str]] = []
        procedencias: set[tuple[str, str]] = set()
        for numero, renglon in enumerate(lector, start=2):
            try:
                fila = int(str(renglon.get("fila") or "").strip())
            except ValueError:
                raise ValueError(f"Fila {numero} del CSV: el número de fila no es válido.") from None
            fuente = (renglon.get("fuente_id") or "").strip()
            columna = (renglon.get("columna") or "").strip()
            if not fuente or not columna:
                fuente, columna = _procedencia(con, fila, (renglon.get("texto") or ""))
            for codificador in codificadores:
                valor = (renglon.get(codificador) or "").strip()
                if not valor:
                    continue
                if valor not in validas:
                    raise ValueError(
                        f"Fila {numero} del CSV (fila {fila}, codificador «{codificador}»): "
                        f"categoría desconocida «{valor}»."
                    )
                cargadas.append((muestra, fuente, fila, columna, codificador, valor))
                procedencias.add((fuente, columna))

    for fuente, columna in sorted(procedencias):
        con.execute(
            "DELETE FROM revision WHERE muestra = ? AND fuente_id = ? AND columna = ?",
            [muestra, fuente, columna],
        )
    if cargadas:
        con.executemany(
            "INSERT INTO revision (muestra, fuente_id, fila, columna, codificador, categoria) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            cargadas,
        )
    return len(cargadas)


def _procedencia(con, fila: int, texto: str) -> tuple[str, str]:
    """Sin `fuente_id`/`columna` en el CSV: se buscan en `celdas` por fila y texto (único)."""
    coincidencias = con.execute(
        "SELECT DISTINCT fuente_id, columna FROM celdas WHERE fila = ? AND valor = ?",
        [fila, texto],
    ).fetchall()
    if len(coincidencias) != 1:
        raise ValueError(
            f"Fila {fila} del CSV: no se puede saber de qué fuente y columna viene "
            "(el CSV no las trae y la búsqueda no es única)."
        )
    return str(coincidencias[0][0]), str(coincidencias[0][1])


def kappa_cohen(a, b) -> float:
    """Kappa de Cohen para dos codificadores con las mismas filas (el orden importa)."""
    a = list(a)
    b = list(b)
    if len(a) != len(b):
        raise ValueError("Los dos codificadores deben tener la misma cantidad de filas.")
    if not a:
        raise ValueError("No hay filas para comparar.")
    n = len(a)
    po = sum(1 for x, y in zip(a, b) if x == y) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    if pe == 1:
        return 1.0
    return (po - pe) / (1 - pe)


def _es_matriz_de_cuentas(datos) -> bool:
    """True si parece una matriz de sujetos × categorías (cada fila suma lo mismo)."""
    if not datos or not all(isinstance(r, (list, tuple)) for r in datos):
        return False
    filas = [list(r) for r in datos]
    if not all(
        all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in r) for r in filas
    ):
        return False
    if len({len(r) for r in filas}) != 1:
        return False  # listas por codificador con largos distintos: se rechazan luego
    sumas = {sum(r) for r in filas}
    # Matriz: muchos sujetos y pocas categorías. Listas por codificador: pocos codificadores.
    return len(sumas) == 1 and 0 not in sumas and len(filas) > len(filas[0])


def kappa_fleiss(datos) -> float:
    """Kappa de Fleiss: acepta una matriz de sujetos × categorías (cuentas) o listas por codificador.

    Con listas, cada lista es un codificador y todas deben cubrir las mismas filas en el mismo orden.
    """
    if not datos:
        raise ValueError("No hay datos para calcular Fleiss.")
    if _es_matriz_de_cuentas(datos):
        filas = [list(r) for r in datos]
        n_sujetos = len(filas)
        n_raters = sum(filas[0])
        n_categorias = len(filas[0])
        if n_raters < 2:
            raise ValueError("Fleiss necesita al menos dos codificadores por sujeto.")
        p_sujeto = [
            (sum(v * v for v in renglon) - n_raters) / (n_raters * (n_raters - 1))
            for renglon in filas
        ]
        proporciones = [
            sum(renglon[j] for renglon in filas) / (n_sujetos * n_raters)
            for j in range(n_categorias)
        ]
    else:
        listas = [list(x) for x in datos]
        largos = {len(x) for x in listas}
        if len(largos) != 1:
            raise ValueError("Todos los codificadores deben tener la misma cantidad de filas.")
        n_sujetos = largos.pop()
        if n_sujetos == 0:
            raise ValueError("No hay filas para comparar.")
        n_raters = len(listas)
        if n_raters < 2:
            raise ValueError("Fleiss necesita al menos dos codificadores.")
        conteos: list[Counter] = [Counter() for _ in range(n_sujetos)]
        for lista in listas:
            for i, valor in enumerate(lista):
                conteos[i][valor] += 1
        p_sujeto = [
            (sum(c * c for c in conteo.values()) - n_raters) / (n_raters * (n_raters - 1))
            for conteo in conteos
        ]
        totales = Counter()
        for lista in listas:
            totales.update(lista)
        proporciones = [totales[cat] / (n_sujetos * n_raters) for cat in sorted(totales)]

    p_medio = sum(p_sujeto) / n_sujetos
    p_esperado = sum(p * p for p in proporciones)
    if p_esperado == 1:
        return 1.0
    return (p_medio - p_esperado) / (1 - p_esperado)


def _predicciones_del_modelo(con, fuente_id: str, columna: str) -> dict[int, str]:
    """{fila: categoría} del último codificado por el modelo."""
    filas = con.execute(
        """
        WITH ultima AS (
            SELECT fila, categoria,
                   ROW_NUMBER() OVER (PARTITION BY fila ORDER BY fecha DESC, modelo DESC) AS rn
            FROM codificacion
            WHERE fuente_id = ? AND columna = ? AND origen = 'modelo'
        )
        SELECT fila, categoria FROM ultima WHERE rn = 1
        """,
        [fuente_id, columna],
    ).fetchall()
    return {int(fila): str(categoria) for fila, categoria in filas}


def _numero(valor, decimales: int = 2) -> str:
    """Número con coma decimal (español)."""
    return f"{valor:.{decimales}f}".replace(".", ",")


def _nivel(kappa) -> str:
    """Palabra para el kappa, según los cortes acordados."""
    if kappa is None:
        return "sin acuerdo calculable"
    if kappa < 0.4:
        return "débil"
    if kappa < 0.6:
        return "moderado"
    if kappa < 0.75:
        return "bueno"
    return "muy bueno"


def metricas(con, muestra: str, fuente_id: str, columna: str) -> dict:
    """Acuerdo entre personas y después el modelo contra el consenso humano.

    `n` es la cantidad de filas con consenso humano (todas las personas coinciden) y predicción
    del modelo: solo esas se pueden comparar. Devuelve:
    {n, kappa, tipo_kappa, acuerdo_simple, por_categoria, f1_macro, lectura}.
    """
    filas = con.execute(
        "SELECT fila, codificador, categoria FROM revision "
        "WHERE muestra = ? AND fuente_id = ? AND columna = ? ORDER BY fila, codificador",
        [muestra, fuente_id, columna],
    ).fetchall()
    por_fila: dict[int, dict[str, str]] = {}
    for fila, codificador, categoria in filas:
        por_fila.setdefault(int(fila), {})[str(codificador)] = str(categoria)

    codificadores = sorted({str(c) for _, c, _ in filas})
    if len(codificadores) < 2:
        return {
            "n": 0,
            "kappa": None,
            "tipo_kappa": None,
            "acuerdo_simple": None,
            "por_categoria": {},
            "f1_macro": 0.0,
            "lectura": "Hacen falta al menos dos personas que hayan codificado la muestra.",
        }

    completas = [
        (fila, datos) for fila, datos in sorted(por_fila.items()) if len(datos) == len(codificadores)
    ]
    if not completas:
        return {
            "n": 0,
            "kappa": None,
            "tipo_kappa": None,
            "acuerdo_simple": None,
            "por_categoria": {},
            "f1_macro": 0.0,
            "lectura": "No hay filas codificadas por todas las personas.",
        }

    if len(codificadores) == 2:
        a = [datos[codificadores[0]] for _, datos in completas]
        b = [datos[codificadores[1]] for _, datos in completas]
        kappa = kappa_cohen(a, b)
        tipo_kappa = "cohen"
        acuerdo_simple = sum(1 for x, y in zip(a, b) if x == y) / len(a)
    else:
        listas = [[datos[c] for _, datos in completas] for c in codificadores]
        kappa = kappa_fleiss(listas)
        tipo_kappa = "fleiss"
        acuerdo_simple = sum(
            1 for _, datos in completas if len({datos[c] for c in codificadores}) == 1
        ) / len(completas)

    consenso = {
        fila: datos[codificadores[0]]
        for fila, datos in completas
        if len({datos[c] for c in codificadores}) == 1
    }
    predicciones = _predicciones_del_modelo(con, fuente_id, columna)
    comparables = {fila: cat for fila, cat in consenso.items() if fila in predicciones}

    categorias = sorted(set(comparables.values()) | {predicciones[f] for f in comparables})
    por_categoria: dict[str, dict] = {}
    for categoria in categorias:
        tp = sum(1 for f, oro in comparables.items() if oro == categoria and predicciones[f] == categoria)
        fp = sum(1 for f, oro in comparables.items() if oro != categoria and predicciones[f] == categoria)
        fn = sum(1 for f, oro in comparables.items() if oro == categoria and predicciones[f] != categoria)
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / (tp + fn) if (tp + fn) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        por_categoria[categoria] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "soporte": tp + fn,
        }

    con_soporte = [m for m in por_categoria.values() if m["soporte"] > 0]
    f1_macro = sum(m["f1"] for m in con_soporte) / len(con_soporte) if con_soporte else 0.0

    lectura = [
        f"Acuerdo entre las personas: kappa de {tipo_kappa} {_numero(kappa)} ({_nivel(kappa)}); "
        f"coincidieron en el {_numero(acuerdo_simple * 100, 1)} % de las filas.",
        f"El modelo frente al consenso humano: F1 macro {_numero(f1_macro)} "
        f"sobre {len(comparables)} filas comparables.",
    ]
    fragiles = [
        (categoria, datos["soporte"])
        for categoria, datos in sorted(por_categoria.items())
        if 0 < datos["soporte"] < 10
    ]
    if fragiles:
        detalle = ", ".join(f"«{c}» con {s}" for c, s in fragiles)
        lectura.append(f"Aviso: {detalle} casos; con menos de 10 la cifra es frágil.")

    return {
        "n": len(comparables),
        "kappa": kappa,
        "tipo_kappa": tipo_kappa,
        "acuerdo_simple": acuerdo_simple,
        "por_categoria": por_categoria,
        "f1_macro": f1_macro,
        "lectura": " ".join(lectura),
    }


def informe_md(metricas: dict) -> str:
    """Texto markdown para el comité, a partir del diccionario que devuelve `metricas`."""
    lineas = ["# Revisión de la codificación", ""]
    lineas.append(f"- Filas con consenso humano y predicción del modelo: {metricas['n']}")
    if metricas.get("kappa") is None:
        lineas.append("- Acuerdo entre personas: no se pudo calcular.")
    else:
        lineas.append(
            f"- Acuerdo entre personas: kappa de {metricas['tipo_kappa']} "
            f"{_numero(metricas['kappa'])} ({_nivel(metricas['kappa'])})."
        )
    if metricas.get("acuerdo_simple") is not None:
        lineas.append(
            f"- Coincidencia simple entre personas: {_numero(metricas['acuerdo_simple'] * 100, 1)} %."
        )
    lineas.append(f"- F1 macro del modelo contra el consenso: {_numero(metricas['f1_macro'])}.")
    lineas.append("")

    por_categoria = metricas.get("por_categoria") or {}
    if por_categoria:
        lineas.append("## Por categoría")
        lineas.append("")
        lineas.append("| Categoría | Precisión | Recall | F1 | Soporte |")
        lineas.append("|---|---:|---:|---:|---:|")
        for categoria, datos in sorted(por_categoria.items()):
            lineas.append(
                f"| {categoria} | {_numero(datos['precision'])} | {_numero(datos['recall'])} "
                f"| {_numero(datos['f1'])} | {datos['soporte']} |"
            )
        lineas.append("")

    lineas.append("## Lectura")
    lineas.append("")
    lineas.append(metricas.get("lectura") or "Sin lectura.")
    lineas.append("")
    lineas.append("Las cifras las calcula código determinista; un modelo no escribe ni completa números.")
    return "\n".join(lineas)
