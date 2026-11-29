"""Paquete de contexto por significado, usando solamente modelos locales."""

import hashlib
import json
import math
import re
import tempfile
import time
from pathlib import Path

from . import config, modelos, paquete

CACHE = config.DATOS / "vectores"
ENCABEZADO = "CONTEXTO DEL PEDIDO (buscado por significado con un modelo local; es una pista, confírmala)"


def _restante(vencimiento: float) -> float:
    restante = vencimiento - time.monotonic()
    if restante <= 0:
        raise TimeoutError("se agotó el tiempo de la búsqueda semántica")
    return restante


def _unidad(ruta: str, nombre: str, texto: str, simbolo: dict) -> dict:
    documento = f"title: {ruta} {nombre} | text: {texto}"
    resumen = simbolo.get("doc") or next((linea.strip() for linea in texto.splitlines() if linea.strip()), "")
    return {"ruta": ruta, "nombre": nombre, "texto": texto, "documento": documento,
            "resumen": resumen, "simbolo": simbolo}


def _unidades(repo: Path, archivos: list[str], indice: list[dict]) -> list[dict]:
    lineas_cache: dict[str, list[str] | None] = {}

    def lineas(ruta: str) -> list[str] | None:
        if ruta not in lineas_cache:
            try:
                lineas_cache[ruta] = (repo / ruta).read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeError, ValueError):
                lineas_cache[ruta] = None
        return lineas_cache[ruta]

    unidades = []
    for simbolo in indice:
        ruta = simbolo["ruta"]
        if ruta.startswith("tests/") or Path(ruta).name.startswith("test_"):
            continue
        fuente = lineas(ruta)
        if fuente is None:
            continue
        inicio = simbolo["linea"] - 1
        texto = "\n".join(fuente[inicio:inicio + 25])[:1800]
        unidades.append(_unidad(ruta, simbolo["nombre"], texto, simbolo))

    vistas = set()
    for ruta in archivos:
        ruta = ruta.replace("\\", "/")
        if ruta in vistas or not ruta.endswith(".html") or ruta == "puente/panel/index.html":
            continue
        vistas.add(ruta)
        fuente = lineas(ruta)
        if fuente is None:
            continue
        for inicio in range(0, len(fuente), 40):
            fin = min(inicio + 40, len(fuente))
            a, b = inicio + 1, fin
            nombre = f"líneas {a}-{b}"
            texto = "\n".join(fuente[inicio:fin])[:1800]
            simbolo = {"ruta": ruta, "linea": a, "nombre": f"trozo HTML ({nombre})",
                       "doc": "", "html": True}
            unidades.append(_unidad(ruta, nombre, texto, simbolo))
    return unidades


def _archivo_cache(modelo: str) -> Path:
    nombre = re.sub(r"[^A-Za-z0-9_.-]+", "_", modelo).strip(".") or "modelo"
    return CACHE / f"{nombre}.json"


def _leer_cache(ruta: Path) -> dict:
    """Una caché dañada se trata como vacía: se rehace en vez de dejar sin paquete todas las tareas."""
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _guardar_cache(ruta: Path, datos: dict) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=CACHE,
                                     prefix=ruta.name, suffix=".tmp", delete=False) as archivo:
        temporal = Path(archivo.name)
        json.dump(datos, archivo, ensure_ascii=False, separators=(",", ":"))
    try:
        temporal.replace(ruta)
    finally:
        if temporal.exists():
            temporal.unlink()


def _vectores_documentos(unidades: list[dict], vencimiento: float) -> list[list[float]]:
    modelo = config.CONFIG["ollama"]["modelo_vectores"]
    ruta_cache = _archivo_cache(modelo)
    guardados = _leer_cache(ruta_cache)
    claves = [hashlib.sha256(u["documento"].encode("utf-8")).hexdigest() for u in unidades]
    faltantes = {}
    for unidad, clave in zip(unidades, claves):
        if clave not in guardados:
            faltantes[clave] = unidad["documento"]
    if faltantes:
        claves_nuevas = list(faltantes)
        nuevos = modelos.ollama_vectores([faltantes[clave] for clave in claves_nuevas],
                                         modelo=modelo, tiempo_max=_restante(vencimiento))
        if len(nuevos) != len(claves_nuevas):
            raise ValueError("Ollama devolvió una cantidad incorrecta de vectores")
        for clave, vector in zip(claves_nuevas, nuevos):
            guardados[clave] = [round(float(valor), 5) for valor in vector]
        # Solo se guarda lo que usa esta copia: sin esto, cada edición deja vectores viejos y la caché
        # crece sin fin. Otra copia de trabajo rehace a lo sumo los archivos en que difiere.
        _guardar_cache(ruta_cache, {clave: guardados[clave] for clave in claves})
    return [[float(valor) for valor in guardados[clave]] for clave in claves]


def _coseno(a: list[float], b: list[float]) -> float:
    if len(a) != len(b):
        raise ValueError("los vectores tienen dimensiones distintas")
    norma_a = math.sqrt(sum(valor * valor for valor in a))
    norma_b = math.sqrt(sum(valor * valor for valor in b))
    if not norma_a or not norma_b:
        return 0.0
    return sum(x * y for x, y in zip(a, b)) / (norma_a * norma_b)


def _rankear(pedido: str, unidades: list[dict], n: int, vencimiento: float) -> list[dict]:
    if not unidades or n <= 0:
        return []
    modelo = config.CONFIG["ollama"]["modelo_vectores"]
    consulta = f"task: code retrieval | query: {pedido}"
    respuesta = modelos.ollama_vectores([consulta], modelo=modelo, tiempo_max=_restante(vencimiento))
    if len(respuesta) != 1:
        raise ValueError("Ollama no devolvió el vector de la consulta")
    vector_consulta = [float(valor) for valor in respuesta[0]]
    vectores = _vectores_documentos(unidades, vencimiento)
    # Híbrido: un poco por cada palabra del pedido que está en el texto. Solo con vectores, «el botón de la
    # pestaña Tablero» caía en trozos de otro HTML con botones; con 0,02 y 0,04 por palabra fue 6/8 contra
    # 5/8 en los 8 pedidos vagos de la medición (2026-11-03).
    peso = config.CONFIG["ollama"].get("peso_palabras", 0.03)
    palabras = paquete._palabras(pedido) - paquete.IGNORADAS
    encontrados = []
    for unidad, vector in zip(unidades, vectores):
        presentes = palabras & paquete._palabras(f'{unidad["ruta"]} {unidad["nombre"]} {unidad["texto"]}')
        encontrados.append(dict(unidad, coseno=_coseno(vector_consulta, vector) + peso * len(presentes)))
    encontrados.sort(key=lambda unidad: -unidad["coseno"])
    return encontrados[:n]


def _buscar(repo: Path, pedido: str, archivos: list[str], n: int,
            vencimiento: float) -> tuple[list[dict], list[dict]]:
    indice = paquete._indice(repo, archivos)
    unidades = _unidades(repo, archivos, indice)
    return _rankear(pedido, unidades, n, vencimiento), indice


def candidatos(repo: Path, pedido: str, archivos: list[str], n: int = 20,
               tiempo_max: float = 120) -> list[dict]:
    """Devuelve los fragmentos más cercanos al pedido por similitud de coseno."""
    encontrados, _ = _buscar(repo, pedido, archivos, n, time.monotonic() + tiempo_max)
    return encontrados


def _numero_elegido(valor, candidatos: list[dict]) -> int | None:
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int):
        numero = valor
    elif isinstance(valor, str) and valor.strip().isdigit():
        numero = int(valor.strip())
    else:
        return None
    return numero - 1 if 1 <= numero <= len(candidatos) else None


def _indice_elegido(valor, candidatos: list[dict]) -> int | None:
    numero = _numero_elegido(valor, candidatos)
    if numero is not None or not isinstance(valor, str):
        return numero
    texto = valor.strip().partition(" — ")[0].strip()
    for i, candidato in enumerate(candidatos):
        if texto == f'{candidato["ruta"]}:{candidato["nombre"]}':
            return i
    for i, candidato in enumerate(candidatos):
        if texto == candidato["ruta"]:
            return i
    return None


def elegir(pedido: str, candidatos: list[dict], tiempo_max: float = 120) -> list[dict]:
    """Pide al lector tres candidatos; ante cualquier fallo conserva el ranking."""
    if not candidatos:
        return []
    vencimiento = time.monotonic() + tiempo_max
    lista = "\n".join(f'{i}. {c["ruta"]}:{c["nombre"]} — {c["resumen"]}'
                      for i, c in enumerate(candidatos, 1))
    prompt = ("Elige los 3 fragmentos que más conviene leer para atender el pedido. "
              "Usa solo elementos de la lista y responde únicamente con "
              '{"elegidos": [n1, n2, n3]}.\n\n'
              f"Pedido: {pedido}\n\nCandidatos:\n{lista}")
    try:
        respuesta = modelos.ollama_chat(
            prompt, modelo=config.CONFIG["ollama"]["modelo_lector"], pensar=False,
            formato_json=True, tiempo_max=_restante(vencimiento))
        datos = json.loads(respuesta)
        valores = datos["elegidos"]
        if not isinstance(valores, list):
            raise ValueError("elegidos no es una lista")
        indices = []
        for valor in valores:
            i = _indice_elegido(valor, candidatos)
            if i is not None and i not in indices:
                indices.append(i)
            if len(indices) == 3:
                break
        return [candidatos[i] for i in indices] if indices else candidatos[:3]
    except Exception:
        return candidatos[:3]


def para_pedido(repo: Path, pedido: str, archivos: list[str], tope_caracteres: int = 5500,
                tiempo_max: float = 120) -> str:
    """Arma el paquete semántico y nunca deja que un fallo local rompa la tarea."""
    vencimiento = time.monotonic() + tiempo_max
    try:
        encontrados, indice = _buscar(repo, pedido, archivos, 20, vencimiento)
        if not encontrados:
            return ""
        elegidos = elegir(pedido, encontrados, tiempo_max=_restante(vencimiento))
        if not elegidos:
            return ""
        paquete._enlazar(indice)
        return paquete._formatear([c["simbolo"] for c in elegidos], indice, tope_caracteres, ENCABEZADO)
    except Exception:
        return ""
