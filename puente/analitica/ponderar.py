"""Ponderación de encuestas por estratos y resúmenes de respuestas.

Cada respuesta de la muestra representa a varias personas de la población. El peso de una fila es
N_h / n_h (población del estrato entre respuestas del estrato): cuántas personas representa. Los
estratos que están en la muestra pero no en la población (o al revés) se reportan en palabras y
NUNCA reciben un peso inventado.

También resume una columna: cuenta lo que no es una opinión (no aplica, no responde, desconocido)
aparte, y calcula la media simple y la ponderada. Las cifras las calcula este código, no un modelo.
"""

from __future__ import annotations

import csv
from pathlib import Path

from puente.analitica import NO_APLICA, NO_RESPONDE, likert_a_numero


def _texto(valor) -> str:
    """Texto comparable: sin espacios de sobra y sin distinguir mayúsculas."""
    return " ".join(str(valor or "").strip().split()).casefold()


def _visible(valor) -> str:
    """Texto legible para mostrar: sin espacios de sobra, conservando mayúsculas."""
    return " ".join(str(valor or "").strip().split())


def _clave(valores, estratos) -> str:
    """La clave legible de un estrato, p. ej. «unidad=Biblioteca · sede=Sur · jornada=Nocturna»."""
    return " · ".join(f"{col}={_visible(val)}" for col, val in zip(estratos, valores))


def _entero(valor) -> int:
    """Un total de población como entero; si viene con decimales, se redondea."""
    numero = float(str(valor or "0").strip().replace(",", ".") or 0)
    return int(round(numero))


def _leer_poblacion(ruta, estratos) -> tuple[dict, list, int, dict]:
    """Lee el CSV de población (utf-8-sig): total por combinación de estratos, en el orden del archivo."""
    ruta = Path(ruta)
    with ruta.open(encoding="utf-8-sig", newline="") as archivo:
        lector = csv.DictReader(archivo)
        columnas = [c for c in (lector.fieldnames or [])]
        faltan = [c for c in list(estratos) + ["total"] if c not in columnas]
        if faltan:
            raise ValueError(f"El CSV de población no trae estas columnas: {', '.join(faltan)}")
        poblacion: dict[tuple[str, ...], int] = {}
        orden: list[tuple[str, ...]] = []
        visibles: dict[tuple[str, ...], tuple[str, ...]] = {}
        total_archivo = 0
        for fila in lector:
            clave = tuple(_texto(fila.get(c)) for c in estratos)
            if not all(clave):
                continue
            cantidad = _entero(fila.get("total"))
            total_archivo += cantidad
            if clave not in poblacion:
                orden.append(clave)
                visibles[clave] = tuple(_visible(fila.get(c)) for c in estratos)
            poblacion[clave] = poblacion.get(clave, 0) + cantidad
    return poblacion, orden, total_archivo, visibles


def _respuestas_por_estrato(con, fuente_id: str, estratos) -> dict[tuple[str, ...], dict]:
    """Agrupa las respuestas (filas de celdas) por combinación de estratos."""
    marcas = ", ".join("?" for _ in estratos)
    filas = con.execute(
        f"SELECT fila, columna, valor FROM celdas WHERE fuente_id = ? AND columna IN ({marcas})",
        [fuente_id, *estratos],
    ).fetchall()
    respuestas: dict[int, dict[str, str]] = {}
    for fila, columna, valor in filas:
        respuestas.setdefault(fila, {})[columna] = valor
    grupos: dict[tuple[str, ...], dict] = {}
    for fila, valores in respuestas.items():
        clave = tuple(_texto(valores.get(c)) for c in estratos)
        if not all(clave):
            continue  # una fila sin el estrato completo no se puede asignar
        grupo = grupos.setdefault(clave, {"filas": [], "valores": tuple(_visible(valores.get(c))
                                                                       for c in estratos)})
        grupo["filas"].append(fila)
    return grupos


def ponderar(con, fuente_id: str, estratos: list[str], poblacion_csv) -> dict:
    """Calcula el peso de cada respuesta (N_h / n_h) y lo guarda en la tabla `pesos`.

    `estratos` son las columnas que definen los grupos (p. ej. unidad, sede y jornada). El CSV de
    población trae esas columnas y `total`. Devuelve, por estrato, su población, su muestra y su
    peso; los estratos sin población o sin muestra se reportan en palabras y quedan sin peso.
    Reemplaza los pesos anteriores de esa fuente.
    """
    estratos = list(estratos)
    if not estratos:
        raise ValueError("Hay que indicar al menos una columna de estrato.")
    poblacion, orden, total_poblacion, visibles = _leer_poblacion(poblacion_csv, estratos)
    grupos = _respuestas_por_estrato(con, fuente_id, estratos)
    for clave, grupo in grupos.items():
        visibles.setdefault(clave, grupo["valores"])

    filas_pesos: list[tuple] = []
    resultado: list[dict] = []
    sin_poblacion: list[str] = []
    sin_muestra: list[str] = []
    muestra_con_poblacion = 0

    claves = list(orden) + [c for c in grupos if c not in poblacion]
    for clave in claves:
        poblacion_h = poblacion.get(clave, 0)
        filas_estrato = grupos.get(clave, {}).get("filas", [])
        muestra_h = len(filas_estrato)
        nombre = _clave(visibles[clave], estratos)
        peso = None
        if poblacion_h > 0 and muestra_h > 0:
            peso = poblacion_h / muestra_h
            muestra_con_poblacion += muestra_h
            filas_pesos.extend((fuente_id, fila, nombre, peso) for fila in filas_estrato)
        elif poblacion_h > 0:
            sin_muestra.append(
                f"{nombre}: la población tiene {poblacion_h} personas, pero la muestra no tiene "
                f"respuestas; se queda sin peso."
            )
        else:
            sin_poblacion.append(
                f"{nombre}: la muestra tiene {muestra_h} respuestas, pero la población no trae ese "
                f"estrato; se queda sin peso."
            )
        resultado.append({"clave": nombre, "poblacion": poblacion_h, "muestra": muestra_h,
                          "peso": round(peso, 6) if peso is not None else None})

    con.execute("DELETE FROM pesos WHERE fuente_id = ?", [fuente_id])
    if filas_pesos:
        con.executemany(
            "INSERT INTO pesos (fuente_id, fila, estrato, peso) VALUES (?, ?, ?, ?)", filas_pesos
        )

    return {
        "estratos": resultado,
        "sin_poblacion": sin_poblacion,
        "sin_muestra": sin_muestra,
        "tasa_respuesta": round(muestra_con_poblacion / total_poblacion, 4) if total_poblacion else None,
    }


def _a_numero(valor):
    """El valor como número (acepta coma decimal), o None si no es un número."""
    texto = str(valor or "").strip().replace(",", ".")
    try:
        return float(texto)
    except ValueError:
        return None


def _modo_columna(con, fuente_id: str, columna: str, valores, escala) -> str:
    """«likert» o «numero», según la escala pedida, el diccionario o los valores."""
    if escala:
        return "likert"
    fila = con.execute(
        "SELECT tipo FROM diccionario WHERE fuente_id = ? AND columna = ?", [fuente_id, columna]
    ).fetchone()
    if fila and fila[0] == "likert":
        return "likert"
    if fila and fila[0] == "numero":
        return "numero"
    for valor in valores:
        _, estado = likert_a_numero(valor)
        if estado == "valor":
            return "likert"
    return "numero"


def _interpretar(valor, modo: str, escala):
    """(número, estado) de una respuesta. Los estados no numéricos nunca entran a la media."""
    if modo == "numero":
        texto = " ".join(str(valor or "").strip().lower().split())
        if texto in NO_APLICA:
            return None, "no_aplica"
        if texto in NO_RESPONDE:
            return None, "no_responde"
        numero = _a_numero(valor)
        return (numero, "valor") if numero is not None else (None, "desconocido")
    return likert_a_numero(valor, escala)


def _cerrar_100(porcentajes: dict) -> dict:
    """Redondea a 2 decimales y ajusta el mayor para que la suma sea exactamente 100."""
    if not porcentajes:
        return {}
    redondeados = {clave: round(valor, 2) for clave, valor in porcentajes.items()}
    diferencia = round(100.0 - sum(redondeados.values()), 2)
    if diferencia:
        mayor = max(redondeados, key=lambda clave: redondeados[clave])
        redondeados[mayor] = round(redondeados[mayor] + diferencia, 2)
    return redondeados


def resumen(con, fuente_id: str, columna: str, escala=None) -> dict:
    """Resume una columna de la fuente: media simple y ponderada, y distribución de las opciones.

    Para una Likert usa `likert_a_numero` (con `escala` si se indica); para un número, el número.
    No aplica, no responde y desconocido se cuentan aparte y NO entran a la media. Sin peso para
    ninguna respuesta, `media_ponderada` es None y la respuesta trae un aviso. Los porcentajes de
    la distribución suman 100 y miran solo las respuestas válidas.
    """
    filas = con.execute(
        "SELECT fila, valor FROM celdas WHERE fuente_id = ? AND columna = ? ORDER BY fila",
        [fuente_id, columna],
    ).fetchall()
    if not filas:
        raise ValueError(f"La fuente «{fuente_id}» no tiene respuestas en la columna «{columna}».")

    valores = [valor for _, valor in filas]
    modo = _modo_columna(con, fuente_id, columna, valores, escala)
    pesos = dict(con.execute(
        "SELECT fila, peso FROM pesos WHERE fuente_id = ?", [fuente_id]
    ).fetchall())

    n_no_aplica = n_no_responde = n_desconocido = 0
    datos: list[tuple[float, float | None, str]] = []
    for fila, valor in filas:
        numero, estado = _interpretar(valor, modo, escala)
        if estado == "no_aplica":
            n_no_aplica += 1
        elif estado == "no_responde":
            n_no_responde += 1
        elif estado == "desconocido":
            n_desconocido += 1
        else:
            datos.append((numero, pesos.get(fila), _texto(valor)))

    n_valores = len(datos)
    media_simple = round(sum(numero for numero, _, _ in datos) / n_valores, 4) if n_valores else None

    con_peso = [(numero, peso, etiqueta) for numero, peso, etiqueta in datos if peso is not None]
    total_peso = sum(peso for _, peso, _ in con_peso)
    media_ponderada = (
        round(sum(numero * peso for numero, peso, _ in con_peso) / total_peso, 4)
        if total_peso else None
    )

    opciones: dict[str, dict] = {}
    for numero, peso, etiqueta in datos:
        opcion = opciones.setdefault(etiqueta, {"n": 0, "peso": 0.0, "numero": numero})
        opcion["n"] += 1
        if peso is not None:
            opcion["peso"] += peso

    simples = {etiqueta: 100.0 * dato["n"] / n_valores for etiqueta, dato in opciones.items()}
    simples = _cerrar_100(simples)
    ponderados = None
    if total_peso:
        ponderados = _cerrar_100({
            etiqueta: 100.0 * dato["peso"] / total_peso for etiqueta, dato in opciones.items()
        })
    distribucion = {
        etiqueta: {
            "n": dato["n"],
            "pct_simple": simples[etiqueta],
            "pct_ponderado": ponderados[etiqueta] if ponderados else None,
        }
        for etiqueta, dato in sorted(opciones.items(), key=lambda par: par[1]["numero"])
    }

    faltan_pesos = n_valores - len(con_peso)
    aviso = None
    if not total_peso:
        aviso = ("La fuente no tiene pesos para estas respuestas: la media ponderada no se puede "
                 "calcular. Ejecuta ponderar() primero.")
    elif faltan_pesos:
        aviso = (f"{faltan_pesos} respuesta(s) válida(s) no tienen peso: la media ponderada usa "
                 f"solo las que sí lo tienen.")

    return {
        "n": len(filas),
        "n_valores": n_valores,
        "n_no_aplica": n_no_aplica,
        "n_no_responde": n_no_responde,
        "n_desconocido": n_desconocido,
        "media_simple": media_simple,
        "media_ponderada": media_ponderada,
        "distribucion": distribucion,
        "aviso": aviso,
    }
