"""Imágenes con licencia abierta desde Openverse: fotos, ilustraciones y SVG para videos, presentaciones y páginas.

Hermano de audio_libre.py (mismas reglas, mismo límite de Openverse sin cuenta): el CÓDIGO busca, filtra y
descarga; un modelo local solo traduce el pedido al inglés. Sirve en cualquier equipo, sin GPU: es el camino para
imágenes en la 3050, donde generar imágenes con un modelo local no cabe.

- Licencias: CC0, dominio público y CC BY por omisión; CC BY-SA si se pide; NC y ND nunca. El código vuelve a
  comprobar la licencia de cada resultado y descarta lo marcado como sensible o adulto.
- Filtros de Openverse que SÍ funcionan con imágenes (medido el 2026-12-02, al revés que en audio): `category`
  (photograph, illustration, digitized_artwork) y `aspect_ratio` (tall, wide, square).
- Descarga solo por id. El archivo se reconoce por sus primeros bytes (no por la extensión ni la cabecera): JPG, PNG,
  GIF, WebP o SVG. Un SVG puede llevar código: se acepta solo si no tiene scripts, manejadores `on…`,
  `foreignObject`, DOCTYPE/entidades ni enlaces a otros sitios (se rechaza entero, no se «limpia»).
- Al lado queda `<archivo>.json` (procedencia, licencia, atribución) y una línea en CREDITOS.md de la carpeta.
"""

import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

import httpx

from .audio_libre import (LICENCIAS, POR_OMISION, PROHIBIDAS, ErrorOpenverse, _UUID, _cliente, _licencias,
                          _nombre, _pedir)

API = "https://api.openverse.org/v1/images/"
TIPOS = {"": None, "foto": "photograph", "ilustracion": "illustration", "arte": "digitized_artwork"}
FORMAS = {"": None, "vertical": "tall", "horizontal": "wide", "cuadrada": "square"}
FORMATOS = {"jpg", "jpeg", "png", "gif", "webp", "svg"}
TOPE_MB = 25
TOPE_SVG_MB = 5
_SVG_PROHIBIDOS = {"script", "foreignobject", "iframe", "object", "embed", "handler", "listener"}


def _ficha(x: dict, licencias: tuple[str, ...]) -> dict | None:
    """Un resultado limpio, o None si no cumple (licencia, https, formato, sensible). Decide el código."""
    lic = str(x.get("license") or "").lower()
    if lic not in licencias or any(p in lic.split("-") for p in PROHIBIDAS):
        return None
    url, pagina = str(x.get("url") or ""), str(x.get("foreign_landing_url") or "")
    tipo = str(x.get("filetype") or Path(url.split("?")[0]).suffix.lstrip(".")).lower()
    if not url.startswith("https://") or tipo not in FORMATOS or not _UUID.match(str(x.get("id") or "")):
        return None
    if x.get("mature") or x.get("unstable__sensitivity"):
        return None
    ancho, alto = x.get("width"), x.get("height")
    return {"id": x["id"], "titulo": str(x.get("title") or "sin título")[:200],
            "autor": str(x.get("creator") or "autor desconocido")[:120],
            "licencia": lic, "licencia_texto": LICENCIAS[lic], "version": str(x.get("license_version") or ""),
            "licencia_url": str(x.get("license_url") or ""), "atribucion": str(x.get("attribution") or ""),
            "pagina": pagina, "archivo_url": url, "formato": "jpg" if tipo == "jpeg" else tipo,
            "proveedor": str(x.get("provider") or ""), "categoria": str(x.get("category") or ""),
            "ancho": ancho if isinstance(ancho, int) else None, "alto": alto if isinstance(alto, int) else None,
            "miniatura": str(x.get("thumbnail") or ""),
            "etiquetas": [str(t.get("name")) for t in x.get("tags") or [] if isinstance(t, dict)][:8]}


def buscar(consulta: str, tipo: str = "", forma: str = "", licencias=POR_OMISION, maximo: int = 10,
           cliente=None, modelo_chat=None) -> dict:
    """{"consulta_en", "traducida", "total", "resultados": [ficha...], "descartados"}."""
    from .sonido_local import a_ingles
    if tipo not in TIPOS:
        raise ValueError(f"tipo: {', '.join(t or '(cualquiera)' for t in TIPOS)}")
    if forma not in FORMAS:
        raise ValueError(f"forma: {', '.join(f or '(cualquiera)' for f in FORMAS)}")
    licencias = _licencias(licencias)
    maximo = max(1, min(int(maximo), 20))
    ingles = a_ingles(consulta, modelo_chat)
    q = ingles["texto"] or " ".join(str(consulta or "").split())[:200]
    if not q:
        raise ValueError("escribe qué buscar")
    params = {"q": q, "license": ",".join(licencias), "page_size": 20, "mature": "false"}
    if TIPOS[tipo]:
        params["category"] = TIPOS[tipo]
    if FORMAS[forma]:
        params["aspect_ratio"] = FORMAS[forma]
    datos = _pedir(_cliente(cliente), API, params, "esa imagen")
    crudos = [x for x in datos.get("results") or [] if isinstance(x, dict)]
    fichas = [f for f in (_ficha(x, licencias) for x in crudos) if f]
    return {"consulta_en": q, "traducida": ingles["traducido"], "total": datos.get("result_count") or 0,
            "resultados": fichas[:maximo], "descartados": len(crudos) - len(fichas)}


def formato_real(cabeza: bytes) -> str:
    """El formato por los primeros bytes: jpg, png, gif, webp, svg o "" si no es una imagen que se acepte."""
    if cabeza.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if cabeza.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if cabeza[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if cabeza[:4] == b"RIFF" and cabeza[8:12] == b"WEBP":
        return "webp"
    texto = cabeza.lstrip(b"\xef\xbb\xbf \t\r\n")[:2048].lower()
    if texto.startswith(b"<?xml") or texto.startswith(b"<svg") or texto.startswith(b"<!--"):
        return "svg" if b"<svg" in texto else ""
    return ""


def svg_seguro(datos: bytes) -> str:
    """"" si el SVG se puede usar tal cual; si no, por qué se rechaza. No se limpia: se rechaza entero."""
    if re.search(rb"<!\s*(doctype|entity)", datos, re.I):
        return "trae DOCTYPE o entidades"
    try:
        raiz = ET.fromstring(datos)
    except ET.ParseError:
        return "no es un SVG bien formado"
    if raiz.tag.rsplit("}", 1)[-1].lower() != "svg":
        return "no es un SVG"
    for el in raiz.iter():
        nombre = str(el.tag).rsplit("}", 1)[-1].lower()
        if nombre in _SVG_PROHIBIDOS:
            return f"trae <{nombre}>"
        for atributo, valor in el.attrib.items():
            local = atributo.rsplit("}", 1)[-1].lower()
            valor = valor.strip().lower()
            if local.startswith("on"):
                return f"trae el manejador {local}"
            if local == "href" and not (valor.startswith("#") or valor.startswith("data:image/png")
                                        or valor.startswith("data:image/jpeg")):
                return "enlaza a otro sitio"
            if "javascript:" in valor or "@import" in valor or re.search(r"url\(\s*['\"]?(https?:|//)", valor):
                return "carga algo de fuera"
        if nombre == "style" and el.text and ("@import" in el.text.lower()
                                              or re.search(r"url\(\s*['\"]?(https?:|//)", el.text.lower())):
            return "su estilo carga algo de fuera"
    return ""


def descargar(ident: str, carpeta, licencias=POR_OMISION, cliente=None) -> dict:
    """Descarga una imagen por su id de Openverse a `carpeta`, con ficha y crédito. {"archivo", "ficha", "credito"}."""
    ident = str(ident or "").strip().lower()
    if not _UUID.match(ident):
        raise ValueError("el id de Openverse tiene la forma 8-4-4-4-12 (lo da la búsqueda)")
    licencias = _licencias(licencias)
    carpeta = Path(carpeta)
    if not carpeta.is_absolute():
        raise ValueError(f"la carpeta tiene que ser una ruta completa: {carpeta}")
    c = _cliente(cliente)
    ficha = _ficha(_pedir(c, f"{API}{ident}/", que="esa imagen"), licencias)
    if not ficha:
        raise ErrorOpenverse("esa imagen no cumple: licencia fuera de las permitidas, formato raro, sin https o "
                             "marcada como sensible")
    tope = (TOPE_SVG_MB if ficha["formato"] == "svg" else TOPE_MB) * 1024 * 1024
    trozos, leidos = [], 0
    try:
        with c.stream("GET", ficha["archivo_url"]) as r:
            if r.status_code >= 400:
                raise ErrorOpenverse(f"la fuente ({ficha['proveedor']}) respondió {r.status_code}")
            if int(r.headers.get("content-length") or 0) > tope:
                raise ErrorOpenverse(f"pasa de {tope // 1024 // 1024} MB")
            for trozo in r.iter_bytes():
                leidos += len(trozo)
                if leidos > tope:
                    raise ErrorOpenverse(f"pasa de {tope // 1024 // 1024} MB")
                trozos.append(trozo)
    except httpx.HTTPError as e:
        raise ErrorOpenverse(f"no pude descargarla: {e}") from e
    datos = b"".join(trozos)
    formato = formato_real(datos[:4096])
    if not formato:
        raise ErrorOpenverse("la fuente no entregó una imagen (JPG, PNG, GIF, WebP o SVG)")
    if formato == "svg":
        motivo = svg_seguro(datos)
        if motivo:
            raise ErrorOpenverse(f"ese SVG no se usa: {motivo}")
    elif len(datos) < 200:
        raise ErrorOpenverse("la fuente entregó un archivo vacío")
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / _nombre(ficha["titulo"], ident, formato)
    temporal = destino.with_suffix(destino.suffix + ".parcial")
    temporal.write_bytes(datos)
    temporal.replace(destino)
    credito = ficha["atribucion"] or (f"«{ficha['titulo']}» de {ficha['autor']}, {ficha['licencia_texto']} "
                                      f"{ficha['version']} {ficha['licencia_url']}".strip())
    lado = {"titulo": ficha["titulo"], "descripcion": f"De {ficha['autor']} · {ficha['licencia_texto']}",
            "creado": datetime.now().astimezone().isoformat(timespec="seconds"), "herramienta": "Openverse",
            "licencia": ficha["licencia"], "licencia_url": ficha["licencia_url"], "atribucion": credito,
            "pagina": ficha["pagina"], "fuente": ficha["archivo_url"], "openverse_id": ident,
            "proveedor": ficha["proveedor"], "ancho": ficha["ancho"], "alto": ficha["alto"]}
    (destino.parent / (destino.name + ".json")).write_text(json.dumps(lado, ensure_ascii=False, indent=2),
                                                         encoding="utf-8")
    creditos = carpeta / "CREDITOS.md"
    anterior = creditos.read_text(encoding="utf-8") if creditos.is_file() else "# Créditos de imágenes\n\n"
    if ident not in anterior:
        creditos.write_text(anterior + f"- {destino.name}: {credito} ({ficha['pagina']}) <!-- {ident} -->\n",
                            encoding="utf-8")
    return {"archivo": str(destino), "ficha": ficha, "credito": credito, "formato": formato,
            "aviso": "CC BY-SA: lo que hagas con esta imagen debe compartirse con la misma licencia"
            if ficha["licencia"] == "by-sa" else ""}


def texto_busqueda(r: dict) -> str:
    if not r["resultados"]:
        return (f"No encontré imágenes con licencia abierta para «{r['consulta_en']}». Prueba con otras palabras en "
                "inglés o sin filtro de tipo o forma.")
    lineas = [f"🖼 {len(r['resultados'])} de {r['total']} resultados para «{r['consulta_en']}»"
              + (" (traducido por el modelo local)" if r["traducida"] else "") + ":"]
    for f in r["resultados"]:
        medida = f"{f['ancho']}×{f['alto']}" if f["ancho"] and f["alto"] else "?"
        lineas.append(f"- {f['titulo']} — {f['autor']} · {f['formato'].upper()} {medida} · {f['licencia_texto']} · "
                      f"{f['proveedor']}\n  id {f['id']} · {f['pagina']}")
    if r["descartados"]:
        lineas.append(f"({r['descartados']} descartados por licencia, formato o contenido sensible.)")
    lineas.append("Para bajar una: imagen_libre(accion=\"descargar\", id=...). Su crédito queda en CREDITOS.md.")
    lineas.append("Ojo: la licencia libre cubre el archivo, no la marca. Logos, mascotas y personajes de empresas "
                  "(aunque digan CC) no se usan sin permiso de su dueño; tampoco personas reconocibles.")
    return "\n".join(lineas)
