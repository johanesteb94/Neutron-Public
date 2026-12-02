"""Música y sonidos con licencia abierta desde Openverse (tablero #147): sirve en cualquier equipo, con internet.

Openverse (api.openverse.org, de WordPress) reúne audio de Freesound, Jamendo, Wikimedia y otros, cada pista con su
licencia Creative Commons. Complementa lo local: ACE-Step (música) solo corre con una tarjeta con VRAM suficiente y
Earshot (sonido_local) no hace melodías.

Como investigar.py, el CÓDIGO busca, filtra y descarga; un modelo local solo traduce el pedido al inglés (la mayoría
de los títulos y etiquetas están en inglés). Reglas:
- Licencias: por omisión solo las que dejan publicar sin pedir permiso: CC0, dominio público y CC BY (atribución).
  Nunca NC (no comercial) ni ND (sin obras derivadas: un video que la usa es una obra derivada). CC BY-SA solo si se
  pide, con aviso. El código vuelve a comprobar la licencia de cada resultado: no confía en el filtro del servidor.
- Descargar: se vuelve a pedir la ficha por su id (nunca una URL que llegue de fuera), solo https, con tope de tamaño,
  y al lado queda `<archivo>.json` (procedencia, licencia y atribución) y una línea en CREDITOS.md de la carpeta.
- Límites de Openverse sin cuenta (leídos de sus cabeceras el 2026-11-26): 100 consultas por minuto y 1000 por día.
"""

import json
import re
import unicodedata
from datetime import datetime
from pathlib import Path

import httpx

API = "https://api.openverse.org/v1/audio/"
AGENTE = "Neutron/1.0 (orquestador local; https://github.com/)"
LICENCIAS = {"cc0": "CC0 (dominio público)", "pdm": "dominio público", "by": "CC BY (dar crédito)",
             "by-sa": "CC BY-SA (dar crédito y compartir igual)"}
POR_OMISION = ("cc0", "pdm", "by")
PROHIBIDAS = ("nc", "nd")  # by-nc, by-nd, by-nc-sa, by-nc-nd: nunca, aunque se pidan
TIPOS = ("musica", "efecto", "")
# Largo en segundos. Se filtra AQUÍ con la duración real: los filtros `category` y `length` de Openverse fallan con
# licencias abiertas (medido el 2026-11-26: category=music → 0 resultados; length=short trae audios de 30 a 120 s).
LARGOS = {"corto": (0, 30), "medio": (30, 120), "largo": (120, 10**6), "": (0, 10**6)}
FORMATOS = {"mp3", "wav", "ogg", "flac", "m4a", "oga", "opus"}
TOPE_MB = 60
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


class ErrorOpenverse(RuntimeError):
    pass


def _cliente(cliente=None) -> httpx.Client:
    return cliente or httpx.Client(timeout=30, follow_redirects=True, headers={"User-Agent": AGENTE})


def _licencias(pedidas) -> tuple[str, ...]:
    pedidas = tuple(str(p).strip().lower() for p in (pedidas or POR_OMISION) if str(p).strip())
    malas = [p for p in pedidas if p not in LICENCIAS]
    if malas:
        raise ValueError(f"licencias que no se aceptan: {', '.join(malas)} (sirven: {', '.join(LICENCIAS)}; "
                         "nunca NC ni ND)")
    return pedidas


def _pedir(cliente, url, params=None, que: str = "ese audio") -> dict:
    try:
        r = cliente.get(url, params=params)
    except httpx.HTTPError as e:
        raise ErrorOpenverse(f"no pude hablar con Openverse: {e}") from e
    if r.status_code == 429:
        raise ErrorOpenverse("Openverse pidió esperar (límite sin cuenta: 100 consultas por minuto y 1000 por día)")
    if r.status_code == 404:
        raise ErrorOpenverse(f"Openverse no tiene {que}")
    if r.status_code >= 400:
        raise ErrorOpenverse(f"Openverse respondió {r.status_code}")
    try:
        return r.json()
    except ValueError as e:
        raise ErrorOpenverse("Openverse no devolvió datos legibles") from e


def _ficha(x: dict, licencias: tuple[str, ...]) -> dict | None:
    """Un resultado limpio, o None si no cumple (licencia, https, formato). El código decide, no el servidor."""
    lic = str(x.get("license") or "").lower()
    if lic not in licencias or any(p in lic.split("-") for p in PROHIBIDAS):
        return None
    url, pagina = str(x.get("url") or ""), str(x.get("foreign_landing_url") or "")
    tipo = str(x.get("filetype") or Path(url.split("?")[0]).suffix.lstrip(".")).lower()
    if not url.startswith("https://") or tipo not in FORMATOS or not _UUID.match(str(x.get("id") or "")):
        return None
    if x.get("mature"):
        return None
    duracion = x.get("duration")
    return {"id": x["id"], "titulo": str(x.get("title") or "sin título")[:200],
            "autor": str(x.get("creator") or "autor desconocido")[:120],
            "licencia": lic, "licencia_texto": LICENCIAS[lic], "version": str(x.get("license_version") or ""),
            "licencia_url": str(x.get("license_url") or ""), "atribucion": str(x.get("attribution") or ""),
            "pagina": pagina, "archivo_url": url, "formato": tipo, "proveedor": str(x.get("provider") or ""),
            "duracion_s": round(duracion / 1000, 1) if isinstance(duracion, (int, float)) else None,
            "tamano_mb": round(x["filesize"] / 1e6, 1) if isinstance(x.get("filesize"), (int, float)) else None,
            "etiquetas": [str(t.get("name")) for t in x.get("tags") or [] if isinstance(t, dict)][:8]}


def buscar(consulta: str, tipo: str = "", largo: str = "", licencias=POR_OMISION, maximo: int = 10,
           cliente=None, modelo_chat=None) -> dict:
    """{"consulta_en", "traducida", "total", "resultados": [ficha...], "descartados"}."""
    from .sonido_local import a_ingles
    if tipo not in TIPOS:
        raise ValueError(f"tipo: {', '.join(t or '(cualquiera)' for t in TIPOS)}")
    if largo not in LARGOS:
        raise ValueError(f"largo: {', '.join(l or '(cualquiera)' for l in LARGOS)}")
    licencias = _licencias(licencias)
    maximo = max(1, min(int(maximo), 20))
    ingles = a_ingles(consulta, modelo_chat)
    q = ingles["texto"] or " ".join(str(consulta or "").split())[:200]
    if not q:
        raise ValueError("escribe qué buscar")
    if tipo == "musica" and not re.search(r"\b(music|song|track|loop)\b", q, re.I):
        q += " music"
    params = {"q": q, "license": ",".join(licencias), "page_size": 20,
              "mature": "false"}
    c = _cliente(cliente)
    datos = _pedir(c, API, params)
    crudos = [x for x in datos.get("results") or [] if isinstance(x, dict)]
    fichas = [f for f in (_ficha(x, licencias) for x in crudos) if f]
    minimo_s, maximo_s = LARGOS[largo]
    fichas = [f for f in fichas if not largo or (f["duracion_s"] is not None and minimo_s <= f["duracion_s"] < maximo_s)]
    return {"consulta_en": q, "traducida": ingles["traducido"], "total": datos.get("result_count") or 0,
            "resultados": fichas[:maximo], "descartados": len(crudos) - len(fichas)}


def _nombre(titulo: str, ident: str, formato: str) -> str:
    base = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode()
    base = re.sub(r"[^A-Za-z0-9]+", "-", base).strip("-").lower()[:50] or "audio"
    return f"{base}-{ident[:8]}.{formato}"


def descargar(ident: str, carpeta, licencias=POR_OMISION, cliente=None) -> dict:
    """Descarga un audio por su id de Openverse a `carpeta`, con su ficha y su crédito. {"archivo", "ficha", "credito"}."""
    ident = str(ident or "").strip().lower()
    if not _UUID.match(ident):
        raise ValueError("el id de Openverse tiene la forma 8-4-4-4-12 (lo da la búsqueda)")
    licencias = _licencias(licencias)
    carpeta = Path(carpeta)
    if not carpeta.is_absolute():
        raise ValueError(f"la carpeta tiene que ser una ruta completa: {carpeta}")
    c = _cliente(cliente)
    ficha = _ficha(_pedir(c, f"{API}{ident}/"), licencias)
    if not ficha:
        raise ErrorOpenverse("ese audio no cumple: licencia fuera de las permitidas, formato raro o sin https")
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / _nombre(ficha["titulo"], ident, ficha["formato"])
    temporal = destino.with_suffix(destino.suffix + ".parcial")
    tope = TOPE_MB * 1024 * 1024
    try:
        with c.stream("GET", ficha["archivo_url"]) as r:
            if r.status_code >= 400:
                raise ErrorOpenverse(f"la fuente ({ficha['proveedor']}) respondió {r.status_code}")
            tipo = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
            if tipo and not (tipo.startswith("audio/") or tipo in ("application/octet-stream", "application/ogg",
                                                                    "video/ogg", "binary/octet-stream")):
                raise ErrorOpenverse(f"la fuente no entregó audio sino {tipo}")
            if int(r.headers.get("content-length") or 0) > tope:
                raise ErrorOpenverse(f"pasa de {TOPE_MB} MB")
            leidos = 0
            with open(temporal, "wb") as f:
                for trozo in r.iter_bytes():
                    leidos += len(trozo)
                    if leidos > tope:
                        raise ErrorOpenverse(f"pasa de {TOPE_MB} MB")
                    f.write(trozo)
        if leidos < 1000:
            raise ErrorOpenverse("la fuente entregó un archivo vacío")
        temporal.replace(destino)
    except httpx.HTTPError as e:
        raise ErrorOpenverse(f"no pude descargarlo: {e}") from e
    finally:
        temporal.unlink(missing_ok=True)
    credito = ficha["atribucion"] or (f"«{ficha['titulo']}» de {ficha['autor']}, {ficha['licencia_texto']} "
                                      f"{ficha['version']} {ficha['licencia_url']}".strip())
    lado = {"titulo": ficha["titulo"], "descripcion": f"De {ficha['autor']} · {ficha['licencia_texto']}",
            "creado": datetime.now().astimezone().isoformat(timespec="seconds"), "herramienta": "Openverse",
            "licencia": ficha["licencia"], "licencia_url": ficha["licencia_url"], "atribucion": credito,
            "pagina": ficha["pagina"], "fuente": ficha["archivo_url"], "openverse_id": ident,
            "proveedor": ficha["proveedor"]}
    (destino.parent / (destino.name + ".json")).write_text(json.dumps(lado, ensure_ascii=False, indent=2),
                                                         encoding="utf-8")
    creditos = carpeta / "CREDITOS.md"
    anterior = creditos.read_text(encoding="utf-8") if creditos.is_file() else "# Créditos de audio\n\n"
    if ident not in anterior:
        creditos.write_text(anterior + f"- {destino.name}: {credito} ({ficha['pagina']}) <!-- {ident} -->\n",
                            encoding="utf-8")
    return {"archivo": str(destino), "ficha": ficha, "credito": credito,
            "aviso": "CC BY-SA: lo que hagas con este audio debe compartirse con la misma licencia"
            if ficha["licencia"] == "by-sa" else ""}


def texto_busqueda(r: dict) -> str:
    if not r["resultados"]:
        return (f"No encontré audio con licencia abierta para «{r['consulta_en']}». Prueba con otras palabras en "
                "inglés o sin filtro de largo.")
    lineas = [f"🎵 {len(r['resultados'])} de {r['total']} resultados para «{r['consulta_en']}»"
              + (" (traducido por el modelo local)" if r["traducida"] else "") + ":"]
    for f in r["resultados"]:
        dur = f"{f['duracion_s']:g} s" if f["duracion_s"] else "?"
        lineas.append(f"- {f['titulo']} — {f['autor']} · {dur} · {f['licencia_texto']} · {f['proveedor']}\n"
                      f"  id {f['id']} · {f['pagina']}")
    if r["descartados"]:
        lineas.append(f"({r['descartados']} descartados por licencia, formato, largo o contenido adulto.)")
    lineas.append("Para bajar uno: audio_libre(accion=\"descargar\", id=...). Su crédito queda en CREDITOS.md.")
    return "\n".join(lineas)
