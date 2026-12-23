"""Las pruebas: cada una manda un dato inofensivo y solo da por demostrada la falla si el resultado lo prueba.

Los señuelos son de Neutron: un archivo canario con un texto al azar (si aparece en la respuesta, la app leyó un
archivo que no debía), un puerto trampa (si alguien llama, la app abrió una dirección ajena), una etiqueta y una
multiplicación al azar. Nada borra, ni sale de este equipo: el destino siempre es 127.0.0.1.
"""

from __future__ import annotations

import html
import http.client
import re
import secrets
import threading
import time
from dataclasses import dataclass
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, urlencode, urlsplit

import httpx

from .superficie import Punto

LOCALES = {"127.0.0.1", "localhost", "::1"}
ERROR_SQL = re.compile(r"(?i)(sqlite3?\.(operational|programming)error|unrecognized token|near \"[^\"]{0,40}\": syntax "
                       r"error|syntax error at or near|you have an error in your sql syntax|unclosed quotation mark|"
                       r"unterminated quoted string|psycopg2?\.errors|pymysql\.err|ORA-\d{5}|SQLITE_ERROR|"
                       r"duckdb\.\w*(parser|binder)\w*)")
TRAZA = re.compile(r"(Traceback \(most recent call last\)|Werkzeug Debugger|You're seeing this error because you have "
                   r"<code>DEBUG = True|\bat [\w.<>]+ \([^)\n]*[\\/][^)\n]+:\d+:\d+\))")


class Limite(Exception):
    """Se acabaron las peticiones o el tiempo, o la persona lo detuvo."""


@dataclass
class Resp:
    estado: int
    texto: str
    cabeceras: httpx.Headers


class Cliente:
    """Habla SOLO con la app que levantó Neutron: otro destino no se puede ni pedir."""

    def __init__(self, base: str, max_peticiones: int, max_s: int, detener: threading.Event):
        u = urlsplit(base)
        if u.scheme not in ("http", "https") or u.hostname not in LOCALES:
            raise ValueError(f"Solo se prueba una app que corre en este equipo, y esta dirección no lo es: {base}")
        self.base = f"{u.scheme}://{u.netloc}"
        self.host, self.puerto, self.esquema = u.hostname, u.port or 80, u.scheme
        self.n, self.max, self.fin, self.detener = 0, max_peticiones, time.time() + max_s, detener
        self.fallos = 0
        # Conexiones reusadas (rápido, sin abrir miles de puertos en Windows). Cuando una app revienta con un payload
        # cierra su conexión; la siguiente hereda una conexión muerta y falla, pero `pedir` lo reintenta con una nueva.
        self._c = httpx.Client(timeout=8, follow_redirects=False, trust_env=False, verify=False)

    def _contar(self) -> None:
        if self.detener.is_set():
            raise Limite("lo detuviste")
        if self.n >= self.max:
            raise Limite(f"se llegó al tope de {self.max} peticiones")
        if time.time() > self.fin:
            raise Limite("se acabó el tiempo")
        if self.fallos >= 5:
            raise Limite("la app dejó de responder")
        self.n += 1

    def pedir(self, metodo: str, ruta: str, **kw) -> Resp:
        self._contar()
        # Sin keep-alive cada petición abre su conexión, y en Windows abrir y cerrar muchas seguidas falla de vez en
        # cuando (puertos en TIME_WAIT): se reintenta con una pausa corta, para no «perder» justo la que lo demuestra.
        # También aquí: httpx arma la petición de redirección (para `next_request`) aunque no la siga, y un Location
        # con una ruta de Windows lanza InvalidURL, que no es HTTPError. Todo esto cuenta como UNA sola petición.
        for intento in range(4):
            try:
                r = self._c.request(metodo, self.base + ruta, **kw)
            except (httpx.HTTPError, httpx.InvalidURL) as e:
                if isinstance(e, httpx.InvalidURL) or intento == 3:
                    self.fallos += 1
                    return Resp(0, "", httpx.Headers())
                time.sleep(0.15 * (intento + 1))
                continue
            self.fallos = 0
            return Resp(r.status_code, r.text[:400_000], r.headers)

    def crudo(self, ruta: str) -> Resp:
        """La ruta tal cual, sin que el cliente arregle los «..»."""
        self._contar()
        if self.esquema != "http":
            return Resp(0, "", httpx.Headers())
        c = http.client.HTTPConnection(self.host, self.puerto, timeout=8)
        try:
            c.request("GET", ruta)
            r = c.getresponse()
            return Resp(r.status, r.read(200_000).decode("utf-8", "replace"), httpx.Headers(r.getheaders()))
        except (OSError, http.client.HTTPException, ValueError):
            return Resp(0, "", httpx.Headers())
        finally:
            c.close()

    def armar(self, p: Punto, valor: str) -> tuple[str, str, dict]:
        """(método, ruta, argumentos) para mandar `valor` en esa entrada y lo demás con su valor de siempre."""
        valores = dict(p.otros.get("valores") or {}) | {p.nombre: valor}
        lugares = dict(p.otros.get("lugares") or {}) | {p.nombre: p.lugar}
        ruta = re.sub(r"\{(\w+)\}", lambda m: quote(str(valores.pop(m.group(1), "1")), safe=""), p.ruta)
        grupos: dict[str, dict] = {"query": {}, "form": {}, "json": {}}
        for k, v in valores.items():
            grupos.get(lugares.get(k, "query"), grupos["query"])[k] = v
        if grupos["query"]:
            ruta += "?" + urlencode(grupos["query"])
        kw = {"json": grupos["json"]} if grupos["json"] else {"data": grupos["form"]} if grupos["form"] else {}
        return p.metodo, ruta, kw

    def enviar(self, p: Punto, valor: str) -> Resp:
        metodo, ruta, kw = self.armar(p, valor)
        return self.pedir(metodo, ruta, **kw)

    def repetir(self, p: Punto, valor: str) -> str:
        """Cómo repetirlo a mano."""
        metodo, ruta, kw = self.armar(p, valor)
        extra = f" con el cuerpo {next(iter(kw.values()))}" if kw else ""
        return f"{metodo} {ruta}{extra}"

    def cerrar(self) -> None:
        self._c.close()


class Trampa:
    """Un puerto de Neutron que anota quién lo llama."""

    def __init__(self):
        visitas = self.visitas = set()

        class M(BaseHTTPRequestHandler):
            def _r(self):
                visitas.add(self.path.strip("/").split("?")[0])
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"ok")
            do_GET = do_POST = do_HEAD = _r

            def log_message(self, *a):
                return

        self._s = ThreadingHTTPServer(("127.0.0.1", 0), M)
        self.puerto = self._s.server_address[1]
        threading.Thread(target=self._s.serve_forever, daemon=True).start()

    def cerrar(self) -> None:
        self._s.shutdown()
        self._s.server_close()


def _falla(tipo, severidad, titulo, p: Punto | None, prueba, por_que, arreglo, repetir="", estado="confirmada",
           donde="") -> dict:
    if p:
        donde = f"{p.metodo} {p.ruta} · dato «{p.nombre}»" + (f" · {p.origen}" if ":" in p.origen else "")
    return {"tipo": tipo, "severidad": severidad, "estado": estado, "titulo": titulo, "donde": donde,
            "prueba": prueba, "por_que": por_que, "arreglo": arreglo, "repetir": repetir}


def _limpio(r: Resp, valor: str) -> tuple[int, str]:
    """La respuesta sin el dato que mandamos, para comparar dos que solo difieren en él."""
    t = r.texto
    for v in {valor, html.escape(valor), html.escape(valor, quote=False), quote(valor), quote(valor, safe=""),
              valor.replace('"', '\\"')}:
        if len(v) > 1:
            t = t.replace(v, "")
    return r.estado, t


# ---- Por cada dato --------------------------------------------------------------------------------------------

def sql(c: Cliente, p: Punto) -> dict | None:
    # Un valor base que la app acepte: con uno que ya la rompe (p. ej. «a» donde espera un número) no se puede
    # comparar. Se prueban el de siempre, un número y una letra; el primero que responda <500 es la semilla.
    v, base = None, None
    for cand in (p.valor, "1", "a"):
        r = c.enviar(p, cand)
        if 100 <= r.estado < 500:
            v, base = cand, r
            break
    if base is None:
        return None
    arreglo = "Pasar el dato como parámetro de la consulta (?, %s o :nombre), nunca pegado en el texto del SQL."
    por_que = "Quien escriba en ese dato puede cambiar la consulta: leer, saltarse el ingreso o alterar tu base."
    titulo = "Se puede cambiar la consulta a la base de datos (inyección SQL)"
    # Primero lo DETERMINISTA, con pocas peticiones: el error de SQL en la respuesta, o la firma clásica del texto
    # pegado: una comilla suelta rompe la consulta (deja de responder como el base) y una comilla doble la arregla
    # (vuelve a responder como el base). Eso no depende de contar filas, así que no se pierde por una petición floja.
    comilla, doble = c.enviar(p, v + "'"), c.enviar(p, v + "''")
    if ERROR_SQL.search(comilla.texto) and not ERROR_SQL.search(base.texto):
        return _falla("sql", "alta", titulo, p,
                      f"Una comilla suelta rompe la consulta: «{ERROR_SQL.search(comilla.texto).group(0)[:90]}».",
                      por_que, arreglo, c.repetir(p, v + "'"))
    # Firma por estado (sin comparar cuerpos, que son frágiles): el base responde bien, una comilla suelta lo
    # rompe (≥500), una comilla doble lo arregla (vuelve al estado del base) y un cambio inofensivo (dos letras) NO
    # lo rompe. Lo último distingue «la comilla cierra el texto de un SQL» de «esta ruta se cae con cualquier cosa».
    base_ok = base.estado < 500
    rompe = comilla.estado != base.estado and comilla.estado >= 500
    if base_ok and rompe and doble.estado == base.estado \
            and c.enviar(p, v + "zz").estado == base.estado and c.enviar(p, v + "'").estado == comilla.estado:
        return _falla("sql", "alta", titulo, p,
                      f"Una comilla suelta hace responder {comilla.estado} y una comilla doble vuelve a "
                      f"{base.estado} (un texto normal no lo rompe): la comilla cerró y reabrió la consulta.",
                      por_que, arreglo, c.repetir(p, v + "'"))
    base2 = c.enviar(p, v)
    if _limpio(base, v) == _limpio(base2, v):  # si la página cambia sola, comparar no prueba nada
        a, b = secrets.randbelow(900) + 100, secrets.randbelow(900) + 1100
        pares = [(f"{v}{c1} AND {a}={a}{c2}", f"{v}{c1} AND {a}={b}{c2}", "y")
                 for c1, c2 in (("'", " -- "), ("%'", " -- "), ("", ""), ("')", " -- "))]
        pares += [(f"{v}{c1} OR {a}={a}{c2}", f"{v}{c1} OR {a}={b}{c2}", "o")
                  for c1, c2 in (("'", " -- "), ("", ""))]
        for verdad, mentira, modo in pares:
            r1, r2 = c.enviar(p, verdad), c.enviar(p, mentira)
            l0, l1, l2 = _limpio(base, v), _limpio(r1, verdad), _limpio(r2, mentira)
            if min(r1.estado, r2.estado) < 100 or max(r1.estado, r2.estado) >= 500:
                continue
            # «y»: la verdad no cambia nada y la mentira sí. «o»: al revés.
            igual, distinto = (l1, l2) if modo == "y" else (l2, l1)
            if igual == l0 and distinto != l0 and _limpio(c.enviar(p, verdad), verdad) == l1 \
                    and _limpio(c.enviar(p, mentira), mentira) == l2:
                return _falla("sql", "alta", titulo, p,
                              f"Con «{verdad}» y con «{mentira}» la app responde distinto, dos veces seguidas: la "
                              "base de datos evaluó la condición que mandamos.", por_que, arreglo, c.repetir(p, verdad))
    if rompe:  # la comilla rompe, pero la doble no lo arregló claro: una señal, no una prueba
        return _falla("sql", "alta", "Una comilla suelta rompe la app", p,
                      f"Con una comilla responde {comilla.estado or 'nada'}, distinto del {base.estado} normal: suele "
                      "ser una consulta armada pegando texto, pero no quedó demostrado.", por_que, arreglo,
                      c.repetir(p, v + "'"), "abierta")
    return None


class _Etiquetas(HTMLParser):
    def __init__(self, busca):
        super().__init__()
        self.busca, self.vista = busca, False

    def handle_starttag(self, tag, attrs):
        self.vista = self.vista or tag == self.busca


def xss(c: Cliente, p: Punto) -> dict | None:
    marca = "nx" + secrets.token_hex(4)
    for valor in (f"<{marca}>", f"\"'><{marca}>", f"</script></textarea></title><{marca}>"):
        r = c.enviar(p, valor)
        if marca not in r.texto or "html" not in r.cabeceras.get("content-type", "").lower():
            continue
        lector = _Etiquetas(marca)
        lector.feed(r.texto)
        if lector.vista:
            return _falla("xss", "alta", "La página ejecuta lo que escriba otra persona (XSS)", p,
                          f"Mandamos la etiqueta inventada <{marca}> y la página la puso como etiqueta de verdad.",
                          "Con un enlace preparado, alguien puede correr código en el navegador de tus usuarios y "
                          "robar su sesión.", "Mostrar los datos con la plantilla que escapa sola (Jinja2 con "
                          "autoescape, textContent en JavaScript), sin armar HTML pegando texto.", c.repetir(p, valor))
    return None


def plantilla_y_comando(c: Cliente, p: Punto) -> dict | None:
    a, b = secrets.randbelow(8000) + 1001, secrets.randbelow(8000) + 1001
    producto, base = str(a * b), c.enviar(p, p.valor)
    if producto in base.texto:
        return None
    for valor in (f"{{{{{a}*{b}}}}}", f"${{{a}*{b}}}", f"<%= {a}*{b} %>"):
        if producto in c.enviar(p, valor).texto:
            return _falla("plantilla", "alta", "La app ejecuta lo que le escriban como plantilla", p,
                          f"Mandamos «{valor}» y respondió {producto}: hizo la cuenta.",
                          "Desde ahí se puede llegar a correr programas en el servidor.",
                          "Pasar el dato como variable de la plantilla, nunca como parte de su texto.",
                          c.repetir(p, valor))
    if producto in c.enviar(p, f"{a}*{b}").texto:
        return _falla("codigo", "alta", "La app ejecuta como código lo que le escriban", p,
                      f"Mandamos «{a}*{b}» y respondió {producto}: evaluó el texto.",
                      "Quien escriba ahí puede correr código en el servidor.",
                      "Quitar eval/exec: leer el dato con json.loads o ast.literal_eval, o validar contra una lista.",
                      c.repetir(p, f"{a}*{b}"))
    for valor in (f"{p.valor} & set /a {a}*{b}", f"{p.valor}\" & set /a {a}*{b} & \"", f"{p.valor}; expr {a} \\* {b}"):
        if producto in c.enviar(p, valor).texto:
            return _falla("comando", "alta", "Se pueden correr comandos en el equipo", p,
                          f"Mandamos «{valor}» y respondió {producto}: el sistema corrió la cuenta.",
                          "Es la falla más grave: da el control del equipo donde corre la app.",
                          "Usar subprocess con una lista de argumentos y shell=False.", c.repetir(p, valor))
    return None


def archivos(c: Cliente, p: Punto, canario: dict) -> dict | None:
    n = canario["nombre"]
    for valor in (canario["ruta"], f"../{n}", f"../../{n}", f"../../../{n}", f"..\\..\\{n}", f"....//....//{n}"):
        if canario["texto"] in c.enviar(p, valor).texto:
            return _falla("archivos", "alta", "Se pueden leer archivos del equipo desde la app", p,
                          "Neutron dejó un archivo señuelo fuera de la app y la app devolvió su contenido.",
                          "Con otra ruta entregaría tus llaves, tu base de datos o cualquier documento.",
                          "Resolver la ruta (Path.resolve()) y rechazarla si no queda dentro de la carpeta permitida.",
                          c.repetir(p, valor))
    return None


def direcciones(c: Cliente, p: Punto, trampa: Trampa) -> dict | None:
    ficha = secrets.token_hex(6)
    valor = f"http://127.0.0.1:{trampa.puerto}/{ficha}"
    r = c.enviar(p, valor)
    if ficha in trampa.visitas:
        return _falla("ssrf", "alta", "La app abre cualquier dirección que le den (SSRF)", p,
                      "Le dimos la dirección de un puerto trampa de Neutron y la app entró.",
                      "Sirve para llegar, a través de tu app, a servicios internos que no están a la vista.",
                      "Aceptar solo una lista de sitios conocidos y rechazar direcciones locales o privadas.",
                      c.repetir(p, valor))
    destino = r.cabeceras.get("location", "")
    if 300 <= r.estado < 400 and urlsplit(destino).netloc == f"127.0.0.1:{trampa.puerto}":
        return _falla("redireccion", "media", "Un enlace de tu app puede mandar a otra página", p,
                      f"Le dimos una dirección ajena y respondió {r.estado} hacia ella.",
                      "Sirve para engaños: el enlace parece tuyo y termina en una página falsa.",
                      "Redirigir solo a rutas propias (que empiecen por / y no por //).", c.repetir(p, valor))
    return None


# ---- De la app entera -----------------------------------------------------------------------------------------

_SENSIBLES = (("/.env", re.compile(r"(?m)^\s*[A-Z][A-Z0-9_]+\s*=")), ("/.git/HEAD", re.compile(r"^ref: refs/")),
              ("/.git/config", re.compile(r"\[core\]")), ("/config.yaml", re.compile(r"(?mi)^\s*\w*(key|pass|secret|token)\w*:")),
              ("/requirements.txt", re.compile(r"(?m)^[\w\-]+==\d")), ("/app.py", re.compile(r"(?m)^(import|from) \w+")),
              ("/main.py", re.compile(r"(?m)^(import|from) \w+")), ("/server.js", re.compile(r"require\(|(?m:^import )")),
              ("/database.db", re.compile(r"^SQLite format 3")), ("/db.sqlite3", re.compile(r"^SQLite format 3")))


def expuestos(c: Cliente, extra: list[str]) -> list[dict]:
    salida = []
    lista = list(_SENSIBLES) + [("/" + quote(e), re.compile(r"^SQLite format 3")) for e in extra]
    for ruta, firma in dict(lista).items():
        r = c.crudo(ruta)
        if r.estado == 200 and firma.search(r.texto):
            grave = not ruta.endswith("requirements.txt")
            salida.append(_falla("expuesto", "alta" if grave else "media", f"Cualquiera puede descargar {ruta}", None,
                                 "La app lo entregó y su contenido es el de ese tipo de archivo.",
                                 "Ahí van llaves, datos o el código por dentro.",
                                 "Servir solo una carpeta pública (por ejemplo static/), no la carpeta del proyecto.",
                                 f"GET {ruta}", donde=f"GET {ruta}"))
    return salida


def rutas_estaticas(c: Cliente, paginas: list[str], canario: dict) -> list[dict]:
    """¿La carpeta de archivos (static/) deja salirse con «..»?"""
    carpetas = {"/" + p.strip("/").split("/")[0] for p in paginas if re.search(r"/.+\.\w{2,5}$", p)} | {"/static"}
    for carpeta in sorted(carpetas)[:6]:
        for sube in ("..", "%2e%2e", "..%2f..", "..%5c.."):
            for resto in ("/", "%2f", "/../"):
                ruta = f"{carpeta}/{sube}{resto}{quote(canario['nombre'])}"
                if canario["texto"] in c.crudo(ruta).texto:
                    return [_falla("archivos", "alta", "La carpeta de archivos deja salir a otras carpetas", None,
                                   "Pedimos un archivo señuelo que estaba fuera de esa carpeta y lo entregó.",
                                   "Con otra ruta entregaría tus llaves o tu base de datos.",
                                   "Servir los archivos con lo que trae el framework (StaticFiles, express.static).",
                                   f"GET {ruta}", donde=f"GET {carpeta}/…")]
    return []


def cabeceras(c: Cliente, inicio: Resp, ruta: str) -> list[dict]:
    salida = []
    r = c.pedir("GET", ruta, headers={"Origin": "https://otra-pagina.example"})
    if r.cabeceras.get("access-control-allow-origin") == "https://otra-pagina.example" \
            and r.cabeceras.get("access-control-allow-credentials", "").lower() == "true":
        salida.append(_falla("cors", "alta", "Cualquier página puede usar la sesión de tus usuarios (CORS)", None,
                             "Nos presentamos como otra página y la app aceptó, con sesión incluida.",
                             "Otra web abierta en el mismo navegador puede leer los datos de quien ya entró.",
                             "Poner la lista exacta de páginas permitidas en CORS.", f"GET {ruta} con Origin ajeno",
                             donde=f"GET {ruta}"))
    for galleta in inicio.cabeceras.get_list("set-cookie"):
        nombre, bajas = galleta.split("=", 1)[0], galleta.lower()
        if re.search(r"(?i)sess|auth|token|sid|jwt", nombre) and "httponly" not in bajas:
            salida.append(_falla("cookie", "media", f"La sesión («{nombre}») se puede leer desde JavaScript", None,
                                 "La cookie llega sin HttpOnly.", "Si hay un XSS, se roban la sesión.",
                                 "Crear la cookie con HttpOnly y SameSite=Lax.", f"GET {ruta}", donde=f"GET {ruta}"))
    if "html" in inicio.cabeceras.get("content-type", ""):
        falta = [n for n, t in (("content-security-policy", "Content-Security-Policy"),
                                ("x-content-type-options", "X-Content-Type-Options")) if n not in inicio.cabeceras]
        if falta:
            salida.append(_falla("cabeceras", "baja", "Faltan cabeceras que protegen al navegador", None,
                                 "No llegan: " + ", ".join(falta), "Son una segunda barrera si otra falla.",
                                 "Agregarlas a todas las respuestas (un middleware corto).", f"GET {ruta}",
                                 donde=f"GET {ruta}"))
    return salida


def traza(r: Resp, donde: str) -> dict | None:
    m = TRAZA.search(html.unescape(r.texto))
    if r.estado < 400 or not m:
        return None
    return _falla("depuracion", "media", "Un error muestra el código por dentro", None,
                  f"Respondió {r.estado} con «{m.group(0)[:80]}».",
                  "Enseña rutas, versiones y a veces llaves a quien provoque el error.",
                  "Apagar el modo depuración y responder un mensaje simple; el detalle, a un registro.", donde,
                  donde=donde)
