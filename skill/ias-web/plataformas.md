# Plataformas probadas

Detalles de cada interfaz, comprobados en el navegador integrado de la app de
Claude. Las interfaces cambian: si algo no coincide, averiguarlo como dice
«Aprender una plataforma nueva» en [SKILL.md](SKILL.md) y corregir aquí, con fecha.

| Plataforma | URL | Fuerte en | Notas |
|---|---|---|---|
| ChatGPT | `https://chatgpt.com/` | Críticas ordenadas, prioridades, buena redacción | Tiene «Chat temporal» (no queda en el historial) |
| DeepSeek | `https://chat.deepseek.com/` | Diagnóstico técnico concreto, cita fuentes con la búsqueda | Hay que leer la respuesta con JavaScript |
| Open WebUI (instancias institucionales o propias) | la de cada persona | Varios modelos con la misma interfaz | Ver `mis-plataformas.md` |

## ChatGPT (probado el 2026-10-23)

- **Cuadro de texto:** `textbox "Pregunta a ChatGPT"`. Tras cargar la página, la
  referencia puede quedar vieja: buscarla otra vez con `find`.
- **Enviar:** Enter.
- **¿Terminó?:** no existe `[data-testid="stop-button"]` (el botón de detener) y
  el título de la pestaña ya cambió al nombre del chat.
- **Leer:** `get_page_text` trae la conversación completa («Tú dijiste: … ChatGPT dijo: …»).
- **Retomar:** la URL `https://chatgpt.com/c/<id>`; los chats están en la barra lateral.
- Respondió en menos de un minuto una crítica de 600 palabras.
- **Cambió el 2026-10-26** (medido desde un script, no con el navegador de Claude): el cuadro
  sigue siendo `textbox "Pregunta a ChatGPT"` (ya no `#prompt-textarea`); `data-message-author-role`
  ya no existe. `data-conversation-role="assistant"` es **solo el encabezado** «ChatGPT dijo:» (un
  H4): el texto va después, en el mismo turno. Lo fiable (2026-10-26): el `innerText` de `main` desde
  el último «ChatGPT dijo:» hasta «ChatGPT puede cometer errores»; terminó cuando el turno queda
  `data-talvt-turn-state="complete"` (aparece «Copiar mensaje»). Antes de escribir «piensa» unos
  segundos sin texto: ese silencio no es el final. `get_page_text` sigue trayendo
  «Tú dijiste: … ChatGPT dijo: …».

- **Cambió otra vez el 2026-10-28** (medido desde el Navegador de asesores de Neutron, sin sesión):
  ya no hay `data-talvt-turn-state` ni `data-conversation-role`. Lo estable es el **texto**:
  «Dijiste: … ChatGPT dijo: … ChatGPT es IA y puede cometer errores.» (en inglés «You said / ChatGPT
  said / ChatGPT can make mistakes»). Terminó cuando «ChatGPT dijo:» va después del último «Dijiste:»
  y no hay botón «Detener». Sin sesión deja preguntar. Respondió en 3 s.
- **Ojo, carrera:** justo después de enviar, la página aún muestra la respuesta anterior y parece
  terminada. Guardar la última respuesta antes de escribir y esperar una distinta.

## Lo medido desde el Navegador de asesores (2026-10-30)

Cuatro plataformas, «responde solo listo»: DeepSeek 3 s, Gemini 5 s, Mistral 5 s, ChatGPT 5 s. Lo que cambió ese día:
ChatGPT a veces cierra con «¿Te fue útil esta conversación hasta ahora?» (no es parte de la respuesta) y a veces
contesta «No se pudo cargar esta respuesta.» (es un aviso: se reintenta). Mistral trae la hora al final del mensaje.
Los selectores de «terminado» se rompen cada pocos días: si el texto lleva 12 s igual y no hay botón de detener, Neutron
la da por terminada.

## Gemini (probado el 2026-10-28, sin sesión)

- **Cuadro:** `div[contenteditable="true"]`. Enviar con Enter (como un teclado: CDP `Input.insertText`).
- **¿Terminó?:** «Gemini dijo» va después del último «Tú dijiste» y no hay botón «Detener respuesta».
  «Copiar instrucción» (copia la pregunta) aparece enseguida: no sirve para saber que terminó.
- **Leer:** el último `<model-response>`, sin el «Gemini dijo» del principio. Respondió en 5 s.

## Mistral sin sesión (2026-10-28)

`/chat` muestra una portada sin cuadro y con «Iniciar sesión»: sin cuadro donde escribir y con un botón
de entrar es **login** (así lo detecta Neutron).

## DeepSeek (probado el 2026-10-23)

- **Cuadro de texto:** `textbox "Mensaje a DeepSeek"`.
- **Enviar:** Enter.
- **Interruptores bajo el cuadro:** «Pensamiento Profundo» (razona más, tarda más)
  y «Búsqueda Inteligente» (busca en la web; mete marcas de citas como `-3-11` en
  el texto). Dejarlos como la persona los tenga, salvo que pida otra cosa.
- **Leer:** `get_page_text` **no** trae los mensajes. Usar JavaScript:
  `[...document.querySelector('.ds-virtual-list-visible-items').children].at(-1).innerText`
  devuelve la última respuesta (la lista es virtual: solo están los mensajes
  visibles; para uno viejo, desplazarse antes).
- **¿Terminó?:** aparecen los íconos de copiar y regenerar bajo la respuesta (y
  «N páginas web» si buscó); o el texto no cambia entre dos lecturas separadas por unos segundos.
- **Retomar:** la URL `https://chat.deepseek.com/a/chat/s/<id>`; el título de la
  pestaña toma el nombre del chat.
- Con la búsqueda activa, respondió en unos 30 s.

## Open WebUI (instancias como la de una universidad; probado 2026-09 y 2026-10)

- **Abrir con un modelo:** `https://<instancia>/?model=<id-del-modelo>`. Cambiar de
  modelo es elegirlo en el selector de arriba; el «+» junto al selector añade un
  segundo modelo para que respondan los dos.
- **Cuadro de texto:** en el árbol interactivo aparece como `generic`; hacer clic
  en el centro del cuadro (o en su posición en la captura) y escribir.
- **Enviar:** Enter. Todo el prompt en un párrafo.
- **¿Terminó?:** bajo la respuesta aparecen «Copiar», «Versión 1 de 1» o «Regenerar».
- **Leer:** `get_page_text` suele traer la conversación; si solo trae el último
  mensaje y se necesita otro, JavaScript con el `textContent` de `[id^="message-"]`
  (uno por mensaje, en orden).
- **Barra lateral plegada:** «Abrir Barra Lateral» la despliega; «Buscar» encuentra chats por título.
- Si la búsqueda web está activa, la respuesta puede quedarse en «Buscando…» y
  salir cortada: pedirle a la persona que la apague.
- Si pide iniciar sesión (a menudo con la cuenta institucional), lo hace la persona.

## Le Chat de Mistral, ahora «Vibe» (probado el 2026-10-27)

- **URL:** `https://chat.mistral.ai/chat` redirige a `/work` (pestañas Work y Code). Cada chat
  queda en `/work/<id>`.
- **Cuadro:** un ProseMirror (`.ProseMirror[contenteditable="true"]`, «Escribe / para acceso
  rápido»). Se escribe con un clic y `type`, y se envía con Enter.
- **Terminó** cuando el último `[data-message-author-role]` es `assistant` y ya no está el
  botón «Detener generación». Debajo aparecen «Copy to clipboard», «Like» y «Dislike».
- **Leer:** el `innerText` del último `[data-message-author-role="assistant"]`. Empieza con
  «Reflexión durante Ns», que hay que quitar. `get_page_text` también trae la conversación
  entera.
- Una consulta de unas 3600 letras tardó unos 15 s, en el modo «Rápido».
- Muestra el aviso «Knowledge guarda automáticamente las ideas clave de tus chats»: no
  mandarle nada sensible.
- La extensión filtra un `javascript_tool` que devuelve el texto de la respuesta («BLOCKED:
  Cookie/query string data»). Para leerla se usa `get_page_text`, o se devuelve solo el
  largo y el inicio.

## Sin probar todavía

Microsoft Copilot (`https://copilot.microsoft.com/`),
Qwen (`https://chat.qwen.ai/`),
Kimi (`https://www.kimi.com/`) y Perplexity (`https://www.perplexity.ai/`). Antes de
usarlas, seguir «Aprender una plataforma nueva» y anotar aquí lo comprobado.
