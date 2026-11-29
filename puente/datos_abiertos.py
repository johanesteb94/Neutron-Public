"""Datos abiertos del Estado (datos.gov.co, Socrata con API pública y sin llave), 2026-11-20.

Para una subdirección de mercadeo: buscar conjuntos, mirar sus columnas, consultar filas con SoQL y guardar el
resultado con su procedencia (de qué conjunto, con qué consulta y cuándo se leyó). Sin modelos de IA: aquí no se
decide nada, solo se pide y se anota. Cada resultado guardado viaja con su .procedencia.json al lado.

La API es pública: no hay llaves ni cupo. Las filas llegan como texto; quien las use decide qué convertir.
`cliente` se puede inyectar (httpx.MockTransport u objeto con .get) para probar sin red.
"""

from __future__ import annotations

import csv
import json
import re
from datetime import date, datetime, timezone
from urllib.parse import urlencode

import httpx

from .config import RAIZ

DOMINIO = "www.datos.gov.co"
CATALOGO = "https://api.us.socrata.com/api/catalog/v1"
LIMITE_MAX = 50000
TIEMPO_S = 30

_ID = re.compile(r"^[a-z0-9]{4}-[a-z0-9]{4}$")
_NOMBRE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_CAMPO = re.compile(r"^[a-z_][a-z0-9_]{0,80}$")

_AGENTE = "Neutron-datos-abiertos/1.0"


def _cliente() -> httpx.Client:
    return httpx.Client(timeout=TIEMPO_S, headers={"User-Agent": _AGENTE}, follow_redirects=False)


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _validar_id(id: str) -> str:
    if not isinstance(id, str) or not _ID.match(id):
        raise ValueError("id de conjunto inválido")
    return id


def _json(respuesta) -> object:
    """El JSON de la respuesta; si el servidor falló, un RuntimeError con el código y el comienzo del texto."""
    if respuesta.status_code >= 400:
        texto = (respuesta.text or "")[:300]
        raise RuntimeError(f"HTTP {respuesta.status_code}: {texto}")
    return respuesta.json()


def _pedir(cliente, url: str, params: dict | None = None):
    """GET con el cliente inyectado o con uno propio (que se cierra al terminar)."""
    if cliente is not None:
        return _json(cliente.get(url, params=params or {}))
    with _cliente() as propio:
        return _json(propio.get(url, params=params or {}))


def _iso(valor) -> str:
    """Un instante ISO. Socrata lo da como texto ISO o como epoch en segundos."""
    if isinstance(valor, (int, float)):
        return datetime.fromtimestamp(valor, tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return str(valor or "")


def buscar_conjuntos(texto: str, n: int = 10, cliente=None) -> list[dict]:
    """Los primeros conjuntos del portal que coinciden con «texto»: [{id, nombre, descripcion, actualizado,
    columnas, enlace}]. Solo de www.datos.gov.co (el catálogo es de todos los portales del país)."""
    texto = (texto or "").strip()
    if not 2 <= len(texto) <= 200:
        raise ValueError("el texto debe tener entre 2 y 200 caracteres")
    if not isinstance(n, int) or not 1 <= n <= 50:
        raise ValueError("n debe estar entre 1 y 50")
    datos = _pedir(cliente, CATALOGO, {"domains": DOMINIO, "q": texto, "limit": n})
    resultados = []
    for item in (datos or {}).get("results", []):
        if (item.get("metadata") or {}).get("domain") != DOMINIO:
            continue
        recurso = item.get("resource") or {}
        resultados.append({
            "id": recurso.get("id", ""),
            "nombre": recurso.get("name", ""),
            "descripcion": (recurso.get("description") or "")[:300],
            "actualizado": _iso(recurso.get("data_updated_at")),
            "columnas": list(recurso.get("columns_field_name") or []),
            "enlace": item.get("permalink", ""),
        })
    return resultados


def columnas(id: str, cliente=None) -> dict:
    """Las columnas de un conjunto: {id, nombre, descripcion, actualizado, columnas: [{campo, nombre, tipo, descripcion}]}."""
    _validar_id(id)
    datos = _pedir(cliente, f"https://{DOMINIO}/api/views/{id}.json") or {}
    return {
        "id": id,
        "nombre": datos.get("name", ""),
        "descripcion": datos.get("description") or "",
        "actualizado": _iso(datos.get("rowsUpdatedAt")),
        "columnas": [
            {
                "campo": col.get("fieldName", ""),
                "nombre": col.get("name", ""),
                "tipo": col.get("dataTypeName", ""),
                "descripcion": col.get("description") or "",
            }
            for col in datos.get("columns", [])
        ],
    }


def _clausula(nombre: str, valor: str) -> str:
    valor = (valor or "").strip()
    if len(valor) > 1000:
        raise ValueError(f"{nombre} no puede pasar de 1000 caracteres")
    if ";" in valor or "\n" in valor or "\r" in valor:
        raise ValueError(f"{nombre} no admite «;» ni saltos de línea")
    return valor


def consultar(id: str, select: str = "", where: str = "", group: str = "", order: str = "",
              limite: int = 1000, q: str = "", cliente=None) -> dict:
    """Filas de un conjunto con SoQL. Solo manda las cláusulas no vacías. Devuelve la URL ya codificada (para
    citarla) y anota cuándo se consultó; «truncado» avisa si el servidor devolvió justo el límite pedido."""
    _validar_id(id)
    if not isinstance(limite, int) or not 1 <= limite <= LIMITE_MAX:
        raise ValueError(f"limite debe estar entre 1 y {LIMITE_MAX}")
    parametros = {}
    for clave, valor in (("$select", select), ("$where", where), ("$group", group),
                         ("$order", order), ("$limit", str(limite)), ("$q", q)):
        valor = _clausula(clave, valor)
        if valor:
            parametros[clave] = valor
    base = f"https://{DOMINIO}/resource/{id}.json"
    url = f"{base}?{urlencode(parametros)}"
    filas = _pedir(cliente, base, parametros) or []
    return {
        "id": id,
        "url": url,
        "parametros": parametros,
        "filas": filas,
        "n": len(filas),
        "consultado": _ahora(),
        "truncado": len(filas) == limite,
    }


def contar(id: str, where: str = "", cliente=None) -> int:
    """Cuántas filas hay (count(*)), sin traerlas."""
    resultado = consultar(id, select="count(*)", where=where, cliente=cliente)
    if not resultado["filas"]:
        return 0
    return int(resultado["filas"][0].get("count", 0))


def guardar(resultado: dict, nombre: str) -> dict:
    """Escribe el CSV (utf-8-sig, para que Excel lo abra bien) y su .procedencia.json al lado.
    Nunca sobrescribe: si el nombre ya está, añade -2, -3… Devuelve las rutas."""
    if not isinstance(nombre, str) or not _NOMBRE.match(nombre):
        raise ValueError("nombre inválido: solo letras, números, «-» y «_» (1 a 80 caracteres)")
    carpeta = RAIZ / "datos" / "mercados"
    carpeta.mkdir(parents=True, exist_ok=True)

    consultado = str(resultado.get("consultado") or "")
    fecha = consultado[:10] if re.match(r"^\d{4}-\d{2}-\d{2}$", consultado[:10]) else date.today().isoformat()
    base = f"{fecha}-{nombre}"
    candidato, numero = base, 1
    while (carpeta / f"{candidato}.csv").exists() or (carpeta / f"{candidato}.procedencia.json").exists():
        numero += 1
        candidato = f"{base}-{numero}"

    filas = resultado.get("filas") or []
    campos = sorted({clave for fila in filas for clave in fila})
    csv_ruta = carpeta / f"{candidato}.csv"
    with csv_ruta.open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.DictWriter(archivo, fieldnames=campos)
        escritor.writeheader()
        escritor.writerows(filas)

    json_ruta = carpeta / f"{candidato}.procedencia.json"
    procedencia = {
        "fuente": "datos.gov.co",
        "id": resultado.get("id", ""),
        "url": resultado.get("url", ""),
        "parametros": resultado.get("parametros", {}),
        "consultado": consultado,
        "n": resultado.get("n", len(filas)),
        "truncado": bool(resultado.get("truncado", False)),
    }
    json_ruta.write_text(json.dumps(procedencia, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"csv": str(csv_ruta), "procedencia": str(json_ruta)}


def tabla_texto(filas: list[dict], max_filas: int = 20, max_ancho: int = 40) -> str:
    """Una tabla de texto alineada para mostrarla en el chat. Recorta celdas largas con «…» y avisa al final
    cuántas filas hay en total cuando se muestran solo las primeras."""
    if not filas:
        return "(0 filas)"
    campos = list(dict.fromkeys(clave for fila in filas for clave in fila))
    mostradas = filas[:max_filas]

    def recorte(valor) -> str:
        texto = "" if valor is None else str(valor)
        return texto if len(texto) <= max_ancho else texto[:max_ancho - 1] + "…"

    celdas = [[recorte(fila.get(campo, "")) for campo in campos] for fila in mostradas]
    anchos = []
    for posicion, campo in enumerate(campos):
        anchos.append(min(max_ancho, max([len(recorte(campo))] + [len(fila[posicion]) for fila in celdas])))

    def renglon(valores: list[str]) -> str:
        return "  ".join(valor.ljust(ancho) for valor, ancho in zip(valores, anchos)).rstrip()

    lineas = [renglon([recorte(campo) for campo in campos]), renglon(["-" * ancho for ancho in anchos])]
    lineas.extend(renglon(fila) for fila in celdas)
    if len(filas) > max_filas:
        lineas.append(f"({len(filas)} filas en total)")
    return "\n".join(lineas)


def ranking(id: str, campo_grupo: str, campo_valor: str, where: str = "", top: int = 15,
            cliente=None) -> dict:
    """La plantilla fija más usada en mercadeo: «qué grupos suman más en valor» (p. ej. qué instituciones
    tienen más matriculados). Añade total_general y la participación (%) de cada fila."""
    for campo in (campo_grupo, campo_valor):
        if not isinstance(campo, str) or not _CAMPO.match(campo):
            raise ValueError(f"campo inválido: {campo!r}")
    resultado = consultar(
        id,
        select=f"{campo_grupo}, sum({campo_valor}) as total",
        where=where,
        group=campo_grupo,
        order="total DESC",
        limite=top,
        cliente=cliente,
    )
    total_general = sum(float(fila.get("total") or 0) for fila in resultado["filas"])
    for fila in resultado["filas"]:
        fila["participacion"] = round(100 * float(fila.get("total") or 0) / total_general, 1) if total_general else 0.0
    resultado["total_general"] = total_general
    return resultado
