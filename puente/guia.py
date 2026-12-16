"""Guía alfabética de archivos y símbolos, completada por un modelo local."""

import hashlib
import json
import subprocess
import time
import unicodedata
from pathlib import Path

import httpx

from puente import aislamiento, config, directorio, modelos, paquete, semantica


CACHE = config.DATOS / "guia"
CONFIG = config.CONFIG
_EXTENSIONES_SIMBOLOS = {".py", ".js", ".ts", ".jsx", ".tsx", ".mjs", ".ps1", ".html"}


def _normalizar(texto):
    sin_tildes = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in sin_tildes if not unicodedata.combining(c)).casefold()


def _corto(entrada):
    nombre = entrada["nombre"]
    return nombre.rsplit(".", 1)[-1] if ":" in entrada["donde"] else nombre


def _clave(entrada):
    return _normalizar(_corto(entrada)), _normalizar(entrada["donde"])


def _linea(valor):
    if not isinstance(valor, str):
        return ""
    return " ".join(valor.split())[: directorio.MAX_PROPOSITO].strip()


def _leer_cache():
    try:
        datos = json.loads((CACHE / "lineas.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return datos if isinstance(datos, dict) else {}


def _guardar_cache(cache):
    CACHE.mkdir(parents=True, exist_ok=True)
    temporal = CACHE / "lineas.tmp"
    temporal.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")
    temporal.replace(CACHE / "lineas.json")


def _con_simbolos(ruta):
    archivo = Path(ruta)
    if archivo.suffix.lower() not in _EXTENSIONES_SIMBOLOS:
        return False
    if "tests" in {parte.casefold() for parte in archivo.parts}:
        return False
    return not (archivo.suffix.lower() == ".py" and archivo.name.casefold().startswith("test_"))


def _comparable(texto):
    return "".join(c for c in _normalizar(texto) if c.isalnum())


def _linea_modelo(valor, entrada):
    linea = _linea(valor)
    comparable = _comparable(linea)
    if not comparable:
        return ""
    donde = entrada["donde"]
    ruta = donde.rsplit(":", 1)[0] if ":" in donde else donde
    repetidos = {_comparable(entrada["nombre"]), _comparable(ruta), _comparable(donde)}
    return "" if comparable in repetidos else linea


def _codigo(texto, ruta, lote):
    lineas = texto.splitlines()
    partes = ["\n".join(lineas[:40])]
    for entrada in lote:
        nombre = entrada["nombre"]
        numero = int(entrada["donde"].rsplit(":", 1)[1])
        fragmento = "\n".join(lineas[max(0, numero - 1):numero + 14])
        partes.append(f"# {nombre} (línea {numero})\n{fragmento}")
    return directorio._sin_secretos("\n\n".join(partes), ruta)[:12000]


def _prompt(texto, ruta, falta_archivo, lote):
    nombres = [entrada["nombre"] for entrada in lote]
    codigo = _codigo(texto, ruta, lote)
    return (
        "Describe en español, sin inventar, el archivo si se pide y solo los símbolos pedidos. "
        "Responde únicamente JSON con esta forma: "
        '{"archivo": "una línea", "simbolos": {"nombre": "una línea"}}. '
        "Cada descripción debe tener como máximo 15 palabras.\n"
        f"Ruta: {ruta}\n"
        f"Falta describir el archivo: {'sí' if falta_archivo else 'no'}\n"
        f"Nombres sin descripción: {json.dumps(nombres, ensure_ascii=False)}\n"
        f"Código:\n{codigo}"
    )


def _prompt_plantilla(texto, ruta, pedir_archivo, lote):
    plantilla = {"archivo": ""} if pedir_archivo else {}
    plantilla["simbolos"] = {entrada["nombre"]: "" for entrada in lote}
    codigo = _codigo(texto, ruta, lote)
    return (
        "Rellena esta plantilla JSON: para cada nombre, una línea en español (máximo 15 palabras) "
        "que diga qué hace, según el código de abajo. No cambies las claves ni agregues otras.\n"
        + json.dumps(plantilla, ensure_ascii=False)
        + f"\n\nRuta: {ruta}\nCódigo:\n{codigo}"
    )


def _aplicar_cache(entradas, guardado, describir_archivo):
    if not isinstance(guardado, dict):
        return
    archivo = next((e for e in entradas if ":" not in e["donde"]), None)
    if archivo is not None and describir_archivo and not archivo["que"]:
        linea = _linea_modelo(guardado.get("archivo"), archivo)
        if linea:
            archivo["que"] = linea
            archivo["modelo"] = True
    simbolos = guardado.get("simbolos", {})
    if not isinstance(simbolos, dict):
        return
    for entrada in entradas:
        if entrada is archivo or entrada["que"]:
            continue
        linea = _linea_modelo(simbolos.get(entrada["nombre"]), entrada)
        if linea:
            entrada["que"] = linea
            entrada["modelo"] = True


def _datos_respuesta(respuesta):
    if not respuesta or not respuesta.strip():
        raise ValueError("Respuesta vacía del modelo")
    datos = json.loads(respuesta)
    if not isinstance(datos, dict):
        raise ValueError("La respuesta del modelo no es un objeto")
    return datos


def _aplicar_respuesta(datos, pedir_archivo, lote, entrada_archivo, nuevo):
    aceptadas = 0
    if pedir_archivo and not entrada_archivo["que"]:
        linea = _linea_modelo(datos.get("archivo"), entrada_archivo)
        if linea:
            entrada_archivo["que"] = linea
            entrada_archivo["modelo"] = True
            nuevo["archivo"] = linea
            aceptadas += 1
    simbolos = datos.get("simbolos", {})
    if not isinstance(simbolos, dict):
        simbolos = {}
    for entrada in lote:
        if entrada["que"]:
            continue
        linea = _linea_modelo(simbolos.get(entrada["nombre"]), entrada)
        if linea:
            entrada["que"] = linea
            entrada["modelo"] = True
            nuevo["simbolos"][entrada["nombre"]] = linea
            aceptadas += 1
    return aceptadas


def _pedir_al_modelo(texto, ruta, entradas, guardado, describir_archivo):
    entrada_archivo = entradas[0]
    nuevo = {"archivo": "", "simbolos": {}, "intentados": []}
    if isinstance(guardado, dict):
        nuevo["archivo"] = _linea(guardado.get("archivo"))
        if isinstance(guardado.get("simbolos"), dict):
            nuevo["simbolos"] = {
                nombre: _linea(linea)
                for nombre, linea in guardado["simbolos"].items()
                if _linea(linea)
            }
        if isinstance(guardado.get("intentados"), list):
            nuevo["intentados"] = list(dict.fromkeys(
                nombre for nombre in guardado["intentados"] if isinstance(nombre, str)
            ))
    intentados = set(nuevo["intentados"])
    falta_archivo = (
        describir_archivo and not entrada_archivo["que"] and "__archivo__" not in intentados
    )
    faltantes = [
        e for e in entradas[1:] if not e["que"] and e["nombre"] not in intentados
    ]
    if not falta_archivo and not faltantes:
        return nuevo, 0, 0, True

    lotes = [faltantes[i:i + 6] for i in range(0, len(faltantes), 6)] or [[]]
    aceptadas = 0
    fallos = 0
    for indice, lote in enumerate(lotes):
        pedir_archivo = falta_archivo and indice == 0
        pedidos = (["__archivo__"] if pedir_archivo else []) + [e["nombre"] for e in lote]
        try:
            respuesta = modelos.ollama_chat(
                _prompt_plantilla(texto, ruta, pedir_archivo, lote),
                modelo=CONFIG["ollama"]["modelo_lector"],
                pensar=False,
                formato_json=True,
                tiempo_max=120,
            )
            datos = _datos_respuesta(respuesta)
            del_lote = _aplicar_respuesta(datos, pedir_archivo, lote, entrada_archivo, nuevo)
            aceptadas += del_lote
            if del_lote * 2 < len(pedidos):
                respuesta = modelos.ollama_chat(
                    _prompt(texto, ruta, pedir_archivo, lote),
                    modelo=CONFIG["ollama"]["modelo_lector"],
                    pensar=False,
                    formato_json=True,
                    tiempo_max=120,
                )
                datos = _datos_respuesta(respuesta)
                aceptadas += _aplicar_respuesta(
                    datos, pedir_archivo, lote, entrada_archivo, nuevo
                )
        except Exception as error:
            fallos += 1
            if isinstance(error, (httpx.TransportError, ConnectionError, OSError)):
                return nuevo, aceptadas, fallos, False
            continue
        for nombre in pedidos:
            if nombre not in intentados:
                nuevo["intentados"].append(nombre)
                intentados.add(nombre)
    return nuevo, aceptadas, fallos, True


def _entradas(repo, escribir, al_avanzar=None):
    repo = Path(repo)
    rutas = directorio.archivos(repo)
    cache = _leer_cache()
    descritos = 0
    cache_cambiada = False
    conectado = True
    nuevas_del_modelo = 0
    fallos = 0
    entradas = []

    for hechos, ruta in enumerate(rutas, 1):
        archivo = repo / ruta
        info = directorio.analizar(archivo)
        del_archivo = []
        if info is not None and not info.get("generado", False):
            del_archivo.append(
                {
                    "nombre": archivo.name,
                    "que": _linea(info.get("proposito", "")),
                    "donde": ruta,
                    "modelo": False,
                }
            )
            if _con_simbolos(ruta):
                for linea, nombre, doc in info.get("simbolos", []):
                    del_archivo.append(
                        {
                            "nombre": nombre,
                            "que": _linea(doc),
                            "donde": f"{ruta}:{linea}",
                            "modelo": False,
                        }
                    )

        if del_archivo and any(not e["que"] for e in del_archivo):
            try:
                contenido = archivo.read_bytes()
                huella = hashlib.sha256(contenido).hexdigest()
                texto = contenido.decode("utf-8", errors="replace")
            except OSError:
                huella = ""
                texto = ""
            describir_archivo = sum(bool(linea.strip()) for linea in texto.splitlines()) >= 3
            guardado = cache.get(huella, {}) if huella else {}
            _aplicar_cache(del_archivo, guardado, describir_archivo)
            falta_archivo = describir_archivo and not del_archivo[0]["que"]
            faltan_simbolos = any(not e["que"] for e in del_archivo[1:])
            if escribir and conectado and (falta_archivo or faltan_simbolos):
                nuevo, aceptadas, fallos_archivo, conectado = _pedir_al_modelo(
                    texto, ruta, del_archivo, guardado, describir_archivo
                )
                if huella:
                    cache[huella] = nuevo
                    cache_cambiada = True
                    descritos += 1
                    if descritos % 10 == 0:   # si el proceso muere a mitad (2026-11-19), lo hecho no se pierde
                        _guardar_cache(cache)
                nuevas_del_modelo += aceptadas
                fallos += fallos_archivo
        entradas.extend(del_archivo)
        # El avance se informa incluso para archivos binarios o generados.
        if al_avanzar is not None:
            al_avanzar(hechos, len(rutas), ruta)

    if cache_cambiada:
        _guardar_cache(cache)
    return entradas, nuevas_del_modelo, fallos


def _commit(repo):
    try:
        resultado = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return resultado.stdout.strip() or "sin commit"
    except (OSError, subprocess.CalledProcessError):
        return "sin commit"


def _formatear(entradas, commit=None):
    lineas = []
    if commit is not None:
        lineas = [
            f"# Guía del proyecto (commit {commit})",
            "Como una guía de teléfono: nombre — qué hace — dónde. "
            "[m] = lo escribió un modelo local: es una pista, confírmala.",
        ]
    inicial = None
    # La guía va en orden alfabético; una búsqueda llega ya ordenada por puntaje y no se reordena.
    for entrada in (sorted(entradas, key=_clave) if commit is not None else entradas):
        if commit is not None:
            corto = _normalizar(_corto(entrada))
            nueva_inicial = corto[0].upper() if corto and "a" <= corto[0] <= "z" else "#"
            if nueva_inicial != inicial:
                lineas.extend(["", f"## {nueva_inicial}"])
                inicial = nueva_inicial
        marca = " [m]" if entrada["modelo"] else ""
        lineas.append(f"- {entrada['nombre']} — {entrada['que'] or '?'} — {entrada['donde']}{marca}")
    return "\n".join(lineas) + ("\n" if lineas else "")


def armar(repo, escribir=True, al_avanzar=None):
    inicio = time.monotonic()
    repo = Path(repo)
    entradas, nuevas, fallos = _entradas(repo, escribir, al_avanzar)
    salida = repo / ".neutron" / "guia" / "GUIA.md"
    salida.parent.mkdir(parents=True, exist_ok=True)
    aislamiento._ignorar(repo, ".neutron")
    texto = directorio._sin_secretos(_formatear(entradas, _commit(repo)), str(salida))
    salida.write_text(texto, encoding="utf-8")
    return {
        "entradas": len(entradas),
        "del_codigo": sum(bool(e["que"]) and not e["modelo"] for e in entradas),
        "del_modelo": sum(bool(e["que"]) and e["modelo"] for e in entradas),
        "nuevas_del_modelo": nuevas,
        "fallos": fallos,
        "segundos": time.monotonic() - inicio,
        "ruta": str(salida),
    }


def buscar(repo, texto, limite=15):
    entradas, _, _ = _entradas(repo, False)
    if not entradas:
        return f"Nada con «{texto}» en la guía: prueba con grep."
    consulta = paquete._palabras(texto) - paquete.IGNORADAS
    peso = CONFIG["ollama"].get("peso_palabras", 0.03)
    coincidencias = []
    for entrada in entradas:
        presentes = paquete._palabras(
            f"{entrada['nombre']} {entrada['que']} {entrada['donde']}"
        )
        coincidencias.append(len(consulta & presentes))

    puntajes = [peso * n for n in coincidencias]
    vectores = False
    try:
        unidades = [
            {
                "documento": (
                    f"title: {e['nombre']} | text: {e['que']} — {e['donde']}"
                )
            }
            for e in entradas
        ]
        documentos = semantica._vectores_documentos(unidades, time.monotonic() + 120)
        pregunta = modelos.ollama_vectores([f"task: code retrieval | query: {texto}"])[0]
        puntajes = [
            puntajes[i] + semantica._coseno(pregunta, documentos[i])
            for i in range(len(entradas))
        ]
        vectores = True
    except Exception:
        pass

    rankeadas = [
        (puntajes[i], entradas[i])
        for i in range(len(entradas))
        if vectores or coincidencias[i]
    ]
    if not rankeadas:
        return f"Nada con «{texto}» en la guía: prueba con grep."
    rankeadas.sort(key=lambda item: (-item[0], _clave(item[1])))
    return _formatear([entrada for _, entrada in rankeadas[:limite]])
