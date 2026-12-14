"""Validación de una fuente ANTES de sacar cifras (etapa 2 del centro de analítica).

Una fuente cargada no sirve para cifras hasta que está «verificada». Este archivo corre siete revisiones
de los datos ya cargados (roles, escala, vacíos, duplicados, población, respuestas en línea y coherencia),
guarda cada problema como un hallazgo con una propuesta, y después acompaña el flujo de estados:

    cargada → validada → revisada → verificada

La validación la calcula código determinista (DuckDB y Python); Claude revisa y propone por escrito, y el
dueño aprueba. Ninguno de los dos basta solo. NADA se borra: una fila excluida solo queda anotada en
`exclusiones` con su motivo y su versión.

Los detalles de los hallazgos nunca copian respuestas abiertas de personas: solo columnas, filas,
conteos y valores de columnas likert, categoría o número.
"""

from __future__ import annotations

from datetime import datetime

from . import NO_RESPONDE, REVISIONES, likert_a_numero
from .ponderar import _leer_poblacion, _texto

# Lo que NO es una respuesta: incluye la cadena vacía (la ingesta guarda un vacío como '').
_VACIOS = {_texto(valor) for valor in NO_RESPONDE}

_TITULOS = {
    "roles": "Roles",
    "escala": "Escala",
    "vacios": "Vacíos",
    "duplicados": "Duplicados",
    "poblacion": "Población",
    "en_linea": "Respuestas en línea",
    "coherencia": "Coherencia",
}

_QUE_FALTA = {
    "cargada": "falta validar los datos (correr las revisiones) y después la revisión escrita de una IA",
    "validada": "falta la revisión escrita de una IA y la aprobación de la persona",
    "revisada": "falta la aprobación de la persona (en el panel)",
    "verificada": "",
}


def _mostrar(valor) -> str:
    """Texto legible: sin espacios de sobra y conservando mayúsculas."""
    return " ".join(str(valor if valor is not None else "").strip().split())


def _vacio(valor) -> bool:
    """Un vacío es la cadena vacía o una de las formas de «no responde»."""
    return _texto(valor) in _VACIOS


def _numero(valor) -> float | None:
    """El número de una celda, aceptando la coma decimal; None si no se puede leer."""
    texto = _mostrar(valor).replace(",", ".")
    if not texto:
        return None
    try:
        return float(texto)
    except ValueError:
        return None


def _pct(parte: int, total: int) -> str:
    """Una proporción como texto de porcentaje con un decimal."""
    if not total:
        return "0 %"
    return f"{parte * 100 / total:.1f} %".replace(".", ",")


def _h(revision: str, detalle: str, propuesta: str, fila=None, columna=None) -> dict:
    """Un hallazgo ya armado (todavía sin número)."""
    return {
        "revision": revision,
        "fila": fila,
        "columna": columna,
        "detalle": detalle,
        "propuesta": propuesta,
    }


def _tabla(con, fuente_id: str) -> dict[int, dict[str, str]]:
    """Las celdas de una fuente como {fila: {columna: valor}}, con los vacíos ya como ''."""
    filas = con.execute(
        "SELECT fila, columna, valor FROM celdas WHERE fuente_id = ?", [fuente_id]
    ).fetchall()
    if not filas:
        raise ValueError(
            f"La fuente «{fuente_id}» no tiene celdas cargadas: primero hay que cargarla."
        )
    datos: dict[int, dict[str, str]] = {}
    for fila, columna, valor in filas:
        datos.setdefault(int(fila), {})[columna] = "" if valor is None else str(valor)
    return datos


def _columnas(con, fuente_id: str, datos: dict[int, dict[str, str]]) -> list[dict]:
    """Tipo y rol de cada columna según el diccionario (las que falten se ignoran)."""
    filas = con.execute(
        "SELECT columna, tipo, rol FROM diccionario WHERE fuente_id = ? ORDER BY columna",
        [fuente_id],
    ).fetchall()
    columnas = [{"columna": c, "tipo": t, "rol": r} for c, t, r in filas]
    conocidas = {c["columna"] for c in columnas}
    sueltas = sorted({col for valores in datos.values() for col in valores} - conocidas)
    for columna in sueltas:
        columnas.append({"columna": columna, "tipo": "", "rol": "ignorar"})
    return columnas


# --- a) roles: el tipo de la columna y para qué se usa no cuadran --------------------------------------


def _revisar_roles(columnas: list[dict]) -> list[dict]:
    salida = []
    for c in columnas:
        tipo, rol = c["tipo"], c["rol"]
        if tipo in ("likert", "categoria") and rol == "pregunta_abierta":
            problema = (
                f"La columna «{c['columna']}» es de tipo {tipo} pero su rol dice «pregunta_abierta»: "
                "un dato cerrado no se lee como texto libre."
            )
        elif tipo == "texto_abierto" and rol in ("pregunta_cerrada", "dimension"):
            problema = (
                f"La columna «{c['columna']}» es texto libre pero su rol dice «{rol}»: no se puede contar "
                "ni promediar como si fuera una respuesta cerrada."
            )
        elif tipo == "identificador" and rol not in ("identificador", "ignorar"):
            problema = (
                f"La columna «{c['columna']}» identifica a la persona o el registro pero su rol dice "
                f"«{rol}»: no debe entrar en las cifras."
            )
        else:
            problema = ""
        if problema:
            salida.append(_h("roles", problema, "corregir_rol", columna=c["columna"]))
    return salida


# --- b) escala: un valor que no pertenece a la escala o que no es un número ------------------------------


def _revisar_escala(columnas: list[dict], datos: dict[int, dict[str, str]]) -> list[dict]:
    salida = []
    for c in columnas:
        if c["tipo"] == "likert":
            for fila in sorted(datos):
                valor = datos[fila].get(c["columna"], "")
                _, estado = likert_a_numero(valor)
                if estado == "desconocido":
                    salida.append(_h(
                        "escala",
                        f"En «{c['columna']}» el valor «{_mostrar(valor)}» no está en ninguna escala conocida.",
                        "revisar",
                        fila=fila,
                        columna=c["columna"],
                    ))
        elif c["tipo"] == "numero":
            for fila in sorted(datos):
                valor = datos[fila].get(c["columna"], "")
                if not _vacio(valor) and _numero(valor) is None:
                    salida.append(_h(
                        "escala",
                        f"En «{c['columna']}» el valor «{_mostrar(valor)}» no se puede leer como número.",
                        "revisar",
                        fila=fila,
                        columna=c["columna"],
                    ))
    return salida


# --- c) vacíos: cuántos hay por columna y si se concentran en un grupo ----------------------------------


def _revisar_vacios(columnas: list[dict], datos: dict[int, dict[str, str]], filas: list[int]) -> list[dict]:
    salida: list[dict] = []
    total = len(filas)
    if not total:
        return salida

    conteo: dict[str, int] = {}
    for c in columnas:
        columna, rol = c["columna"], c["rol"]
        if rol in ("ignorar", "identificador"):
            continue
        vacios = sum(1 for fila in filas if _vacio(datos[fila].get(columna)))
        conteo[columna] = vacios
        if vacios:
            salida.append(_h(
                "vacios",
                f"La columna «{columna}» tiene {vacios} de {total} filas vacías ({_pct(vacios, total)}).",
                "marcar",
                columna=columna,
            ))

    # Concentración: dentro de un grupo grande de una columna «dimension», el vacío de otra columna
    # pesa al menos el doble que en el total. Así se detecta, p. ej., toda una sede sin responder algo.
    vistos: set[tuple[str, str, str]] = set()
    for d in columnas:
        if d["rol"] != "dimension" or d["tipo"] == "texto_abierto":
            continue  # agrupar por texto libre copiaría respuestas de personas
        grupos: dict[str, list[int]] = {}
        for fila in filas:
            valor = _texto(datos[fila].get(d["columna"]))
            if valor:
                grupos.setdefault(valor, []).append(fila)
        for miembros in grupos.values():
            if len(miembros) < 10:
                continue
            for c in columnas:
                columna, rol = c["columna"], c["rol"]
                if columna == d["columna"] or rol in ("ignorar", "identificador"):
                    continue
                general = conteo.get(columna, 0)
                if not general:
                    continue
                vacios = sum(1 for fila in miembros if _vacio(datos[fila].get(columna)))
                if not vacios:
                    continue
                if vacios / len(miembros) >= 2 * (general / total):
                    clave = (d["columna"], _texto(datos[miembros[0]].get(d["columna"])), columna)
                    if clave in vistos:
                        continue
                    vistos.add(clave)
                    grupo = _mostrar(datos[miembros[0]].get(d["columna"]))
                    salida.append(_h(
                        "vacios",
                        f"En «{columna}» el vacío se concentra en {grupo} (columna «{d['columna']}»): "
                        f"{vacios} de {len(miembros)} filas ({_pct(vacios, len(miembros))}) "
                        f"frente a {_pct(general, total)} general.",
                        "marcar",
                        columna=columna,
                    ))
    return salida


# --- d) duplicados: filas iguales en todo lo que no identifica ------------------------------------------


def _revisar_duplicados(columnas: list[dict], datos: dict[int, dict[str, str]], filas: list[int]) -> list[dict]:
    salida = []
    contenido = [c["columna"] for c in columnas if c["rol"] not in ("identificador", "ignorar")]
    if not contenido:
        return salida
    vistas: dict[tuple, int] = {}
    for fila in filas:
        clave = tuple(_texto(datos[fila].get(columna)) for columna in contenido)
        if clave in vistas:
            salida.append(_h(
                "duplicados",
                f"La fila {fila} es igual a la fila {vistas[clave]} en todas las columnas de contenido "
                "(no cuentan las columnas que identifican).",
                "excluir",
                fila=fila,
            ))
        else:
            vistas[clave] = fila
    return salida


# --- e) población: combinaciones que no cuadran entre la encuesta y la población ------------------------


def _revisar_poblacion(datos, filas, estratos, poblacion_csv) -> list[dict]:
    salida = []
    poblacion, orden, _, visibles = _leer_poblacion(poblacion_csv, estratos)

    etiquetas: dict[tuple[str, ...], str] = {}
    for fila in filas:
        clave = tuple(_texto(datos[fila].get(estrato)) for estrato in estratos)
        if not all(clave):
            continue
        if clave not in etiquetas:
            etiquetas[clave] = " · ".join(
                f"{estrato}={_mostrar(datos[fila].get(estrato))}" for estrato in estratos
            )

    for clave, etiqueta in etiquetas.items():
        if clave not in poblacion:
            salida.append(_h(
                "poblacion",
                f"La combinación {etiqueta} aparece en la encuesta pero no en la población: no se le "
                "puede dar un peso sin inventarlo.",
                "revisar",
            ))
    for clave in orden:
        if clave not in etiquetas:
            etiqueta = " · ".join(
                f"{estrato}={valor}" for estrato, valor in zip(estratos, visibles.get(clave, clave))
            )
            salida.append(_h(
                "poblacion",
                f"La combinación {etiqueta} está en la población pero no tiene ninguna respuesta "
                "en la encuesta.",
                "revisar",
            ))
    return salida


# --- f) respuestas en línea: muchas escalas con el mismo número -----------------------------------------


def _revisar_en_linea(columnas: list[dict], datos: dict[int, dict[str, str]], filas: list[int]) -> list[dict]:
    likert = [c["columna"] for c in columnas if c["tipo"] == "likert"]
    salida = []
    for fila in filas:
        numeros = []
        for columna in likert:
            numero, estado = likert_a_numero(datos[fila].get(columna, ""))
            if estado == "valor":
                numeros.append(numero)
        if len(numeros) >= 3 and len(set(numeros)) == 1:
            salida.append(_h(
                "en_linea",
                f"La fila {fila} responde {len(numeros)} preguntas de escala con el mismo valor "
                f"({numeros[0]}): parece una respuesta en línea.",
                "marcar",
                fila=fila,
            ))
    return salida


# --- g) coherencia: reglas del dueño que una fila rompe -------------------------------------------------


def _revisar_coherencia(columnas, datos, filas, reglas) -> list[dict]:
    reglas = list(reglas or ())
    if not reglas:
        return []
    existentes = {c["columna"] for c in columnas} | {
        col for valores in datos.values() for col in valores
    }
    salida = []
    for i, regla in enumerate(reglas, 1):
        si = regla.get("si") or {}
        columna = si.get("columna")
        vacias = list(regla.get("entonces_vacias") or [])
        nombre = _mostrar(regla.get("nombre")) or f"regla {i}"
        faltan = [c for c in [columna, *vacias] if c and c not in existentes]
        if columna is None or not vacias:
            raise ValueError(f"La regla «{nombre}» necesita «si.columna» y «entonces_vacias».")
        if faltan:
            raise ValueError(
                f"La regla «{nombre}» usa columnas que no existen: {', '.join(sorted(set(faltan)))}."
            )
        esperado = _texto(si.get("valor"))
        for fila in filas:
            if _texto(datos[fila].get(columna)) != esperado:
                continue
            rompen = [c for c in vacias if not _vacio(datos[fila].get(c))]
            if rompen:
                salida.append(_h(
                    "coherencia",
                    f"La regla «{nombre}» no se cumple: si «{columna}» es «{_mostrar(si.get('valor'))}», "
                    f"«{'», «'.join(rompen)}» debería quedar vacía.",
                    "excluir",
                    fila=fila,
                    columna=columna,
                ))
    return salida


# --- la validación completa ----------------------------------------------------------------------------


def validar(con, fuente_id: str, poblacion_csv=None, estratos=None, reglas=None) -> dict:
    """Corre las 7 revisiones y deja los hallazgos en `validacion`, en una versión nueva.

    Deja la fuente en estado «validada» y borra revisión y aprobación anteriores: una validación nueva
    obliga a que Claude revise y el dueño apruebe otra vez. Devuelve versión, total de hallazgos,
    cuántos por revisión y cuántas filas quedaron afectadas.
    """
    datos = _tabla(con, fuente_id)
    filas = sorted(datos)
    columnas = _columnas(con, fuente_id, datos)

    hallazgos: list[dict] = []
    hallazgos += _revisar_roles(columnas)
    hallazgos += _revisar_escala(columnas, datos)
    hallazgos += _revisar_vacios(columnas, datos, filas)
    hallazgos += _revisar_duplicados(columnas, datos, filas)
    if poblacion_csv and estratos:
        hallazgos += _revisar_poblacion(datos, filas, list(estratos), poblacion_csv)
    hallazgos += _revisar_en_linea(columnas, datos, filas)
    hallazgos += _revisar_coherencia(columnas, datos, filas, reglas)

    version = con.execute(
        "SELECT coalesce(max(version), 0) FROM validacion WHERE fuente_id = ?", [fuente_id]
    ).fetchone()[0] + 1
    ahora = datetime.now()

    con.execute("BEGIN TRANSACTION")
    try:
        for numero, hallazgo in enumerate(hallazgos, 1):
            con.execute(
                "INSERT INTO validacion (fuente_id, version, hallazgo, revision, fila, columna, detalle, "
                "propuesta) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    fuente_id, version, numero, hallazgo["revision"], hallazgo["fila"],
                    hallazgo["columna"], hallazgo["detalle"], hallazgo["propuesta"],
                ],
            )
        con.execute("DELETE FROM verificacion WHERE fuente_id = ?", [fuente_id])
        con.execute(
            "INSERT INTO verificacion (fuente_id, estado, version, validado) "
            "VALUES (?, 'validada', ?, ?)",
            [fuente_id, version, ahora],
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise

    por_revision = {revision: 0 for revision in REVISIONES}
    for hallazgo in hallazgos:
        por_revision[hallazgo["revision"]] += 1
    filas_afectadas = len({h["fila"] for h in hallazgos if h["fila"] is not None})
    return {
        "version": version,
        "hallazgos": len(hallazgos),
        "por_revision": por_revision,
        "filas_afectadas": filas_afectadas,
    }


def informe_md(con, fuente_id: str, version=None) -> str:
    """El informe de la validación en palabras, para que Claude y el dueño lo lean."""
    if version is None:
        version = con.execute(
            "SELECT max(version) FROM validacion WHERE fuente_id = ?", [fuente_id]
        ).fetchone()[0]
    if version is None:
        raise ValueError(
            f"La fuente «{fuente_id}» no tiene validaciones todavía: primero hay que validarla."
        )
    version = int(version)
    filas = con.execute(
        "SELECT hallazgo, revision, fila, columna, detalle, propuesta FROM validacion "
        "WHERE fuente_id = ? AND version = ? ORDER BY hallazgo",
        [fuente_id, version],
    ).fetchall()

    por_revision: dict[str, list] = {revision: [] for revision in REVISIONES}
    for _, revision, fila, columna, detalle, propuesta in filas:
        por_revision.setdefault(revision, []).append((fila, columna, detalle, propuesta))
    afectadas = len({fila for _, _, fila, _, _, _ in filas if fila is not None})

    lineas = [
        f"# Validación de la fuente «{fuente_id}» — versión {version}",
        "",
        f"Se encontraron {len(filas)} hallazgos que tocan {afectadas} filas. "
        "Nada se borra: lo que se excluya queda marcado con su motivo.",
    ]
    for revision in REVISIONES:
        items = por_revision.get(revision, [])
        lineas.append("")
        lineas.append(f"## {_TITULOS.get(revision, revision)} — {len(items)}")
        if not items:
            lineas.append("")
            lineas.append("sin hallazgos")
            continue
        for fila, columna, detalle, propuesta in items[:5]:
            donde = []
            if fila is not None:
                donde.append(f"fila {fila}")
            if columna:
                donde.append(f"columna «{columna}»")
            prefijo = f"{', '.join(donde)}: " if donde else ""
            lineas.append(f"- {prefijo}{detalle} (propuesta: {propuesta})")
        if len(items) > 5:
            lineas.append(f"- … y {len(items) - 5} hallazgo(s) más.")
    lineas += ["", "---", "Siguiente paso: una IA revisa y propone; la persona aprueba en el panel."]
    return "\n".join(lineas)


# --- estados: cargada → validada → revisada → verificada ------------------------------------------------


def estado(con, fuente_id: str) -> dict:
    """El estado de la fuente y los campos de `verificacion` (sin fila = «cargada»)."""
    cursor = con.execute(
        "SELECT fuente_id, estado, version, validado, revisado_por, revision_nota, revisado, "
        "aprobado_por, aprobado FROM verificacion WHERE fuente_id = ?",
        [fuente_id],
    )
    fila = cursor.fetchone()
    if fila is None:
        return {"estado": "cargada"}
    claves = [columna[0] for columna in cursor.description]
    return dict(zip(claves, fila))


def revisar(con, fuente_id: str, por, nota) -> dict:
    """Claude deja su revisión escrita; exige que la fuente esté «validada»."""
    por = _mostrar(por)
    nota = str(nota or "").strip()
    if not nota:
        raise ValueError(
            "La revisión de Claude necesita una nota escrita: qué propone y por qué. La nota está vacía."
        )
    if not por:
        raise ValueError("Falta quién revisa (por): la revisión necesita un nombre.")
    datos = estado(con, fuente_id)
    actual = datos.get("estado", "cargada")
    if actual != "validada":
        raise ValueError(
            f"La fuente «{fuente_id}» está «{actual}»: {_QUE_FALTA.get(actual, 'falta completar la verificación')}. "
            "No se puede revisar todavía."
        )
    con.execute(
        "UPDATE verificacion SET estado = 'revisada', revisado_por = ?, revision_nota = ?, revisado = ? "
        "WHERE fuente_id = ?",
        [por, nota, datetime.now(), fuente_id],
    )
    return {"estado": "revisada", "version": datos.get("version"), "revisado_por": por}


def aprobar(con, fuente_id: str, por, excluir=()) -> dict:
    """El dueño aprueba (otra persona que quien revisó); las filas de `excluir` quedan marcadas."""
    por = _mostrar(por)
    if isinstance(excluir, int):
        excluir = (excluir,)
    if not por:
        raise ValueError("Falta quién aprueba (por): la aprobación necesita un nombre.")
    datos = estado(con, fuente_id)
    actual = datos.get("estado", "cargada")
    if actual != "revisada":
        motivos = {
            "cargada": "falta validar la fuente",
            "validada": "falta la revisión escrita de Claude",
            "verificada": "ya está verificada",
        }
        motivo = motivos.get(actual, "falta la revisión escrita de Claude")
        raise ValueError(f"La fuente «{fuente_id}» está «{actual}»: {motivo}. No se puede aprobar.")
    if _texto(por) == _texto(datos.get("revisado_por")):
        raise ValueError(
            f"Quien aprueba debe ser otra persona: «{por}» ya revisó esta fuente. "
            "Otro nombre tiene que aprobar."
        )

    version = int(datos.get("version") or 0)
    pendientes = []
    for valor in excluir or ():
        fila = int(valor)
        primero = con.execute(
            "SELECT revision, detalle FROM validacion WHERE fuente_id = ? AND version = ? AND fila = ? "
            "ORDER BY hallazgo LIMIT 1",
            [fuente_id, version, fila],
        ).fetchone()
        if primero is None:
            raise ValueError(
                f"La fila {fila} no tiene ningún hallazgo en la versión {version}: no se puede excluir."
            )
        pendientes.append((fila, f"{primero[0]}: {primero[1]}"))

    # La aprobación vigente es la única que manda: las exclusiones de una aprobación anterior (otra versión) se
    # quitan. Las celdas nunca se tocan; el historial de hallazgos sigue en `validacion`.
    con.execute("DELETE FROM exclusiones WHERE fuente_id = ? AND version <> ?", [fuente_id, version])
    for fila, motivo in pendientes:
        con.execute(
            "INSERT OR REPLACE INTO exclusiones (fuente_id, fila, motivo, version) VALUES (?, ?, ?, ?)",
            [fuente_id, fila, motivo, version],
        )
    con.execute(
        "UPDATE verificacion SET estado = 'verificada', aprobado_por = ?, aprobado = ? WHERE fuente_id = ?",
        [por, datetime.now(), fuente_id],
    )
    return {"estado": "verificada", "excluidas": [fila for fila, _ in pendientes]}


def exigir_verificada(con, fuente_id: str, aun_asi=False) -> str:
    """Devuelve "" si la fuente está verificada; si no, avisa (aun_asi) o falla (sin aun_asi)."""
    actual = estado(con, fuente_id).get("estado", "cargada")
    if actual == "verificada":
        return ""
    base = (
        f"La fuente «{fuente_id}» no está verificada (estado «{actual}»): "
        f"{_QUE_FALTA.get(actual, 'falta completar la verificación')}."
    )
    if aun_asi:
        return f"se usa sin verificar: {base}"
    raise ValueError(f"{base} Para usarla así hace falta el permiso de la persona (aun_asi=True).")


def filas_excluidas(con, fuente_id: str) -> set[int]:
    """Las filas excluidas de las cifras (siguen en `celdas`; solo están marcadas)."""
    filas = con.execute(
        "SELECT fila FROM exclusiones WHERE fuente_id = ?", [fuente_id]
    ).fetchall()
    return {int(fila) for (fila,) in filas}
