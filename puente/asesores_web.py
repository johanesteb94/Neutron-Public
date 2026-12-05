"""Navegador de asesores dentro de la app de escritorio de Neutron.

ChatGPT, DeepSeek, Gemini y Mistral (o las que no tengan API) corren en las pestañas del
Navegador de asesores (puente/pestanas.py), con la sesión que el dueño inicia a mano una vez.
Así Claude u OpenCode pueden preguntarles y leer la respuesta por MCP, sin el navegador de
Claude: la app escribe la pregunta como un teclado, espera a que termine y lee el texto (los
fragmentos de JavaScript medidos están en skill/ias-web/plataformas.md).

Reglas de hierro:
- una consulta a la vez, y al menos ``ritmo_s`` entre dos consultas a la misma plataforma;
- si la página pide iniciar sesión o aparece un CAPTCHA, se detiene y avisa al dueño:
  Neutron nunca escribe contraseñas ni resuelve verificaciones;
- nunca un proyecto ``solo_local``: la pregunta pasa por ``privacidad.exigir_nube``;
- apagado por defecto (``asesores_web.activo`` en false): el paquete para la comunidad no
  consulta sitios web ajenos; cada dueño lo enciende en su equipo.yaml.

El objeto ``ventanas`` es el adaptador (en la app real, pywebview; en las pruebas, uno
falso). Debe ofrecer:
- ``abrir(plataforma)``: abre o muestra la ventana de esa plataforma;
- ``ejecutar(plataforma, javascript) -> str``: evalúa el JS en esa ventana y devuelve el texto;
- opcionales: ``escribir(plataforma, selector, texto)`` (como un teclado; si no, se escribe con
  JavaScript) y ``abrir_todas()``. Si algo no contesta a tiempo lanza TimeoutError: nunca se cuelga.
"""

import json
import random
import re
import threading
import time
import unicodedata
from datetime import date, datetime
from pathlib import Path

import yaml

from .config import BANDEJA, CONFIG, DATOS, RAIZ
from . import escritura_segura, latido
from .privacidad import EQUIPO_YAML, exigir_nube
from .registro import conectar, registrar_consulta

# Ritmo y tiempos. Se pueden ajustar en config/orquestador.yaml (asesores_web.*).
RITMO_S = 20.0      # entre dos consultas a la misma plataforma
INTERVALO_S = 2.0   # cada cuánto se pregunta «¿terminó?»
TIEMPO_MAX_S = 90   # tiempo máximo de una consulta
IGUAL_S = 8.0       # si la respuesta nueva es idéntica a la anterior, se acepta tras este tiempo sin cambios
PARADO_S = 6.0      # si el texto deja de crecer este tiempo, se acepta aunque siga el botón «Detener»
# Diagnóstico cuando el lector no encuentra nada: largo del texto y su final (2026-11-11).
JS_PAGINA = """/* asesores-web: pagina */
(function(){
  var t = document.body ? (document.body.innerText || "") : "";
  return t.length + " caracteres, termina en «" + t.slice(-160).replace(/\\s+/g, " ") + "»";
})();"""
ESTABLE_S = 12.0    # respaldo sin selectores: si el texto nuevo no cambia y ya no hay botón de detener, se acepta tras este tiempo
ESPERA_CUADRO_S = 15.0  # la pestaña tarda en cargar: se espera al cuadro antes de decir que no está
# Un aviso de la página no es una respuesta: no se guarda como si lo fuera (ChatGPT, 2026-10-30).
AVISO_DE_ERROR = re.compile(r"no se pudo cargar esta respuesta|algo salió mal|something went wrong", re.I)

# 2026-11-11, en vivo: la primera pregunta tras abrir el navegador quedó en una página corta que pedía «vuelve a
# enviar» y Neutron esperó los 90 s enteros. Se detecta mientras espera y se intenta UNA vez más.
REENVIO_DESDE_S = 8.0
JS_PIDE_REENVIO = r"""/* asesores-web: reenvio */
(function(){
  var t = document.body ? (document.body.innerText || "") : "";
  return /vuelve a enviar|volver a enviar|vuelve a intentarlo|algo sali[oó] mal|error de red|something went wrong|try again|regenerate|network error/i.test(t.slice(-1200)) ? "1" : "";
})();"""
JS_REINTENTAR = r"""/* asesores-web: reintentar */
(function(){
  var b = Array.prototype.find.call(document.querySelectorAll("button"), function(x){
    return /^\s*(reintentar|volver a intentar|vuelve a intentarlo|regenerar|retry|try again|regenerate)\s*$/i.test(x.innerText || x.getAttribute("aria-label") || "");
  });
  if (!b) return "";
  b.click();
  return "1";
})();"""


ENVIO_S = 2.0
# Escribir y enviar, UNO a la vez entre TODAS las plataformas (2026-12-04): el teclado de CDP (Input.insertText y el
# Enter) va al elemento con foco, y una consulta a Gemini que empezó mientras una tarea escribía 4,4 mil caracteres en
# ChatGPT dejó ese mensaje escrito sin enviar (el dueño lo envió a mano; Neutron esperó 240 s y culpó a ChatGPT).
# Solo cubre escribir y confirmar el envío (segundos): la espera de la respuesta sigue en paralelo.
_ESCRITURA = threading.Lock()
JS_ENVIAR = r"""/* asesores-web: enviar */
(function(){
  var b = Array.prototype.find.call(document.querySelectorAll("button"), function(x){
    var t = (x.getAttribute("aria-label") || "") + " " + (x.getAttribute("data-testid") || "") + " " + (x.innerText || "");
    return !x.disabled && /enviar|send|submit/i.test(t) && !/detener|stop/i.test(t);
  });
  if (!b) return "";
  b.click();
  return "1";
})();"""


def _js_quedo(plataforma: str, muestra: str) -> str:
    """JS que dice "1" si el cuadro de la plataforma todavía contiene el mensaje (no se envió)."""
    return ("/* asesores-web: quedo */\n(function(){var m=%s;return Array.prototype.some.call("
            "document.querySelectorAll(%s),function(b){var t=(b.value||b.innerText||'').replace(/\\s+/g,' ');"
            "return t.indexOf(m)>=0;})?'1':'';})();" % (json.dumps(muestra), json.dumps(PLATAFORMAS[plataforma]["cuadro"])))


class _PideReenvio(RuntimeError):
    """La página pide volver a enviar o mostró un error en vez de la respuesta."""


# Cortesía (el dueño, 2026-11-11): los agentes se presentan y escriben con amabilidad. Es lo que se espera de quien
# pide ayuda y hace que los mensajes no parezcan de un robot (menos riesgo de bloqueo). Se alterna para no repetir
# siempre la misma frase. El nombre sale de `persona:` en equipo.yaml de cada equipo; el código no lleva nombres
# ni datos del dueño (regla 5) y, sin persona configurada, el saludo es neutro.
PETICIONES = ("¿Me ayudas con esto, por favor?", "Te agradecería mucho tu ayuda con lo siguiente:",
              "Quisiera pedirte una mano con esto:")
DESPEDIDAS = ("¡Muchas gracias por tu ayuda!", "Mil gracias de antemano 🙂", "Gracias por tu tiempo, de verdad.")


def saludos() -> tuple[str, ...]:
    """Las presentaciones de Neutron, con el nombre de `persona:` si está configurado (o neutras si no)."""
    nombre = str(CONFIG.get("persona") or "").strip()[:40]
    if not nombre:
        return ("¡Hola! Soy Neutron, un asistente de proyectos de software.",
                "Hola, ¿qué tal? Te escribe Neutron, un asistente de proyectos.",
                "¡Buen día! Soy Neutron, un asistente de proyectos, y me vendría muy bien tu ayuda.")
    return (f"¡Hola! Soy Neutron, un asistente que ayuda a {nombre} con sus proyectos de software.",
            f"Hola, ¿qué tal? Te escribe Neutron, el asistente de proyectos de {nombre}.",
            f"¡Buen día! Soy Neutron; acompaño a {nombre} en sus proyectos y me vendría muy bien tu ayuda.")


def con_cortesia(pregunta: str, eleccion=random.choice) -> str:
    """La pregunta con saludo, presentación y agradecimiento (si asesores_web.cortesia no está en false)."""
    if not _config_asesores().get("cortesia", True):
        return pregunta
    return f"{eleccion(saludos())} {eleccion(PETICIONES)}\n\n{pregunta.strip()}\n\n{eleccion(DESPEDIDAS)}"

# Reloj y espera inyectables: las pruebas usan uno simulado.
_reloj = time.monotonic
_dormir = time.sleep

# Cómo detectar que la página pide iniciar sesión o un CAPTCHA. Común a todas las
# plataformas. Devuelve "login", "captcha" o "" (nada que bloquee).
JS_ESTADO = """/* asesores-web: estado */
(function(){
  if (document.querySelector('input[type="password"]')) return "login";
  var u = (location.href || "");
  if (/(login|signin|auth)/i.test(u)) return "login";
  if (document.querySelector('iframe[src*="captcha"], iframe[src*="recaptcha"], iframe[src*="hcaptcha"], [class*="captcha"]')) return "captcha";
  var t = document.body ? (document.body.innerText || "") : "";
  if (/(verify you are human|captcha|comprueba que eres humano|verificación humana)/i.test(t)) return "captcha";
  // Sin cuadro donde escribir y con un botón de entrar: es la portada de alguien sin sesión (Le Chat,
  // medido 2026-10-28). ChatGPT sin sesión sí trae el cuadro: ahí se puede preguntar.
  if (!document.querySelector('textarea, [contenteditable="true"]')) {
    var entrar = Array.prototype.some.call(document.querySelectorAll('a, button'), function(b){
      return /^\\s*(iniciar sesi[oó]n|inicia sesi[oó]n|acceder|entrar|log ?in|sign ?in)\\s*$/i.test(b.innerText || "");
    });
    if (entrar) return "login";
  }
  return "";
})();"""

# Cómo saber si la página sigue ocupada: hay un botón de detener/stop/cancelar. Común a todas las
# plataformas y sin depender de selectores concretos. Devuelve "1" si hay alguno.
JS_OCUPADO = """/* asesores-web: ocupado */
(function(){
  var ocupado = Array.prototype.some.call(document.querySelectorAll('button'), function(b){
    return /detener|stop|cancelar/i.test((b.getAttribute('aria-label') || "") + " " +
      (b.getAttribute('title') || "") + " " + (b.getAttribute('data-testid') || ""));
  });
  return ocupado ? "1" : "";
})();"""

# Marca la pregunta en la página para que la plantilla genérica sepa qué texto es la respuesta
# (window.__neutronMuestra). Inofensivo para las plataformas que no lo usan: solo deja una
# variable en la página. El %s se rellena con el mensaje (json.dumps) al usarlo.
JS_MARCAR = "/* asesores-web: marcar */ window.__neutronMuestra = %s; ''"

# ¿Esta página es Open WebUI? Se usa al probar un asesor genérico del usuario: si lo es, se
# cambia su tipo a la plantilla medida (mejor lectura). Devuelve "1" si está #chat-input y el
# título dice «Open WebUI» (o hay .chat-assistant).
JS_ES_OPEN_WEBUI = """/* asesores-web: es open webui */
(function(){
  var c = document.querySelector('#chat-input');
  if (!c) return "";
  var t = document.title || "";
  return (/Open WebUI/i.test(t) || document.querySelector('.chat-assistant')) ? "1" : "";
})();"""

# Cómo escribir y enviar en un cuadro contenteditable. Se rellena con __CUADRO__
# (selector del cuadro) y __TEXTO__ (la pregunta). Comentado y fácil de ajustar.
JS_ESCRIBIR = """/* asesores-web: escribir */
// __NOMBRE__ — medido en skill/ias-web/plataformas.md. Si la página cambia, ajusta el selector.
(function(){
  var box = document.querySelector(__CUADRO__);
  if (!box) return "no-box";
  box.focus();
  var texto = __TEXTO__;
  // 1) Escribir en el contenteditable: execCommand; si no funciona, eventos de input.
  var ok = false;
  try { ok = document.execCommand("insertText", false, texto); } catch (e) { ok = false; }
  if (!ok) {
    box.textContent = texto;
    box.dispatchEvent(new InputEvent("input", {bubbles: true, inputType: "insertText", data: texto}));
  }
  // 2) Enviar: Enter. Si esta plataforma envía con un botón, cambia aquí por un clic en él.
  box.dispatchEvent(new KeyboardEvent("keydown", {key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true}));
  box.dispatchEvent(new KeyboardEvent("keyup", {key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true}));
  return "";
})();"""


def _js_escribir(plataforma: str, pregunta: str) -> str:
    conf = PLATAFORMAS[plataforma]
    return (JS_ESCRIBIR
            .replace("__NOMBRE__", conf["nombre"])
            .replace("__CUADRO__", json.dumps(conf["cuadro"]))
            .replace("__TEXTO__", json.dumps(pregunta, ensure_ascii=False)))


def _config_asesores() -> dict:
    """La sección asesores_web de la config (o {} si no está, p. ej. el paquete comunitario)."""
    return CONFIG.get("asesores_web") or {}


# Cada plataforma: url, nombre, y los fragmentos de JavaScript para escribir, saber que
# terminó y leer la última respuesta. ChatGPT y DeepSeek vienen medidos (plataformas.md);
# Gemini y Mistral quedan «experimental: selectores por medir».
PLATAFORMAS = {
    "chatgpt": {
        "nombre": "ChatGPT",
        "url": "https://chatgpt.com/",
        "experimental": False,
        # Cuadro accesible «Pregunta a ChatGPT» (medido 2026-10-26). contenteditable.
        "cuadro": 'div[contenteditable="true"], textarea, [role="textbox"]',
        # Los atributos cambian cada pocos días (data-message-author-role se fue el 2026-10-26 y
        # data-talvt-turn-state el 2026-10-28): se lee por el TEXTO, que es lo estable. Medido en vivo
        # el 2026-10-28 desde el Navegador de asesores: «Dijiste: … ChatGPT dijo: … ChatGPT es IA y
        # puede cometer errores.», y mientras escribe hay un botón «Detener».
        "terminado": """/* asesores-web: terminado */
(function(){
  var t = "";
  [document.querySelector("main"), document.body].some(function(n){
    t = n ? (n.innerText || "") : "";
    return /ChatGPT (dijo|said):/.test(t);
  });
  if (!/ChatGPT (dijo|said):/.test(t)) {
    // Sin las etiquetas de texto: por estructura, si existe.
    var a = document.querySelectorAll('[data-message-author-role="assistant"]');
    if (!a.length) return "";
    t = "ChatGPT dijo:";
  }
  var yo = Math.max(t.lastIndexOf("Dijiste:"), t.lastIndexOf("You said:"));
  var el = Math.max(t.lastIndexOf("ChatGPT dijo:"), t.lastIndexOf("ChatGPT said:"));
  if (el < 0 || el < yo) return "";  // aún no hay respuesta a la última pregunta
  var detener = Array.prototype.some.call(document.querySelectorAll("button"), function(b){
    return /detener|stop/i.test((b.getAttribute("aria-label") || "") + " " + (b.getAttribute("data-testid") || ""));
  });
  return detener ? "" : "1";
})();""",
        "leer": """/* asesores-web: leer */
(function(){
  var t = "";
  [document.querySelector("main"), document.body].some(function(n){
    t = n ? (n.innerText || "") : "";
    return /ChatGPT (dijo|said):/.test(t);
  });
  var i = Math.max(t.lastIndexOf("ChatGPT dijo:"), t.lastIndexOf("ChatGPT said:"));
  if (i < 0) {
    var a = document.querySelectorAll('[data-message-author-role="assistant"]');
    return a.length ? (a[a.length - 1].innerText || "").trim() : "";
  }
  var s = t.slice(i).replace(/^ChatGPT (dijo|said):/, "");
  var j = s.search(/ChatGPT (es IA y )?puede cometer errores|ChatGPT can make mistakes/);
  if (j >= 0) s = s.slice(0, j);
  // 2026-10-30 y 2026-11-12: a veces cierra con una encuesta de la página («¿Te fue útil?», «¿Te gusta esta
  // personalidad?»); no es parte de la respuesta. Y mientras piensa solo se ve «ChatGPT» o «Pensando…»: eso
  // todavía no es respuesta (se tomaba como la respuesta de una pregunta larga).
  s = s.replace(/\\s*¿Te (fue útil|gusta esta personalidad)[^\\n]*\\s*$/, "").trim();
  return /^(ChatGPT|Pensando[^\\n]*|Thinking[^\\n]*|Razonando[^\\n]*)?$/i.test(s) ? "" : s;
})();""",
    },
    "deepseek": {
        "nombre": "DeepSeek",
        "url": "https://chat.deepseek.com/",
        "experimental": False,
        # Cuadro accesible «Mensaje a DeepSeek» (medido 2026-10-23).
        "cuadro": 'textarea, div[contenteditable="true"], [role="textbox"]',
        "terminado": """/* asesores-web: terminado */
(function(){
  // Medido 2026-10-30: ya no hay clases copy ni regenerate. Terminó cuando el último mensaje
  // visible tiene .ds-markdown y un botón «Leer en voz alta» / «Read aloud».
  var items = document.querySelector('.ds-virtual-list-visible-items');
  if (!items || !items.children.length) return "";
  var ult = items.children[items.children.length - 1];
  if (!ult.querySelector('.ds-markdown')) return "";
  var boton = Array.prototype.some.call(ult.querySelectorAll('button, [role="button"]'), function(b){
    return /Leer en voz alta|Read aloud/i.test((b.getAttribute('aria-label') || "") + " " +
      (b.getAttribute('title') || "") + " " + (b.innerText || ""));
  });
  return boton ? "1" : "";
})();""",
        "leer": """/* asesores-web: leer */
(function(){
  // Medido: get_page_text NO trae los mensajes; la lista es virtual. Se lee el último visible.
  var items = document.querySelector(".ds-virtual-list-visible-items");
  if (!items || !items.children.length) return "";
  return items.children[items.children.length - 1].innerText || "";
})();""",
    },
    "gemini": {
        "nombre": "Gemini",
        "url": "https://gemini.google.com/app",
        # Medido en vivo el 2026-10-28 (sin sesión: deja preguntar): «Tú dijiste … Gemini dijo …», un
        # botón «Detener respuesta» mientras escribe y la respuesta en <model-response>. Ojo: «Copiar
        # instrucción» (copia la pregunta) aparece enseguida; no sirve para saber que terminó.
        "experimental": False,
        "cuadro": 'div[contenteditable="true"], textarea, [role="textbox"]',
        "terminado": """/* asesores-web: terminado */
(function(){
  // Medido 2026-10-30: terminó cuando hay <model-response> y no menos que <user-query>, y ningún
  // botón dice «detener respuesta»/«stop response». No dependemos de los textos («Has dicho»/«Tú
  // dijiste») porque cambian según haya sesión o no.
  var mr = document.querySelectorAll('model-response');
  var uq = document.querySelectorAll('user-query');
  if (!mr.length || mr.length < uq.length) return "";
  var detener = Array.prototype.some.call(document.querySelectorAll('button'), function(b){
    return /detener respuesta|stop response/i.test(b.getAttribute('aria-label') || "");
  });
  return detener ? "" : "1";
})();""",
        "leer": """/* asesores-web: leer */
(function(){
  var m = document.querySelectorAll("model-response");
  if (!m.length) return "";
  return (m[m.length - 1].innerText || "").replace(/^\\s*Gemini (dijo|ha dicho|said)\\s*/, "").trim();
})();""",
    },
    "mistral": {
        "nombre": "Mistral (Le Chat)",
        "url": "https://chat.mistral.ai/chat",
        "experimental": False,
        # Medido 2026-10-27 (Le Chat ahora se llama «Vibe»; /chat redirige a /work): el cuadro
        # es un ProseMirror «Escribe / para acceso rápido» y se envía con Enter.
        "cuadro": '.ProseMirror[contenteditable="true"], div[contenteditable="true"], textarea',
        "terminado": """/* asesores-web: terminado */
(function(){
  // Medido 2026-10-27: cada mensaje lleva data-message-author-role (user/assistant). Terminó
  // cuando el último es del asistente y ya no está el botón «Detener generación».
  var m = document.querySelectorAll('[data-message-author-role]');
  if (!m.length || m[m.length - 1].getAttribute('data-message-author-role') !== 'assistant') return "";
  var b = Array.prototype.some.call(document.querySelectorAll('button'), function(x){
    return /Detener generación|Stop generat/i.test(x.getAttribute('aria-label') || x.innerText || "");
  });
  return b ? "" : "1";
})();""",
        "leer": """/* asesores-web: leer */
(function(){
  // Medido 2026-10-27: el innerText del último mensaje del asistente, sin el «Reflexión durante Ns».
  // 2026-10-30: el mensaje trae la hora al final (15:04): se quita.
  var a = document.querySelectorAll('[data-message-author-role="assistant"]');
  if (!a.length) return "";
  return (a[a.length - 1].innerText || "").replace(/^\\s*Reflexión durante[^\\n]*\\n+/, "")
    .replace(/\\s*\\d{1,2}:\\d{2}\\s*$/, "").trim();
})();""",
    },
}


# Plataformas propias de cada equipo (asesores_web.extra en equipo.yaml): una instancia de Open WebUI, como la de una
# universidad o una empresa. El código solo trae la plantilla; el nombre y la dirección viven en equipo.yaml de ese
# equipo (regla 5: nada personal en el código). Medido en Open WebUI el 2026-11-17: el cuadro es #chat-input (un
# ProseMirror que envía con Enter), cada respuesta va en .chat-assistant y, al terminar, debajo aparece «Regenerar».
OPEN_WEBUI = {
    "experimental": False,
    "cuadro": '#chat-input, div[contenteditable="true"], textarea',
    "terminado": """/* asesores-web: terminado */
(function(){
  var a = document.querySelectorAll('.chat-assistant');
  if (!a.length) return "";
  var u = document.querySelectorAll('.chat-user');
  if (u.length && a.length < u.length) return "";
  var ult = a[a.length - 1];
  var listo = Array.prototype.some.call(ult.parentElement.parentElement.querySelectorAll('button'), function(b){
    return /regenerar|regenerate/i.test((b.getAttribute('aria-label') || "") + " " + (b.innerText || ""));
  });
  var detener = Array.prototype.some.call(document.querySelectorAll('button'), function(b){
    return /detener|stop/i.test((b.getAttribute('aria-label') || "") + " " + (b.getAttribute('title') || ""));
  });
  return listo && !detener ? "1" : "";
})();""",
    "leer": """/* asesores-web: leer */
(function(){
  var a = document.querySelectorAll('.chat-assistant');
  if (!a.length) return "";
  var ult = a[a.length - 1];
  var c = ult.querySelector('#response-content-container') || ult;
  return (c.innerText || "").trim();
})();""",
}
# Plantilla GENÉRICA: sirve para casi cualquier chat web que el dueño quiera agregar (nombre + URL).
# No sabe cuándo terminó (se acepta por estabilidad, que ya existe en _esperar_respuesta) ni conoce
# selectores propios: escribe en el primer cuadro visible y lee el texto que aparece DESPUÉS de la
# pregunta marcada con window.__neutronMuestra (JS_MARCAR).
GENERICO = {
    "experimental": True,
    "cuadro": 'textarea:not([type=search]):not([readonly]), div[contenteditable="true"], [role="textbox"]',
    "terminado": """/* asesores-web: terminado */
(function(){ return ""; })();""",
    "leer": """/* asesores-web: leer */
(function(){
  var muestra = window.__neutronMuestra;
  if (!muestra) return "";
  var cuerpo = document.body ? (document.body.innerText || "") : "";
  // Se busca en el texto con los espacios normalizados (así está la muestra), pero se recorta el ORIGINAL, que
  // conserva los saltos de línea: «mapa» lleva cada posición normalizada a su posición original.
  var norm = "", mapa = [], blanco = false;
  for (var k = 0; k < cuerpo.length; k++) {
    if (/\\s/.test(cuerpo[k])) { if (!blanco) { norm += " "; mapa.push(k); } blanco = true; }
    else { norm += cuerpo[k]; mapa.push(k); blanco = false; }
  }
  var i = norm.lastIndexOf(muestra);
  if (i < 0) return "";
  var fin = i + muestra.length;
  var texto = cuerpo.slice(fin < mapa.length ? mapa[fin] : cuerpo.length);
  // Quita las últimas líneas que son botones típicos, no parte de la respuesta.
  var lineas = texto.trim().split(/\\n+/);
  var botones = /^(copiar|copy|regenerar|regenerate|me gusta|like)\\s*$/i;
  while (lineas.length && botones.test(lineas[lineas.length - 1].replace(/\\s+/g, " ").trim())) {
    lineas.pop();
  }
  return lineas.join("\\n").trim();
})();""",
}
TIPOS = {"open_webui": OPEN_WEBUI, "generico": GENERICO}


def _extras(conf: dict) -> dict:
    """Las plataformas de asesores_web.extra: {clave: {nombre, url, tipo}}. Solo https y tipos conocidos; lo
    demás se ignora (una config mal escrita no debe tumbar el navegador de asesores)."""
    salida = {}
    for clave, v in ((conf or {}).get("extra") or {}).items():
        if not isinstance(v, dict) or not re.fullmatch(r"[a-z0-9_-]{2,30}", str(clave)) or clave in PLATAFORMAS:
            continue
        url, tipo = str(v.get("url") or ""), str(v.get("tipo") or "open_webui")
        if not url.startswith("https://") or tipo not in TIPOS:
            continue
        salida[clave] = {**TIPOS[tipo], "nombre": str(v.get("nombre") or clave)[:40], "url": url}
    return salida


PLATAFORMAS.update(_extras(CONFIG.get("asesores_web") or {}))


# ---- Asesores del dueño (datos/asesores.json) ---------------------------------------------
# Una persona puede agregar la IA web que usa (nombre + URL) sin tocar el código: se guarda en
# datos/asesores.json (no en el código ni en la config) y se carga en PLATAFORMAS al importar.

def _clave_de(nombre: str) -> str:
    """Una clave estable a partir del nombre: minúsculas, sin acentos ni espacios, [a-z0-9_-], 2-30."""
    s = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9_-]+", "-", s).strip("-_")
    s = s[:30]
    return s if len(s) >= 2 else "asesor"


def _guardar_asesores(lista: list) -> None:
    """Escritura atómica: .tmp y replace, para no dejar un archivo a medio escribir."""
    DATOS.mkdir(parents=True, exist_ok=True)
    destino = DATOS / "asesores.json"
    tmp = DATOS / "asesores.json.tmp"
    tmp.write_text(json.dumps(lista, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(destino)


def _registrar_plataforma(clave: str, nombre: str, url: str, tipo: str, cuadro: str = "") -> None:
    """Pone un asesor en PLATAFORMAS en vivo (plantilla del tipo, nombre, url y experimental)."""
    PLATAFORMAS[clave] = {**TIPOS[tipo], "nombre": nombre, "url": url, "experimental": True}
    if cuadro:
        PLATAFORMAS[clave]["cuadro"] = cuadro


def asesores_usuario() -> list[dict]:
    """Los asesores del dueño guardados en datos/asesores.json (lista vacía si no existe o está dañado)."""
    archivo = DATOS / "asesores.json"
    if not archivo.exists():
        return []
    try:
        datos = json.loads(archivo.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError, ValueError):
        return []
    if not isinstance(datos, list):
        return []
    return [d for d in datos if isinstance(d, dict)]


def _claves_ocupadas() -> set:
    """Las claves que ya existen: las de PLATAFORMAS más las del archivo (por si quedó alguna sin cargar)."""
    return set(PLATAFORMAS) | {a.get("clave") for a in asesores_usuario() if a.get("clave")}


def agregar_asesor(nombre: str, url: str, tipo: str = "generico", cuadro: str = "") -> dict:
    """Agrega un asesor del dueño y lo deja listo en PLATAFORMAS. Devuelve la entrada guardada."""
    nombre = str(nombre).strip()
    if not nombre or len(nombre) > 40:
        raise ValueError("El nombre debe tener entre 1 y 40 caracteres.")
    url = str(url).strip()
    if not url.startswith("https://") or " " in url or len(url) > 300:
        raise ValueError("La dirección debe empezar con https://, sin espacios y con menos de 300 caracteres.")
    if tipo not in TIPOS:
        raise ValueError("El tipo no es conocido (usa «generico» u «open_webui»).")

    base = _clave_de(nombre)[:27]  # deja sitio para el sufijo -2, -3…
    ocupadas = _claves_ocupadas()
    clave, n = base, 2
    while clave in ocupadas:
        clave = f"{base}-{n}"
        n += 1

    entrada = {"clave": clave, "nombre": nombre, "url": url, "tipo": tipo}
    if cuadro:
        entrada["cuadro"] = str(cuadro)

    lista = asesores_usuario()
    lista.append(entrada)
    _guardar_asesores(lista)
    _registrar_plataforma(clave, nombre, url, tipo, cuadro)
    return entrada


def quitar_asesor(clave: str) -> bool:
    """Quita solo asesores del dueño (nunca chatgpt, deepseek, gemini, mistral ni los de la config)."""
    lista = asesores_usuario()
    if not any(a.get("clave") == clave for a in lista):
        return False
    _guardar_asesores([a for a in lista if a.get("clave") != clave])
    PLATAFORMAS.pop(clave, None)
    return True


def cambiar_tipo(clave: str, tipo: str) -> None:
    """Cambia el tipo de un asesor del dueño, en el archivo y en PLATAFORMAS."""
    if tipo not in TIPOS:
        raise ValueError("El tipo no es conocido (usa «generico» u «open_webui»).")
    lista = asesores_usuario()
    for a in lista:
        if a.get("clave") == clave:
            a["tipo"] = tipo
            _guardar_asesores(lista)
            _registrar_plataforma(clave, str(a.get("nombre") or clave), str(a.get("url") or ""),
                                  tipo, str(a.get("cuadro") or ""))
            return
    raise ValueError("Ese asesor no es tuyo (no está en datos/asesores.json).")


def encender(archivo: Path | None = None) -> None:
    """Enciende el navegador de asesores EN ESTE EQUIPO: `asesores_web.activo: true` en equipo.yaml (2026-12-02: en un
    equipo recién instalado no hay equipo.yaml, venía apagado y el panel escondía la tarjeta sin decir cómo
    encenderlo). Solo cambia esa línea (o agrega el bloque al final); lo demás y sus comentarios quedan igual. Vale al
    momento: activo() lee CONFIG en cada llamada."""
    archivo = archivo or EQUIPO_YAML
    crudo = archivo.read_bytes() if archivo.is_file() else b""
    texto = crudo.decode("utf-8-sig").replace("\r\n", "\n")
    antes = yaml.safe_load(texto) or {}
    if not isinstance(antes, dict) or not isinstance(antes.get("asesores_web") or {}, dict):
        raise RuntimeError("equipo.yaml no tiene la forma esperada; no se cambió nada.")
    lineas = texto.splitlines()
    i = next((j for j, linea in enumerate(lineas) if re.match(r"asesores_web\s*:\s*(#.*)?$", linea)), None)
    if i is None:
        while lineas and not lineas[-1].strip():
            lineas.pop()
        lineas += ([""] if lineas else []) + ["asesores_web:", "  activo: true  # lo encendió la persona desde el panel"]
    else:
        fin = i + 1
        while fin < len(lineas) and (not lineas[fin].strip() or lineas[fin][:1] in " \t"):
            fin += 1
        hijas = [j for j in range(i + 1, fin) if lineas[j].strip() and not lineas[j].lstrip().startswith("#")]
        sangria = (re.match(r"\s*", lineas[hijas[0]]).group(0) if hijas else "") or "  "
        k = next((j for j in hijas if re.match(re.escape(sangria) + r"activo\s*:", lineas[j])), None)
        if k is not None:
            lineas[k] = sangria + "activo: true"
        else:
            lineas.insert(i + 1, sangria + "activo: true")
    nuevo = "\n".join(lineas) + "\n"
    despues = yaml.safe_load(nuevo) or {}
    esperado = dict(antes)
    esperado["asesores_web"] = {**(antes.get("asesores_web") or {}), "activo": True}
    if despues != esperado:
        raise RuntimeError("equipo.yaml quedaría mal formado; no se cambió nada.")
    escritura_segura.escribir(archivo, nuevo, validar=yaml.safe_load)
    CONFIG.setdefault("asesores_web", {})["activo"] = True


# Cargar los asesores del dueño en PLATAFORMAS, sin pisar claves existentes (las del código y la config).
for _a in asesores_usuario():
    _clave = _a.get("clave")
    if isinstance(_clave, str) and _clave and _clave not in PLATAFORMAS:
        _tipo = _a.get("tipo", "generico")
        _registrar_plataforma(_clave, str(_a.get("nombre") or _clave)[:40],
                              str(_a.get("url") or ""), _tipo if _tipo in TIPOS else "generico",
                              str(_a.get("cuadro") or ""))


# El navegador que registró la app de escritorio, o None fuera de ella. Vive aquí y no en
# escritorio.py: la app corre con «python -m puente.escritorio», así que ese módulo se carga
# dos veces (__main__ y puente.escritorio) y el panel leía la copia vacía (2026-10-27).
_registrado = None


def registrar(nav) -> None:
    global _registrado
    _registrado = nav


def registrado():
    return _registrado


class NavegadorAsesores:
    """Escribe y lee en los asesores web a través de un adaptador de ventanas.

    ``ventanas`` abre o muestra la ventana de cada plataforma y ejecuta JS en ella
    (en la app real es pywebview; en las pruebas, un falso que devuelve valores
    guionados para cada fragmento de JavaScript)."""

    def __init__(self, ventanas):
        self.ventanas = ventanas
        self._bloqueos: dict[str, threading.Lock] = {}  # un candado por plataforma, creado al vuelo
        self._ultima: dict[str, float] = {}  # plataforma -> reloj de su última consulta
        self.ultimo_archivo: str | None = None  # la bandeja\ de la última consulta
        self._pasos: dict[str, dict] = {  # plataforma -> {paso, error, hora, ultima_consulta, ultimo_archivo}
            p: {"paso": "", "error": "", "hora": None, "ultima_consulta": None, "ultimo_archivo": None}
            for p in PLATAFORMAS
        }

    @staticmethod
    def activo() -> bool:
        """Apagado por defecto: solo se enciende con asesores_web.activo: true."""
        return bool(_config_asesores().get("activo", False))

    @staticmethod
    def plataformas() -> list[dict]:
        return [{"id": k, "nombre": v["nombre"], "url": v["url"], "experimental": v["experimental"]}
                for k, v in PLATAFORMAS.items()]

    def _validar(self, plataforma: str) -> dict:
        conf = PLATAFORMAS.get(plataforma)
        if conf is None:
            raise ValueError(f"Plataforma desconocida: {plataforma}. Usa: {', '.join(PLATAFORMAS)}.")
        return conf

    def _exigir_activo(self) -> None:
        if not self.activo():
            raise RuntimeError("El navegador de asesores está apagado (asesores_web.activo = false).")

    def _bloqueo_de(self, plataforma: str) -> threading.Lock:
        """El candado de una plataforma; se crea al vuelo la primera vez."""
        return self._bloqueos.setdefault(plataforma, threading.Lock())

    def _marcar(self, plataforma: str, paso: str, error: str = "") -> None:
        """Guarda el paso actual y, si lo hubo, el error (en español)."""
        reg = self._pasos[plataforma]
        reg["paso"] = paso
        reg["error"] = error
        reg["hora"] = datetime.now().isoformat(timespec="seconds")

    def estado(self) -> dict:
        """El estado por pasos de cada plataforma, para el panel."""
        return {p: dict(self._pasos.get(p, {"paso": "", "error": "", "hora": None,
                                            "ultima_consulta": None, "ultimo_archivo": None}))
                for p in PLATAFORMAS}

    def _tiene_cuadro(self, plataforma: str) -> bool:
        """¿Está el cuadro de texto en la página? (sin escribir nada)."""
        js = ("(function(){return document.querySelector(%s)?'1':'';})()"
              % json.dumps(PLATAFORMAS[plataforma]["cuadro"]))
        r = self._ejecutar(plataforma, js).strip().lower()
        return r not in ("", "0", "false", "null", "undefined", "none")

    def _esperar_cuadro(self, plataforma: str) -> bool:
        """¿Aparece el cuadro en unos segundos? La primera consulta después de abrir la pestaña
        llegaba antes de que el editor existiera y se daba por rota (medido el 2026-11-05 con
        DeepSeek: «No encontré el cuadro de texto» y, al reintentar, respondía)."""
        limite = float(_config_asesores().get("espera_cuadro_s", ESPERA_CUADRO_S))
        inicio = _reloj()
        while True:
            if self._tiene_cuadro(plataforma):
                return True
            if _reloj() - inicio >= limite:
                return False
            _dormir(0.5)

    def _ejecutar(self, plataforma: str, js: str) -> str:
        try:
            r = self.ventanas.ejecutar(plataforma, js)
        except TimeoutError as e:  # la página no contestó a tiempo: se dice, no se cuelga
            raise RuntimeError(f"{PLATAFORMAS[plataforma]['nombre']} no respondió: {e}") from e
        return "" if r is None else str(r)

    def _escribir(self, plataforma: str, pregunta: str) -> str:
        """Como un teclado (CDP Input.insertText) si el adaptador sabe; si no, con JavaScript. Los editores
        de ChatGPT y Le Chat (ProseMirror) no siempre se enteran de un texto puesto con JavaScript."""
        if not hasattr(self.ventanas, "escribir"):
            return self._ejecutar(plataforma, _js_escribir(plataforma, pregunta))
        try:
            return self.ventanas.escribir(plataforma, PLATAFORMAS[plataforma]["cuadro"], pregunta) or ""
        except TimeoutError as e:
            raise RuntimeError(f"{PLATAFORMAS[plataforma]['nombre']} no respondió: {e}") from e

    def abrir(self, plataforma: str = "") -> None:
        """Abre (o muestra) la pestaña de una plataforma, para que el dueño inicie sesión. Sin
        plataforma, el navegador con todas sus pestañas."""
        self._exigir_activo()
        try:
            if not plataforma:
                if hasattr(self.ventanas, "abrir_todas"):
                    self.ventanas.abrir_todas()
                else:
                    for p in PLATAFORMAS:
                        self.ventanas.abrir(p)
                return
            self._validar(plataforma)
            self.ventanas.abrir(plataforma)
        except TimeoutError as e:
            raise RuntimeError(str(e)) from e

    def probar(self, plataforma: str) -> dict:
        """Abre la pestaña, comprueba que no pida login y que esté el cuadro, sin enviar nada.

        Devuelve {ok, paso, detalle}; nunca lanza por un fallo de la página (solo por plataforma
        desconocida o por estar apagado el navegador)."""
        conf = self._validar(plataforma)
        self._exigir_activo()
        with self._bloqueo_de(plataforma):
            self._marcar(plataforma, "abrir")
            try:
                self.ventanas.abrir(plataforma)
            except TimeoutError as e:
                self._marcar(plataforma, "abrir", str(e))
                return {"ok": False, "paso": "abrir", "detalle": str(e)}

            self._marcar(plataforma, "sesion")
            try:
                estado = self._ejecutar(plataforma, JS_ESTADO)
            except RuntimeError as e:
                self._marcar(plataforma, "sesion", str(e))
                return {"ok": False, "paso": "sesion", "detalle": str(e)}
            if estado == "login":
                msg = f"Inicia sesión en {conf['nombre']} en la ventana Asesores de Neutron."
                self._marcar(plataforma, "sesion", msg)
                return {"ok": False, "paso": "sesion", "detalle": msg}
            if estado == "captcha":
                msg = f"Apareció un CAPTCHA en {conf['nombre']}."
                self._marcar(plataforma, "sesion", msg)
                return {"ok": False, "paso": "sesion", "detalle": msg}

            self._marcar(plataforma, "cuadro")
            try:
                tiene = self._tiene_cuadro(plataforma)
            except RuntimeError as e:
                self._marcar(plataforma, "cuadro", str(e))
                return {"ok": False, "paso": "cuadro", "detalle": str(e)}
            if not tiene and not self._esperar_cuadro(plataforma):
                msg = (f"No encontré el cuadro de texto en {conf['nombre']} (¿cambió la página?). "
                       f"Ajusta los selectores en puente/asesores_web.py.")
                self._marcar(plataforma, "cuadro", msg)
                return {"ok": False, "paso": "cuadro", "detalle": msg}
            # Si es un asesor del dueño de tipo genérico pero la página es Open WebUI, se cambia a
            # la plantilla medida (mejor lectura). Solo Open WebUI detectado, sin tocar otros tipos.
            usuario = {a.get("clave"): a for a in asesores_usuario()}
            if plataforma in usuario and usuario[plataforma].get("tipo") == "generico":
                try:
                    if self._ejecutar(plataforma, JS_ES_OPEN_WEBUI).strip() == "1":
                        cambiar_tipo(plataforma, "open_webui")
                except RuntimeError:
                    pass  # no se pudo comprobar; se queda como genérico
            return {"ok": True, "paso": "cuadro", "detalle": ""}

    def preguntar(self, plataforma: str, pregunta: str, proyecto: str,
                  tiempo_max_s: float = TIEMPO_MAX_S) -> str:
        """Escribe la pregunta, espera a que termine y devuelve la respuesta.

        Lanza un error claro si pide iniciar sesión, aparece un CAPTCHA, la respuesta
        queda vacía o vence el tiempo. Guarda la consulta en bandeja\\.
        """
        conf = self._validar(plataforma)
        self._exigir_activo()
        nombre = exigir_nube(proyecto)  # nunca un proyecto solo_local
        from . import llamados
        with llamados.llamado("Asesores web", f"pregunta: {pregunta}", conf["nombre"], proyecto=nombre) as nota:
            respuesta = self._preguntar(plataforma, conf, nombre, pregunta, proyecto, tiempo_max_s)
            nota["resultado"] = f"respondió ({len(respuesta)} caracteres)"
            return respuesta

    def _preguntar(self, plataforma: str, conf: dict, nombre: str, pregunta: str, proyecto: str,
                   tiempo_max_s: float) -> str:
        reg = self._pasos[plataforma]
        reg["ultima_consulta"] = datetime.now().isoformat(timespec="seconds")
        with self._bloqueo_de(plataforma):
            # Ritmo: al menos ritmo_s entre dos consultas a la misma plataforma.
            ritmo = float(_config_asesores().get("ritmo_s", RITMO_S))
            ultima = self._ultima.get(plataforma)
            if ultima is not None:
                espera = ritmo - (_reloj() - ultima)
                if espera > 0:
                    _dormir(espera)
            self.ultimo_archivo = None

            # 1) abrir la pestaña.
            self._marcar(plataforma, "abrir")
            try:
                self.ventanas.abrir(plataforma)
            except TimeoutError as e:
                self._marcar(plataforma, "abrir", str(e))
                raise RuntimeError(str(e)) from e

            # 2) sesión: ¿pide iniciar sesión o aparece un CAPTCHA?
            self._marcar(plataforma, "sesion")
            try:
                estado = self._ejecutar(plataforma, JS_ESTADO)
            except RuntimeError as e:
                self._marcar(plataforma, "sesion", str(e))
                raise
            if estado == "login":
                msg = (f"Inicia sesión en {conf['nombre']} en la ventana Asesores de Neutron "
                       f"y vuelve a pedirlo.")
                self._marcar(plataforma, "sesion", msg)
                raise RuntimeError(msg)
            if estado == "captcha":
                msg = (f"Apareció un CAPTCHA en {conf['nombre']}: resuélvelo tú en la ventana "
                       f"Asesores de Neutron y vuelve a pedirlo. Neutron nunca lo resuelve.")
                self._marcar(plataforma, "sesion", msg)
                raise RuntimeError(msg)

            # La respuesta que ya estaba: justo después de enviar la página aún la muestra y parece
            # «terminado» (medido en vivo el 2026-10-28: la 2.ª pregunta devolvía la 1.ª respuesta).
            antes = self._ejecutar(plataforma, conf["leer"]).strip()

            # 3) y 4) escribir (con saludo y agradecimiento) y esperar la respuesta. Si la página pide volver a
            # enviar o muestra un error, se intenta una vez más: con su botón «Reintentar» si lo tiene, o escribiendo
            # de nuevo.
            mensaje = con_cortesia(pregunta)
            try:
                texto = self._escribir_y_esperar(plataforma, mensaje, tiempo_max_s, antes)
            except _PideReenvio as e:
                self._marcar(plataforma, "esperar", f"{e} Lo intento una vez más.")
                _dormir(3)
                try:
                    if self._ejecutar(plataforma, JS_REINTENTAR).strip():
                        self._marcar(plataforma, "esperar")
                        texto = self._esperar_y_revisar(plataforma, tiempo_max_s, antes)
                    else:
                        texto = self._escribir_y_esperar(plataforma, mensaje, tiempo_max_s, antes)
                except RuntimeError as e2:
                    self._marcar(plataforma, "esperar", str(e2))
                    raise RuntimeError(str(e2)) from e2

            # 5) leer el resultado y guardarlo.
            self._marcar(plataforma, "leer")
            if not texto.strip():
                msg = f"{conf['nombre']} no devolvió una respuesta (quedó vacía o no se pudo leer)."
                self._marcar(plataforma, "leer", msg)
                raise RuntimeError(msg)
            self.ultimo_archivo = self._guardar(plataforma, pregunta, texto, nombre)
            reg["ultimo_archivo"] = self.ultimo_archivo
            self._ultima[plataforma] = _reloj()
            return texto

    def _escribir_y_esperar(self, plataforma: str, mensaje: str, tiempo_max_s: float, antes: str) -> str:
        conf = PLATAFORMAS[plataforma]
        self._marcar(plataforma, "escribir")
        with _ESCRITURA:
            try:
                r = self._escribir(plataforma, mensaje)
                if r == "no-box" and self._esperar_cuadro(plataforma):
                    # La pestaña se acababa de abrir y aún no tenía el editor: se reintenta.
                    r = self._escribir(plataforma, mensaje)
            except RuntimeError as e:
                self._marcar(plataforma, "escribir", str(e))
                raise
            if r == "no-box":
                msg = (f"No encontré el cuadro de texto en {conf['nombre']} (¿cambió la página?). "
                       f"Ajusta los selectores en puente/asesores_web.py.")
                self._marcar(plataforma, "cuadro", msg)
                raise RuntimeError(msg)
            self._asegurar_envio(plataforma, mensaje)
        # Marca la pregunta en la página para que la plantilla genérica pueda leer la respuesta
        # (inofensivo para las plataformas que no lo usan).
        # El FINAL del mensaje (no el saludo del principio): lo que la página muestra después de él es la respuesta.
        self._ejecutar(plataforma, JS_MARCAR % json.dumps(" ".join(mensaje.split())[-60:]))
        self._marcar(plataforma, "esperar")
        return self._esperar_y_revisar(plataforma, tiempo_max_s, antes)

    def _asegurar_envio(self, plataforma: str, mensaje: str) -> None:
        """Medido 2026-11-12 en ChatGPT y Gemini: la primera consulta tras abrir la app quedaba ESCRITA en el cuadro
        pero sin enviar (el Enter llegaba antes de que el editor recién cargado procesara el texto) y se esperaban los
        90 s. Si a los ENVIO_S el cuadro aún tiene el mensaje, se pulsa el botón de enviar (hasta 3 veces). Si el cuadro
        ya se vació, no se hace nada: no hay forma de enviarlo dos veces.
        Si tras los 3 clics sigue en el cuadro, falla YA con ese motivo (2026-12-04): antes se esperaba el máximo
        (240 s) y el fallo quedaba como «no terminó», culpando a la IA de algo que nunca recibió."""
        muestra = " ".join(mensaje.split())[:60]
        for intento in range(3):
            _dormir(ENVIO_S)
            if not self._ejecutar(plataforma, _js_quedo(plataforma, muestra)).strip():
                return
            self._marcar(plataforma, "escribir", "el mensaje quedó escrito sin enviar: pulso enviar otra vez")
            # Se alternan el botón y un Enter de teclado con el foco recuperado (2026-12-04: el botón no siempre
            # se encuentra y el Enter se perdía cuando la pestaña no tenía el foco).
            if intento == 1 and hasattr(self.ventanas, "pulsar_enter"):
                try:
                    self.ventanas.pulsar_enter(plataforma, PLATAFORMAS[plataforma]["cuadro"])
                    continue
                except Exception:  # noqa: BLE001 — si el teclado falla, el botón
                    pass
            self._ejecutar(plataforma, JS_ENVIAR)
        _dormir(ENVIO_S)
        if self._ejecutar(plataforma, _js_quedo(plataforma, muestra)).strip():
            msg = (f"{PLATAFORMAS[plataforma]['nombre']}: el mensaje quedó escrito sin enviar (pulsé «Enviar» 3 "
                   "veces). Envíalo tú en la ventana Asesores o vuelve a pedirlo.")
            self._marcar(plataforma, "escribir", msg)
            raise RuntimeError(msg)

    def _esperar_y_revisar(self, plataforma: str, tiempo_max_s: float, antes: str) -> str:
        """La respuesta, o _PideReenvio si lo que hay es un aviso de error de la página."""
        try:
            texto = self._esperar_respuesta(plataforma, tiempo_max_s, antes)
        except _PideReenvio:
            raise
        except RuntimeError as e:
            self._marcar(plataforma, "esperar", str(e))
            raise
        if len(texto) < 200 and AVISO_DE_ERROR.search(texto):
            raise _PideReenvio(f"{PLATAFORMAS[plataforma]['nombre']} no contestó; la página dice: «{texto}». "
                               "Vuelve a intentarlo o usa otra IA.")
        return texto

    def _terminado(self, plataforma: str) -> bool:
        r = self._ejecutar(plataforma, PLATAFORMAS[plataforma]["terminado"]).strip().lower()
        return r not in ("", "0", "false", "null", "undefined", "none")

    def _esperar_respuesta(self, plataforma: str, tiempo_max_s: float, antes: str = "") -> str:
        """La espera, con su latido (2026-12-04): el panel ve «esperando a ChatGPT · 40 s · último cambio hace 12 s»
        en vez de solo «lleva 40 s». El latido no corta nada: los tiempos límite siguen siendo los de abajo."""
        tope_s = float(_config_asesores().get("tope_s", 900))
        with latido.vigilar(PLATAFORMAS[plataforma]["nombre"], limite_s=max(1.0, tope_s),
                            silencio_s=max(1.0, float(tiempo_max_s)), cada_s=5) as vivo:
            return self._esperar_texto(plataforma, tiempo_max_s, antes, vivo)

    def _esperar_texto(self, plataforma: str, tiempo_max_s: float, antes: str, vivo) -> str:
        """La respuesta nueva: terminada y distinta de la que ya estaba. Si es idéntica a la anterior
        (puede pasar), se acepta tras ``igual_s`` sin cambios. Y si el texto deja de crecer
        ``PARADO_S`` segundos, se acepta aunque el botón «Detener» siga. Una respuesta corta no «crece»: si
        el texto nuevo lleva ``estable_s`` sin cambiar y no hay botón de detener, también se acepta, aunque los
        selectores de «terminado» ya no sirvan (se rompen cada pocos días). Todo con tiempo límite."""
        conf = PLATAFORMAS[plataforma]
        intervalo = float(_config_asesores().get("intervalo_s", INTERVALO_S))
        igual_s = float(_config_asesores().get("igual_s", IGUAL_S))
        estable_s = float(_config_asesores().get("estable_s", ESTABLE_S))
        tope_s = float(_config_asesores().get("tope_s", 900))
        ultimo, estable_desde = "", None  # el último texto leído y desde cuándo no cambia
        inicio = _reloj()
        ultimo_cambio = inicio
        igual_desde = None       # terminado y texto idéntico a «antes»: se acepta tras igual_s
        parado_desde = None      # texto que dejó de crecer: se acepta tras PARADO_S
        longitud_vista = None    # longitud del último texto nuevo (para saber si sigue creciendo)
        crecio = False           # el texto creció al menos una vez durante la espera
        while (_reloj() - inicio < tope_s
               and _reloj() - ultimo_cambio < tiempo_max_s):
            texto = self._ejecutar(plataforma, conf["leer"]).strip()
            if texto != ultimo:
                ultimo, estable_desde = texto, _reloj()
                ultimo_cambio = estable_desde
                vivo.pulso(f"escribiendo: {len(texto)} caracteres" if texto else "")
            if texto:
                if self._terminado(plataforma):
                    if texto != antes:
                        return texto
                    igual_desde = igual_desde if igual_desde is not None else _reloj()
                    if _reloj() - igual_desde >= igual_s:
                        return texto
                else:
                    igual_desde = None
                    if texto != antes:
                        largo = len(texto)
                        if longitud_vista is not None and largo > longitud_vista:
                            crecio = True
                            parado_desde = None
                        longitud_vista = largo
                        if crecio:
                            parado_desde = parado_desde if parado_desde is not None else _reloj()
                            if _reloj() - parado_desde >= PARADO_S:
                                return texto
                        if (_reloj() - estable_desde >= estable_s
                                and not self._ejecutar(plataforma, JS_OCUPADO).strip()):
                            return texto
            else:
                igual_desde = None
                longitud_vista = None
                crecio = False
                if (_reloj() - inicio >= REENVIO_DESDE_S
                        and self._ejecutar(plataforma, JS_PIDE_REENVIO).strip()):
                    pagina = self._ejecutar(plataforma, JS_PAGINA).strip()
                    raise _PideReenvio(f"{conf['nombre']} no respondió: la página pide volver a enviar"
                                       + (f" ({pagina})" if pagina else "") + ".")
            _dormir(intervalo)
        if ultimo and ultimo != antes and crecio:
            segundos = _reloj() - inicio
            return (f"⚠ RESPUESTA PARCIAL: se cortó tras {segundos:.0f} s. Pide la continuación "
                    f"desde la última línea, no todo otra vez.\n\n{ultimo}")
        if ultimo:
            visto = f"lo último que leí: «{ultimo[:200]}»"
        else:
            try:
                pagina = self._ejecutar(plataforma, JS_PAGINA).strip()
            except Exception:  # noqa: BLE001 — el diagnóstico no debe tapar el error principal
                pagina = ""
            visto = "no leí ninguna respuesta" + (f" (la página: {pagina})" if pagina else "")
        raise RuntimeError(f"{conf['nombre']} no terminó en {tiempo_max_s:g} s "
                           f"(¿cambió la página o se quedó pensando?); {visto}.")

    def _guardar(self, plataforma: str, pregunta: str, texto: str, proyecto: str) -> str:
        """Guarda la consulta en bandeja\\ con el formato de registrar_consulta, y con -2, -3
        si el nombre ya existe. La decisión queda «pendiente de revisión de Claude»."""
        conf = PLATAFORMAS[plataforma]
        tema = (pregunta.strip().splitlines() or [""])[0][:80] or "consulta"
        BANDEJA.mkdir(exist_ok=True)
        base = re.sub(r"[^a-z0-9]+", "-", f"{date.today()}-{proyecto}-{tema}".lower()).strip("-")[:90]
        nombre, n = base, 1
        while (BANDEJA / f"{nombre}.md").exists():
            n += 1
            nombre = base[:90 - len(f"-{n}")] + f"-{n}"
        archivo = BANDEJA / f"{nombre}.md"
        decision = "pendiente de revisión de Claude"
        archivo.write_text(f"# {tema}\n\nProyecto: {proyecto} · Asesor: {conf['nombre']} · {date.today()}\n\n"
                           f"## Pregunta\n\n{pregunta}\n\n## Respuesta de {conf['nombre']}\n\n{texto}\n\n"
                           f"## Decisión de Claude\n\n{decision}\n", encoding="utf-8")
        registrar_consulta(conectar(), proyecto=proyecto, asesor=conf["nombre"], tema=tema,
                           archivo=str(archivo.relative_to(RAIZ)), decision=decision[:300])
        return str(archivo.relative_to(RAIZ))
