"""Qué se puede atacar: las direcciones y los datos que recibe la app.

Sale de tres sitios y se junta: el código (rutas de FastAPI, Flask y Express, con los datos que leen), el
`/openapi.json` si lo publica y lo que se ve navegando (enlaces y formularios). Nada de esto usa un modelo.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, urljoin, urlsplit

# Direcciones que no se tocan ni en la copia: podrían salir de ella (un correo, un cobro) o cerrar la app.
NO_TOCAR = re.compile(r"(?i)(delete|borra|elimin|remove|destroy|drop|purge|vaciar|logout|signout|salir|cerrar|shutdown|"
                      r"restart|reinici|apagar|send|envia|enviar|mail|correo|sms|whatsapp|pay|pago|cobr|checkout|charge|"
                      r"transfer|refund|reembols|publish|publicar|webhook)")
VALORES = {"int": "1", "integer": "1", "number": "1", "float": "1", "boolean": "true", "bool": "true"}
MAX_ARCHIVOS = 400


@dataclass
class Punto:
    """Una entrada de la app: a qué dirección se manda qué dato."""
    metodo: str
    ruta: str                   # con {nombre} si el dato va en la dirección
    nombre: str
    lugar: str                  # query | form | json | ruta
    valor: str = "1"
    otros: dict = field(default_factory=dict)
    origen: str = ""            # archivo:línea, openapi o navegando

    @property
    def clave(self) -> tuple:
        return self.metodo, self.ruta, self.lugar, self.nombre


@dataclass
class Superficie:
    paginas: dict[str, str] = field(default_factory=dict)  # ruta GET sin datos → de dónde salió
    puntos: dict[tuple, Punto] = field(default_factory=dict)
    con_llave: list[str] = field(default_factory=list)     # rutas GET que declaran pedir inicio de sesión
    omitidas: set[str] = field(default_factory=set)
    login: bool = False

    def pagina(self, ruta: str, origen: str) -> None:
        if NO_TOCAR.search(ruta):
            self.omitidas.add(ruta)
        elif "{" not in ruta:
            self.paginas.setdefault(ruta, origen)

    def punto(self, p: Punto) -> None:
        if NO_TOCAR.search(p.ruta):
            self.omitidas.add(p.ruta)
            return
        previo = self.puntos.get(p.clave)
        if previo is None:
            self.puntos[p.clave] = p
        elif ":" not in previo.origen and ":" in p.origen:
            previo.origen = p.origen  # el código dice el archivo y la línea: sirve más para arreglarlo


def _valor(nombre: str, tipo: str = "") -> str:
    if tipo.lower() in VALORES:
        return VALORES[tipo.lower()]
    n = nombre.lower()
    if n == "id" or n.endswith("_id") or n.endswith("Id") or n in ("page", "pagina", "limit", "limite", "n", "year"):
        return "1"
    if "mail" in n:
        return "a@example.com"
    return "a"


# ---- El código ------------------------------------------------------------------------------------------------

_RUTA_PY = re.compile(r"@\w+(?:\.\w+)*\.(get|post|route)\(\s*[rf]?['\"]([^'\"]+)['\"]([^\n]*)")
_RUTA_JS = re.compile(r"\b\w*(?:app|router|server|api)\w*\.(get|post)\(\s*['\"`](/[^'\"`]*)['\"`]", re.I)
_DATO_PY = re.compile(r"request\.(args|values|form|query_params|GET|POST)\s*(?:\.get(?:list)?\(|\[)\s*['\"]([\w\-]+)['\"]"
                      r"([^\n]*)")
_DATO_JS = re.compile(r"req\.(query|body)(?:\.([A-Za-z_]\w*)|\[['\"]([\w\-]+)['\"]\])")
_DESARMA_JS = re.compile(r"\{([^{}]+)\}\s*=\s*req\.(query|body)")


def _normal(ruta: str) -> tuple[str, dict[str, str]]:
    """«/x/<int:id>», «/x/{id:int}» y «/x/:id» pasan a «/x/{id}», con el tipo de cada dato."""
    tipos: dict[str, str] = {}

    def flask(m):
        tipo, nombre = (m.group(1).split(":", 1) if ":" in m.group(1) else ("", m.group(1)))
        tipos[nombre] = tipo
        return "{" + nombre + "}"

    def llaves(m):
        nombre, _, tipo = m.group(1).partition(":")
        tipos.setdefault(nombre, tipo)
        return "{" + nombre + "}"

    ruta = re.sub(r"<([^<>]+)>", flask, ruta)
    ruta = re.sub(r"\{([^{}]+)\}", llaves, ruta)
    ruta = re.sub(r":([A-Za-z_]\w*)", lambda m: tipos.setdefault(m.group(1), "") or "{" + m.group(1) + "}", ruta)
    return ruta if ruta.startswith("/") else "/" + ruta, tipos


def _anotar(s: Superficie, metodo: str, ruta: str, datos: list[tuple[str, str]], origen: str) -> None:
    """datos: (lugar, nombre). Registra la página y cada dato como entrada."""
    ruta, tipos = _normal(ruta)
    en_ruta = re.findall(r"\{(\w+)\}", ruta)
    if not datos and not en_ruta and metodo == "GET":
        s.pagina(ruta, origen)
    todos = {n: _valor(n) for _, n in datos} | {n: _valor(n, tipos.get(n, "")) for n in en_ruta}
    for lugar, nombre in datos + [("ruta", n) for n in en_ruta]:
        s.punto(Punto("POST" if lugar in ("form", "json") else metodo, ruta, nombre, lugar, todos[nombre],
                      {"valores": {k: v for k, v in todos.items() if k != nombre},
                       "lugares": {n: l for l, n in datos}}, origen))


def del_codigo(carpeta: Path, archivos: list[Path], s: Superficie) -> None:
    for f in archivos[:MAX_ARCHIVOS]:
        ext = f.suffix.lower()
        if ext not in (".py", ".js", ".ts", ".mjs", ".cjs"):
            continue
        texto = f.read_text(encoding="utf-8", errors="replace")
        rutas = list((_RUTA_PY if ext == ".py" else _RUTA_JS).finditer(texto))
        for i, m in enumerate(rutas):
            cuerpo = texto[m.end(): rutas[i + 1].start() if i + 1 < len(rutas) else m.end() + 6000]
            linea = texto.count("\n", 0, m.start()) + 1
            origen = f"{f.relative_to(carpeta).as_posix()}:{linea}"
            metodo, datos = m.group(1).upper(), []
            if ext == ".py":
                metodos = [metodo] if metodo != "ROUTE" else (
                    ["GET", "POST"] if "POST" in m.group(3) and "GET" in m.group(3)
                    else ["POST"] if "POST" in m.group(3) else ["GET"])
                for d in _DATO_PY.finditer(cuerpo):
                    datos.append(("form" if d.group(1) in ("form", "POST") else "query", d.group(2)))
            else:
                metodos = [metodo]
                for d in _DATO_JS.finditer(cuerpo):
                    datos.append(("json" if d.group(1) == "body" else "query", d.group(2) or d.group(3)))
                for d in _DESARMA_JS.finditer(cuerpo):
                    for n in d.group(1).split(","):
                        n = re.split(r"[:=]", n)[0].strip()
                        if re.fullmatch(r"\w+", n):
                            datos.append(("json" if d.group(2) == "body" else "query", n))
            datos = list(dict.fromkeys(datos))
            for met in metodos:
                propios = [d for d in datos if met == "POST" or d[0] == "query"]
                _anotar(s, met, m.group(2), propios, origen)


# ---- OpenAPI --------------------------------------------------------------------------------------------------

def _resolver(doc: dict, esquema: dict) -> dict:
    for _ in range(5):
        ref = (esquema or {}).get("$ref", "")
        if not ref.startswith("#/"):
            break
        nodo = doc
        for parte in ref[2:].split("/"):
            nodo = nodo.get(parte, {}) if isinstance(nodo, dict) else {}
        esquema = nodo
    return esquema if isinstance(esquema, dict) else {}


def de_openapi(doc: dict, s: Superficie) -> None:
    for ruta, ops in (doc.get("paths") or {}).items():
        for metodo in ("get", "post"):
            op = (ops or {}).get(metodo)
            if not isinstance(op, dict):
                continue
            datos: list[tuple[str, str, str]] = []
            for p in (ops.get("parameters") or []) + (op.get("parameters") or []):
                p = _resolver(doc, p)
                tipo = str(_resolver(doc, p.get("schema") or {}).get("type") or "")
                if p.get("in") in ("query", "path"):
                    datos.append(("ruta" if p["in"] == "path" else "query", p["name"], tipo))
            if metodo == "post":
                cuerpo = _resolver(doc, op.get("requestBody") or {}).get("content") or {}
                for mime, lugar in (("application/json", "json"), ("application/x-www-form-urlencoded", "form")):
                    esquema = _resolver(doc, (cuerpo.get(mime) or {}).get("schema") or {})
                    for n, e in (esquema.get("properties") or {}).items():
                        datos.append((lugar, n, str(_resolver(doc, e).get("type") or "")))
            valores = {n: _valor(n, t) for _, n, t in datos}
            if not datos and metodo == "get":
                s.pagina(ruta, "openapi")
            for lugar, n, _ in datos:
                s.punto(Punto(metodo.upper(), ruta, n, lugar, valores[n],
                              {"valores": {k: v for k, v in valores.items() if k != n},
                               "lugares": {k: l for l, k, _ in datos}}, "openapi"))
            if metodo == "get" and (op.get("security") or (doc.get("security") and op.get("security") is None)):
                if not NO_TOCAR.search(ruta):
                    s.con_llave.append(re.sub(r"\{(\w+)\}", lambda m: valores.get(m.group(1), "1"), ruta))


# ---- Navegando ------------------------------------------------------------------------------------------------

class _Lector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.enlaces: list[str] = []
        self.formularios: list[dict] = []
        self.login = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("a", "link", "iframe") and a.get("href" if tag != "iframe" else "src"):
            self.enlaces.append(a.get("href") or a.get("src"))
        elif tag in ("script", "img") and a.get("src"):
            self.enlaces.append(a["src"])
        elif tag == "form":
            self.formularios.append({"accion": a.get("action") or "", "metodo": (a.get("method") or "get").upper(),
                                     "campos": {}})
        elif tag in ("input", "textarea", "select") and a.get("name"):
            if a.get("type") == "password":
                self.login = True
            if self.formularios and a.get("type") not in ("submit", "button", "file"):
                self.formularios[-1]["campos"][a["name"]] = a.get("value") or _valor(a["name"])


def de_pagina(html: str, ruta_actual: str, base: str, s: Superficie) -> list[str]:
    """Anota lo que enlaza una página. Devuelve las páginas nuevas de la MISMA app."""
    lector = _Lector()
    try:
        lector.feed(html)
    except (AssertionError, ValueError):
        return []
    s.login = s.login or lector.login
    origen, nuevas = urlsplit(base), []

    def local(destino: str):
        try:
            u = urlsplit(urljoin(urljoin(base, ruta_actual), destino))
        except ValueError:
            return None
        return u if (u.scheme, u.netloc) == (origen.scheme, origen.netloc) else None

    for e in lector.enlaces:
        u = local(e)
        if u is None:
            continue
        ruta = u.path or "/"
        if ruta not in s.paginas and not NO_TOCAR.search(ruta):
            nuevas.append(ruta)
        s.pagina(ruta, "navegando")
        datos = parse_qsl(u.query, keep_blank_values=True)
        for n, v in datos:
            s.punto(Punto("GET", ruta, n, "query", v or "a",
                          {"valores": {k: w for k, w in datos if k != n}, "lugares": {k: "query" for k, _ in datos}},
                          "navegando"))
    for f in lector.formularios:
        u = local(f["accion"])
        if u is None:
            continue
        lugar = "form" if f["metodo"] == "POST" else "query"
        for n, v in f["campos"].items():
            s.punto(Punto("POST" if lugar == "form" else "GET", u.path or "/", n, lugar, v,
                          {"valores": {k: w for k, w in f["campos"].items() if k != n},
                           "lugares": {k: lugar for k in f["campos"]}}, "navegando"))
    return nuevas
