"""Una IA web como ejecutor de un solo disparo: el peldaño «web/<plataforma>» de la escalera.

Cuando se acaban los cupos (gratis, plan Go, saldo de las APIs), las IAs web con la sesión del dueño siguen
respondiendo (el dueño, 2026-11-10: «no omitas asesores web… si se acaba cupo ellos siguen»). Pero una IA web no
tiene herramientas: no lee ni edita archivos. Neutron le hace de manos:

1. arma UN pedido con el encargo y el contenido de los archivos que el encargo nombra;
2. se lo pregunta por el Navegador de asesores (puente/asesores_web.py: una consulta a la vez, con la sesión
   que el dueño inició a mano; si pide iniciar sesión o aparece un CAPTCHA se detiene);
3. lee los bloques de código de la respuesta: cada uno empieza con «ARCHIVO: <ruta>» y trae el archivo entero;
4. escribe solo los archivos que el encargo nombraba, dentro de la carpeta de la tarea.

Después, como con cualquier ejecutor: la verificación corre, y el diff real y las pruebas deciden (regla 2).

Límites: proyectos que permiten nube (la escalera entera lo exige), nada con forma de secreto en lo que se
manda, y encargos chicos: lo que nombran debe caber en un mensaje. Si no cabe o no nombra archivos, este peldaño
falla enseguida y la escalera sigue.
"""

import re
import time
from pathlib import Path

from . import asesores_web, auditoria, opencode
from .config import CONFIG

PREFIJO = "web/"
MAX_PEDIDO = 24_000      # caracteres del mensaje: lo que una IA web recibe sin cortar ni convertir en adjunto
MAX_ARCHIVO = 400_000    # un archivo devuelto más grande que esto no se escribe
TIEMPO_S = 240           # escribir archivos enteros tarda más que una consulta (90 s)
_RUTA = re.compile(r"(?<![\w./\\-])((?:[\w.-]+[/\\])*[\w.-]+\.[A-Za-z0-9]{1,6})(?![\w/\\-])")
_FUERA = (".git", ".venv", "node_modules", "worktrees", "datos", "__pycache__")

INSTRUCCIONES = """Eres el programador de este encargo. No tienes herramientas: trabaja solo con lo que va aquí.

Devuelve CADA archivo que cambies o crees COMPLETO (no fragmentos, no «…»), cada uno en su propio bloque de código.
Dentro del bloque: la primera línea es «ARCHIVO:» seguido de la ruta relativa; después, el contenido entero del archivo;
y la última línea es exactamente «FIN DEL ARCHIVO».

Solo puedes devolver estos archivos: {permitidos}.
No devuelvas archivos que no cambian. Después de los bloques, una línea «RESUMEN: qué hiciste y qué falta».
"""


def plataforma_de(modelo: str) -> str:
    return modelo[len(PREFIJO):] if modelo.startswith(PREFIJO) else ""


def disponible() -> bool:
    """¿Hay Navegador de asesores en este proceso (la app abierta) y está encendido?"""
    return bool((CONFIG.get("asesores_web") or {}).get("activo")) and asesores_web.registrado() is not None


def archivos_del_encargo(directorio: str, especificacion: str) -> list[str]:
    """Las rutas que el encargo nombra y que caen dentro de la carpeta de la tarea, existan o no (las que no
    existen se pueden crear). Sin llaves, sin .git ni entornos, sin salir de la carpeta."""
    base = Path(directorio).resolve()
    vistas = []
    encargo = especificacion.split("\n\n## Intento anterior")[0]
    # Con «ARCHIVOS PERMITIDOS:» (la plantilla de preparar-encargo) cuentan solo esos: el 2026-12-03 un boceto que
    # decía «no dependas de index.html ni de juego.js» adjuntó los dos (37 KB) y no cupo en la IA web.
    linea = next((l for l in encargo.splitlines() if l.strip().upper().startswith("ARCHIVOS PERMITIDOS:")), "")
    if linea:
        encargo = linea.split(":", 1)[1]
    for crudo in _RUTA.findall(encargo):
        ruta = crudo.replace("\\", "/")
        ruta = ruta[2:] if ruta.startswith("./") else ruta
        partes = ruta.split("/")
        if (not ruta or ruta in vistas or ".." in partes or ruta.startswith("/") or opencode.es_secreto(ruta)
                or any(p in _FUERA for p in partes)):
            continue
        destino = (base / ruta).resolve()
        if not destino.is_relative_to(base):
            continue
        # Un nombre suelto («README.md») vale si existe; uno nuevo debe traer carpeta que exista o ser de la raíz.
        if destino.is_file() or destino.parent.is_dir():
            vistas.append(ruta)
    return vistas


def armar_pedido(directorio: str, especificacion: str, solo_responder: bool = False) -> tuple[str, list[str]]:
    """El mensaje para la IA web y la lista de rutas que puede devolver. ValueError si no hay archivos que
    nombrar, si no cabe o si lo que se mandaría trae algo con forma de secreto."""
    base = Path(directorio).resolve()
    permitidos = archivos_del_encargo(directorio, especificacion)
    encargo = especificacion.split("\n\n## Intento anterior")[0].strip()
    if solo_responder:
        partes = ["Responde en español, claro y al grano, solo con lo que va aquí.\n\n" + encargo]
    else:
        if not permitidos:
            raise ValueError("el encargo no nombra archivos: una IA web no puede buscar en el proyecto")
        partes = [INSTRUCCIONES.format(permitidos=", ".join(permitidos)), "ENCARGO:\n" + encargo]
    for ruta in permitidos:
        archivo = base / ruta
        if not archivo.is_file():
            continue
        try:
            contenido = archivo.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue  # binario o ilegible: no se manda
        if auditoria.buscar_secretos(contenido, ruta):
            raise ValueError(f"{ruta} tiene algo con forma de llave o contraseña: no se manda a una IA web")
        partes.append(f"ARCHIVO ACTUAL: {ruta}\n```\n{contenido}\n```")
    pedido = "\n\n".join(partes)
    if len(pedido) > MAX_PEDIDO:
        raise ValueError(f"el encargo con sus archivos ocupa {len(pedido):,} caracteres y una IA web recibe "
                         f"hasta {MAX_PEDIDO:,}: es para un ejecutor con herramientas".replace(",", "."))
    return pedido, permitidos


_ABRE = re.compile(r"^\s*ARCHIVO:\s*(\S.*?)\s*$")
_CIERRA = re.compile(r"^\s*FIN DEL ARCHIVO\s*$")


def leer_texto(respuesta: str) -> dict[str, str]:
    """{ruta: contenido} del texto de la respuesta: lo que va entre «ARCHIVO: <ruta>» y «FIN DEL ARCHIVO». No
    depende de cómo dibuje la página los bloques de código (2026-11-11: la página nueva de ChatGPT no los pone en
    <pre>, y leerlos del DOM traía también los del propio pedido). Lo que no cierra con «FIN DEL ARCHIVO» no
    cuenta: pudo cortarse."""
    archivos, ruta, lineas = {}, None, []
    for linea in respuesta.replace("\r\n", "\n").split("\n"):
        if ruta is None:
            m = _ABRE.match(linea)
            if m:
                ruta, lineas = m.group(1).replace("\\", "/"), []
                ruta = ruta[2:] if ruta.startswith("./") else ruta
        elif _CIERRA.match(linea):
            cuerpo = [l for l in lineas if l.strip() != "```"]  # una valla que la página no dibujó
            while cuerpo and not cuerpo[0].strip():
                cuerpo.pop(0)
            if cuerpo and cuerpo[0].strip().strip("`").lower() in _ETIQUETAS:
                cuerpo.pop(0)   # la etiqueta del bloque de código que dibuja la página («HTML»), no el archivo
            archivos[ruta] = "\n".join(cuerpo).rstrip("\n") + "\n"
            ruta = None
        elif _ABRE.match(linea):
            # Otro «ARCHIVO:» antes de cerrar: el anterior era un título suelto (2026-12-03, ChatGPT escribió
            # «ARCHIVO: x», luego la etiqueta «HTML» del bloque y otra vez «ARCHIVO: x»). Manda el último.
            ruta, lineas = _ABRE.match(linea).group(1).replace("\\", "/"), []
            ruta = ruta[2:] if ruta.startswith("./") else ruta
        else:
            lineas.append(linea)
    return archivos


_ETIQUETAS = {"html", "css", "js", "javascript", "ts", "typescript", "python", "py", "json", "md", "markdown",
              "text", "plaintext", "txt", "bash", "sh", "powershell", "ps1", "yaml", "yml", "toml", "xml", "svg",
              "jsx", "tsx", "sql", "bat", "cmd", "ini"}


def leer_bloques(bloques: list[str]) -> dict[str, str]:
    """{ruta: contenido} de los bloques que empiezan con «ARCHIVO: <ruta>». El último de cada ruta gana."""
    archivos = {}
    for bloque in bloques:
        primera, _, resto = bloque.lstrip("\n").partition("\n")
        m = re.match(r"\s*ARCHIVO(?: ACTUAL)?:\s*(.+?)\s*$", primera)
        if m and not primera.strip().startswith("ARCHIVO ACTUAL"):
            ruta = m.group(1).replace("\\", "/")
            archivos[ruta[2:] if ruta.startswith("./") else ruta] = resto if resto.endswith("\n") else resto + "\n"
    return archivos


def escribir(directorio: str, archivos: dict[str, str], permitidos: list[str]) -> tuple[list[str], list[str]]:
    """Escribe los archivos devueltos que estaban permitidos. Devuelve (escritos, rechazados con su motivo)."""
    base = Path(directorio).resolve()
    escritos, rechazados = [], []
    for ruta, contenido in archivos.items():
        destino = (base / ruta).resolve()
        if ruta not in permitidos:
            rechazados.append(f"{ruta} (el encargo no lo nombraba)")
        elif not destino.is_relative_to(base) or opencode.es_secreto(ruta):
            rechazados.append(f"{ruta} (fuera de la carpeta o archivo de llaves)")
        elif len(contenido) > MAX_ARCHIVO or not contenido.strip():
            rechazados.append(f"{ruta} (vacío o demasiado grande)")
        elif "…" in contenido and destino.is_file() and len(contenido) < 0.5 * len(destino.read_text(encoding="utf-8", errors="replace")):
            rechazados.append(f"{ruta} (llegó recortado con «…»: no es el archivo completo)")
        else:
            destino.parent.mkdir(parents=True, exist_ok=True)
            # Con los finales de línea que tenía (un .bat o un .ps1 no deben cambiar de CRLF a LF).
            crlf = destino.is_file() and b"\r\n" in destino.read_bytes()
            texto = contenido.replace("\r\n", "\n")
            destino.write_text(texto, encoding="utf-8", newline="\r\n" if crlf else "\n")
            escritos.append(ruta)
    return escritos, rechazados


def ejecutar(directorio: str, especificacion: str, modelo: str, proyecto: str = "", al_evento=lambda texto: None,
             solo_responder: bool = False, navegador=None) -> dict:
    """Mismo resultado que opencode.ejecutar, para que el Laboratorio lo trate igual."""
    inicio = time.time()
    plataforma = plataforma_de(modelo)
    nav = navegador or asesores_web.registrado()
    if nav is None:
        raise RuntimeError("el Navegador de asesores vive en la app de Neutron: ábrela para usar una IA web")
    pedido, permitidos = armar_pedido(directorio, especificacion, solo_responder)
    al_evento(f"pedido a {plataforma} (web): {len(pedido):,} caracteres".replace(",", ".")
              + ("" if solo_responder else f" · puede devolver {', '.join(permitidos)}"[:200]))
    tiempo = float((CONFIG.get("asesores_web") or {}).get("tiempo_codigo_s", TIEMPO_S))
    respuesta = nav.preguntar(plataforma, pedido, proyecto, tiempo_max_s=tiempo)
    resumen = respuesta.strip()
    escritos, rechazados = [], []
    if not solo_responder:
        archivos = leer_texto(respuesta)
        al_evento(f"{plataforma} respondió: {len(archivos)} archivo(s)")
        escritos, rechazados = escribir(directorio, archivos, permitidos)
        for ruta in escritos:
            al_evento(f"escribió {Path(ruta).name}")
        m = re.search(r"RESUMEN:\s*(.+)", respuesta, re.S)
        resumen = (m.group(1).strip()[:1500] if m else "") or f"{plataforma} devolvió {len(escritos)} archivo(s)."
        if rechazados:
            resumen += "\nNo se escribieron: " + "; ".join(rechazados)
    error = None if (solo_responder and resumen) or escritos else (
        "la IA web no devolvió ningún archivo en el formato pedido" + (": " + "; ".join(rechazados) if rechazados else ""))
    return {"sesion": None, "abortada": False, "motivo_aborto": "", "error": error, "presupuesto_agotado": False,
            "contadores": {}, "segundos": round(time.time() - inicio), "resumen_ejecutor": resumen,
            "tokens_entrada": len(pedido) // 4, "tokens_salida": len(respuesta) // 4, "costo_usd": 0.0,
            **(opencode.cambios(directorio) if not solo_responder else {"archivos": [], "stat": "", "diff": ""})}
