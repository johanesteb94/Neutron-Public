"""Las acciones del centro de analítica que tocan la verificación y las preguntas de relación.

Este módulo es el que llama la herramienta MCP `analitica`; aquí vive la lógica y el servidor solo lo
invoca. Todo devuelve texto en palabras para que lo lea una persona, y las cifras salen de
`puente/analitica/relaciones.py`, nunca de un modelo.

El flujo de confianza es cargada → validada → revisada → verificada: `validar_fuente` deja el informe,
`revisar_fuente` guarda la revisión escrita de una IA y `aprobar_fuente` espera la decisión de una
PERSONA en el panel de Neutron (pestaña «Por aprobar»). Ninguna IA puede aprobar en nombre de la
persona: `validar.aprobar` rechaza que quien aprueba sea quien revisó.
"""

from __future__ import annotations

import json
from pathlib import Path

import puente.analitica as an
from puente.analitica import relaciones as rel
from puente.analitica import validar as val

# Las cinco preguntas que responde `relacionar`, en palabras.
PREGUNTAS = ("depende", "juntas", "grupos", "cuanto", "tema")

_QUE_FALTA = {
    "cargada": "falta validar la fuente (accion=validar)",
    "validada": "falta la revisión escrita de una IA (accion=revisar, nota=…)",
    "revisada": "ya está revisada: falta que la persona apruebe (accion=aprobar)",
    "verificada": "ya está verificada",
}


# ---------------------------------------------------------------------------
# Formato de cifras
# ---------------------------------------------------------------------------


def _num(valor) -> str:
    """Un número con 2 decimales y coma decimal (formato colombiano)."""
    return f"{float(valor):.2f}".replace(".", ",")


def _p(valor) -> str | None:
    """Un valor p con 4 decimales; bajo 0,0001 se escribe «< 0,0001»."""
    if valor is None:
        return None
    numero = float(valor)
    if numero < 0.0001:
        return "< 0,0001"
    return f"{numero:.4f}".replace(".", ",")


# ---------------------------------------------------------------------------
# a) Validar: el informe de las 7 revisiones
# ---------------------------------------------------------------------------


def validar_fuente(con, carpeta, fuente_id: str, poblacion: str = "", estratos: str = "") -> str:
    """Corre `val.validar`, escribe el informe en Markdown y devuelve el resumen en palabras."""
    lista_estratos = [e.strip() for e in str(estratos or "").split(",") if e.strip()]
    resultado = val.validar(
        con,
        fuente_id,
        poblacion_csv=poblacion or None,
        estratos=lista_estratos or None,
    )
    informe = Path(carpeta) / an.CARPETA / "validacion" / f"{fuente_id}.md"
    informe.parent.mkdir(parents=True, exist_ok=True)
    informe.write_text(val.informe_md(con, fuente_id), encoding="utf-8")

    lineas = [
        f"Validación de «{fuente_id}»: versión {resultado['version']} · "
        f"{resultado['hallazgos']} hallazgo(s) · {resultado['filas_afectadas']} fila(s) afectada(s)."
    ]
    con_hallazgos = [(rev, n) for rev, n in resultado["por_revision"].items() if n > 0]
    if con_hallazgos:
        lineas += [f"- {rev}: {n}" for rev, n in con_hallazgos]
    else:
        lineas.append("Hallazgos por revisión: sin hallazgos.")
    lineas.append(f"Informe: {informe}")
    lineas.append(
        "Siguiente: una IA lo revisa por escrito (accion=revisar, nota=…) y la persona lo aprueba "
        "(accion=aprobar)."
    )
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# b) Revisar: la revisión escrita de una IA
# ---------------------------------------------------------------------------


def revisar_fuente(con, fuente_id: str, quien: str, nota: str) -> str:
    """Guarda la revisión escrita de una IA; exige que la fuente esté «validada»."""
    resultado = val.revisar(con, fuente_id, por=quien, nota=nota)
    return (
        f"Revisión de «{resultado['revisado_por']}» guardada (versión {resultado['version']}). "
        "Falta que la persona apruebe: accion=aprobar."
    )


# ---------------------------------------------------------------------------
# c) Aprobar: lo decide una PERSONA en el panel
# ---------------------------------------------------------------------------


def aprobar_fuente(
    con,
    carpeta,
    fuente_id: str,
    persona: str,
    excluir: str = "",
    pedir=None,
    consultar=None,
) -> str:
    """Pide la aprobación en el panel y, cuando la persona decide, aprueba (o no).

    `pedir(titulo, detalle, opciones)` devuelve el número de la aprobación y
    `consultar(aid)` devuelve su estado. Se inyectan para poder probar sin panel.
    """
    filas: list[int] = []
    for trozo in str(excluir or "").replace(";", ",").split(","):
        trozo = trozo.strip()
        if not trozo:
            continue
        try:
            filas.append(int(trozo))
        except ValueError:
            raise ValueError(
                f"Las filas a excluir deben ser números separados por coma; «{trozo}» no lo es."
            ) from None

    estado = val.estado(con, fuente_id)
    actual = estado.get("estado", "cargada")
    if actual != "revisada":
        falta = _QUE_FALTA.get(actual, "falta completar la verificación")
        return f"No se puede aprobar «{fuente_id}»: está «{actual}» y {falta}. No pedí aprobación."

    version = int(estado.get("version") or 0)
    ruta = Path(carpeta) / an.CARPETA / "validacion" / f"{fuente_id}.aprobacion.json"
    espera = None
    if ruta.is_file():
        try:
            espera = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            espera = None

    if not espera or int(espera.get("version") or 0) != version:
        if pedir is None:
            raise ValueError("Falta la función que pide la aprobación (pedir): no puedo pedirla.")
        detalle = "\n".join(
            [
                f"Fuente «{fuente_id}», versión {version}.",
                f"Revisó: {estado.get('revisado_por') or '—'}.",
                f"Nota de la revisión: {estado.get('revision_nota') or '—'}",
                f"Filas a excluir: {', '.join(str(f) for f in filas) if filas else 'ninguna'}.",
            ]
        )
        aid = int(pedir(f"Aprobar los datos de «{fuente_id}»", detalle, ["Aprobar", "No aprobar"]))
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(
            json.dumps(
                {"aprobacion_id": aid, "version": version, "excluir": filas},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        return (
            f"Pedí tu aprobación (n.º {aid}) en el panel de Neutron, pestaña «Por aprobar». "
            "Cuando decidas, vuelve a llamar accion=aprobar."
        )

    if consultar is None:
        raise ValueError("Falta la función que consulta la aprobación (consultar).")
    aid = int(espera.get("aprobacion_id") or 0)
    aprobacion = consultar(aid)
    if aprobacion is None or aprobacion.get("estado") == "pendiente":
        return f"La aprobación {aid} sigue pendiente en el panel."

    if aprobacion.get("decision") == "Aprobar":
        excluidas = [int(f) for f in espera.get("excluir") or []]
        resultado = val.aprobar(con, fuente_id, por=persona, excluir=excluidas)
        ruta.unlink(missing_ok=True)
        return (
            f"Datos verificados: aprobó «{persona}»; "
            f"{len(resultado['excluidas'])} fila(s) excluida(s)."
        )

    ruta.unlink(missing_ok=True)
    return "No se aprobó: la fuente sigue «revisada». Corrige y valida de nuevo."


# ---------------------------------------------------------------------------
# d) Relacionar: las cinco preguntas, con el resultado en palabras
# ---------------------------------------------------------------------------


def relacionar(
    con,
    fuente_id: str,
    pregunta: str,
    x: str = "",
    y: str = "",
    tema: str = "",
    aun_asi: bool = False,
) -> str:
    """Responde una de las cinco preguntas de `relaciones` y la devuelve en palabras."""
    nombre = str(pregunta or "").strip().lower()
    x = str(x or "").strip()
    y = str(y or "").strip()
    tema = str(tema or "").strip()

    if nombre not in PREGUNTAS:
        raise ValueError(
            f"Pregunta «{nombre or 'vacía'}» desconocida: usa «depende», «juntas», «grupos», "
            "«cuanto» o «tema»."
        )

    if nombre in ("depende", "juntas"):
        if not x or not y:
            raise ValueError(
                f"Para «{nombre}» hacen falta x e y: las dos columnas de la fuente."
            )
        if nombre == "depende":
            resultado = rel.depende(con, fuente_id, x, y, aun_asi=aun_asi)
        else:
            resultado = rel.se_mueven_juntas(con, fuente_id, x, y, aun_asi=aun_asi)
    elif nombre == "grupos":
        if not x or not y:
            raise ValueError("Para «grupos» hacen falta x (la medida) e y (el grupo).")
        resultado = rel.comparar_grupos(con, fuente_id, x, y, aun_asi=aun_asi)
    elif nombre == "cuanto":
        if not x:
            raise ValueError("Para «cuanto» hace falta x: la columna que se quiere medir.")
        resultado = rel.cuanto(con, fuente_id, x, aun_asi=aun_asi)
    else:  # tema
        if not x or not y or not tema:
            raise ValueError(
                "Para «tema» hacen falta x (la pregunta abierta), tema (la categoría) e y (la medida)."
            )
        resultado = rel.por_tema(con, fuente_id, x, tema, y, aun_asi=aun_asi)

    return texto_resultado(resultado)


def texto_resultado(res: dict) -> str:
    """La plantilla en palabras de un resultado de `relaciones`, sin inventar nada que no esté."""
    pregunta = str(res.get("pregunta") or "").strip() or "Resultado"
    variables = [str(v) for v in res.get("variables") or [] if v]
    lineas = [pregunta + (f" — variables: {', '.join(variables)}" if variables else "")]
    lineas.append(
        f"n = {int(res.get('n') or 0)} (no aplica {int(res.get('no_aplica') or 0)}, "
        f"no responde {int(res.get('no_responde') or 0)}, "
        f"fuera de escala {int(res.get('desconocido') or 0)}, "
        f"excluidas {int(res.get('excluidas') or 0)})"
    )

    if res.get("alcanza"):
        if res.get("prueba"):
            linea = f"Prueba: {res['prueba']}"
            if res.get("estadistico") is not None:
                linea += f" (estadístico = {_num(res['estadistico'])})"
            lineas.append(linea)
        p = _p(res.get("p"))
        if p is not None:
            lineas.append(f"p = {p}")
        efecto = res.get("efecto") or {}
        partes = []
        if efecto.get("medida") and efecto.get("valor") is not None:
            partes.append(f"{efecto['medida']} = {_num(efecto['valor'])}")
        if efecto.get("inferior") is not None and efecto.get("superior") is not None:
            partes.append(f"[{_num(efecto['inferior'])}; {_num(efecto['superior'])}]")
        if efecto.get("palabra"):
            partes.append(f"({efecto['palabra']})")
        if partes:
            lineas.append("Efecto: " + " ".join(partes))
    else:
        lineas.append("No alcanza para concluir.")

    detalle = res.get("detalle") or {}
    for categoria, datos in (detalle.get("categorias") or {}).items():
        datos = datos or {}
        if datos.get("proporcion") is None:
            continue
        linea = f"- {categoria}: {_num(float(datos['proporcion']) * 100)} %"
        if datos.get("inferior") is not None and datos.get("superior") is not None:
            linea += (
                f" (intervalo {_num(float(datos['inferior']) * 100)} % a "
                f"{_num(float(datos['superior']) * 100)} %)"
            )
        if datos.get("n") is not None:
            linea += f"; n = {int(datos['n'])}"
        lineas.append(linea)

    if detalle.get("media") is not None:
        linea = f"Media: {_num(detalle['media'])}"
        if detalle.get("inferior") is not None and detalle.get("superior") is not None:
            linea += f" [{_num(detalle['inferior'])}; {_num(detalle['superior'])}]"
        lineas.append(linea)

    if detalle.get("primero") and detalle.get("segundo"):
        lineas.append(
            f"El efecto compara «{detalle['primero']}» contra «{detalle['segundo']}» "
            "(probabilidad de que una respuesta del primero sea mayor que una del segundo)."
        )
    for clave, nombre in (("mencionan", "Mencionan el tema"), ("no_mencionan", "No lo mencionan")):
        datos = detalle.get(clave)
        if isinstance(datos, dict):
            linea = f"- {nombre}: n = {int(datos.get('n') or 0)}"
            if datos.get("mediana") is not None:
                linea += f", mediana = {_num(datos['mediana'])}"
            lineas.append(linea)
    for grupo, datos in (detalle.get("grupos") or {}).items():
        datos = datos or {}
        linea = f"- {grupo}: n = {int(datos.get('n') or 0)}"
        if datos.get("mediana") is not None:
            linea += f", mediana = {_num(datos['mediana'])}"
        lineas.append(linea)

    for par in detalle.get("pares") or []:
        ajustado = par.get("p_holm")
        if ajustado is not None:
            lineas.append(
                f"- {par.get('a', '?')} vs {par.get('b', '?')}: p ajustado (Holm) = {_p(ajustado)}"
            )
        elif par.get("p") is not None:
            lineas.append(f"- {par.get('a', '?')} vs {par.get('b', '?')}: p = {_p(par['p'])}")

    avisos = [str(a) for a in res.get("avisos") or [] if a]
    lineas.append("Avisos:" if avisos else "Avisos: ninguno.")
    lineas += [f"- {aviso}" for aviso in avisos]
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# e) Una sola entrada para el MCP y la CLI (2026-12-15)
# ---------------------------------------------------------------------------

ACCIONES = ("estado", "cargar", "anonimizar", "codificar", "muestra", "revision", "ponderar", "validar",
            "revisar", "aprobar", "relacionar", "resumen", "exportar")


def carpeta_proyecto(proyecto: str) -> Path:
    """La carpeta de un proyecto de analítica: su nombre registrado o una ruta."""
    from puente.privacidad import proyectos as _proyectos
    registrado = _proyectos().get(proyecto) or {}
    carpeta = Path(registrado.get("ruta_abs") or registrado.get("ruta") or proyecto)
    if not carpeta.is_dir():
        raise ValueError(f"No encuentro la carpeta del proyecto «{proyecto}» (nombre registrado o ruta).")
    return carpeta


def estado_fuentes(con) -> list[dict]:
    """Cada fuente con su avance: filas, periodo, codificadas, con peso, anonimizadas y etapa de verificación."""
    filas = con.execute(
        "SELECT f.fuente_id, f.filas, f.periodo, "
        "(SELECT count(*) FROM codificacion c WHERE c.fuente_id = f.fuente_id), "
        "(SELECT count(*) FROM pesos p WHERE p.fuente_id = f.fuente_id), "
        "(SELECT count(*) FROM celdas x WHERE x.fuente_id = f.fuente_id AND x.anonimizado) "
        "FROM fuentes f ORDER BY f.cargado").fetchall()
    salida = []
    for fid, n, periodo, cod, peso, anon in filas:
        etapa = val.estado(con, fid).get("estado", "cargada")
        salida.append({"fuente": fid, "filas": n, "periodo": periodo or "", "codificadas": cod, "con_peso": peso,
                       "anonimizadas": anon, "etapa": etapa, "siguiente": _QUE_FALTA.get(etapa, "")})
    return salida


def ejecutar(con, carpeta, accion: str, *, fuente_id: str = "", archivo: str = "", fuente: str = "",
             columna: str = "", periodo: str = "", libro: str = "", estratos: str = "", nombres: str = "",
             n: int = 200, tope: int = 0, modelo: str = "", muestra: str = "", x: str = "", y: str = "",
             tema: str = "", pregunta: str = "", nota: str = "", excluir: str = "", aun_asi: bool = False,
             quien: str = "", persona: str = "", boveda=None, pedir=None, consultar=None) -> str:
    """Corre una acción y la devuelve en palabras. La llaman la herramienta MCP `analitica` y la CLI
    (`neutron analitica`): las reglas viven aquí una sola vez. `boveda` es la carpeta de seudónimos (fuera del
    proyecto); `pedir`/`consultar`, la aprobación por el panel."""
    carpeta = Path(carpeta)
    fid = fuente_id
    if accion == "estado":
        base = an.ruta_base(carpeta)
        filas = estado_fuentes(con)
        if not filas:
            return f"Base analítica en {base}: sin fuentes. Empieza con accion=«cargar»."
        return f"Base analítica en {base}:\n" + "\n".join(
            f"- {f['fuente']}: {f['filas']} filas · periodo {f['periodo'] or '—'} · {f['codificadas']} codificadas · "
            f"{f['con_peso']} con peso · {f['anonimizadas']} celdas anonimizadas · {f['etapa']}"
            for f in filas)
    if accion == "cargar":
        from puente.analitica import ingesta
        r = ingesta.cargar(con, archivo, fuente=fuente or None, periodo=periodo)
        return (f"Fuente «{r['fuente_id']}»: {r['estado']}, {r['filas']} filas, {r['columnas']} columnas.\n"
                + "\n".join(f"- {d['columna']}: {d['tipo']} / {d['rol']}" for d in r["diccionario"]))
    if accion == "anonimizar":
        from puente.analitica import anonimizar
        if boveda is None:
            raise ValueError("Falta la bóveda de seudónimos (fuera del proyecto): no anonimizo sin ella.")
        lista = ([v.strip() for v in Path(nombres).read_text(encoding="utf-8").splitlines() if v.strip()]
                 if nombres else [])
        almacen = Path(boveda) / f"{an.fuente_id(carpeta.name)}.sqlite"
        almacen.parent.mkdir(parents=True, exist_ok=True)
        c = anonimizar.anonimizar(con, fid, almacen, nombres=lista)
        escapes = anonimizar.muestra_escapes(con, fid, n=30)
        return (f"Anonimizado «{fid}»: {c or 'nada nuevo'}. Seudónimos en la bóveda ({almacen.name}).\n"
                f"{len(escapes)} respuesta(s) para que una persona revise si se escapó algo "
                "(anonimizar.muestra_escapes).")
    if accion == "codificar":
        from puente.analitica import codigos
        lib = codigos.cargar_libro(libro)
        r = codigos.codificar(con, fid, columna, lib, modelo=modelo or None, tope=tope or None)
        return (f"Codificadas {r['codificadas']} respuestas de «{columna}» con el libro {lib['nombre']} "
                f"v{lib['version']} en {r['segundos']:.0f} s: {r['por_categoria']} · citas comprobadas "
                f"{r['comprobadas']} · ambiguas {r['ambiguas']}. Falta la muestra revisada por personas.")
    if accion == "muestra":
        from puente.analitica import revision
        salida = carpeta / an.CARPETA / "muestras" / f"{fid}_{an.fuente_id(columna)}.csv"
        salida.parent.mkdir(parents=True, exist_ok=True)
        r = revision.preparar_muestra(con, fid, columna, salida, n=n)
        return (f"Muestra «{r['muestra']}» de {r['filas']} respuestas, A CIEGAS (sin la categoría del modelo): "
                f"{r['archivo']}. Dos personas llenan sus columnas con los id del libro; luego accion=«revision».")
    if accion == "revision":
        from puente.analitica import codigos, revision
        lib = codigos.cargar_libro(libro)
        validas = [c["id"] for c in lib["categorias"]] + [an.OTRO, an.AMBIGUO]
        cargadas = revision.cargar_revision(con, muestra, archivo, validas)
        fila = con.execute("SELECT fuente_id, columna FROM revision WHERE muestra = ? LIMIT 1", [muestra]).fetchone()
        met = revision.metricas(con, muestra, fila[0], fila[1])
        informe = carpeta / an.CARPETA / "muestras" / f"{muestra}_informe.md"
        informe.write_text(revision.informe_md(met), encoding="utf-8")
        return (f"{cargadas} filas cargadas. Kappa {met['kappa']:.2f} ({met['tipo_kappa']}), F1 macro del modelo "
                f"{met['f1_macro']:.2f}. {met['lectura']}\nInforme: {informe}")
    if accion == "ponderar":
        from puente.analitica import ponderar
        r = ponderar.ponderar(con, fid, [e.strip() for e in estratos.split(",") if e.strip()], archivo)
        return (f"{len(r['estratos'])} estratos con peso · tasa de respuesta {r['tasa_respuesta']} · sin "
                f"población: {r['sin_poblacion'] or 'ninguno'} · sin muestra: {r['sin_muestra'] or 'ninguno'}")
    if accion == "resumen":
        from puente.analitica import ponderar
        return json.dumps(ponderar.resumen(con, fid, columna), ensure_ascii=False, default=str)
    if accion == "validar":
        return validar_fuente(con, carpeta, fid, poblacion=archivo, estratos=estratos)
    if accion == "revisar":
        return revisar_fuente(con, fid, quien, nota)
    if accion == "aprobar":
        return aprobar_fuente(con, carpeta, fid, persona, excluir, pedir=pedir, consultar=consultar)
    if accion == "relacionar":
        return relacionar(con, fid, pregunta, x=x, y=y, tema=tema, aun_asi=aun_asi)
    if accion == "exportar":
        from puente.analitica import estrella
        aviso = val.exigir_verificada(con, fid, aun_asi=True)
        r = estrella.exportar(con, fid, carpeta / an.CARPETA / "powerbi" / fid)
        texto = (f"Modelo estrella en {carpeta / an.CARPETA / 'powerbi' / fid}: {r['tablas']}\n"
                 + "\n".join(f"aviso: {a}" for a in r.get("avisos", [])))
        return f"aviso: {aviso}\n{texto}" if aviso else texto
    return "accion: " + ", ".join(f"«{a}»" for a in ACCIONES) + "."
