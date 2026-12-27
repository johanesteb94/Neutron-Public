# Neutron ⚛

**Tu IA de siempre (Claude, Codex, OpenCode…) con un equipo detrás.** Tú le pides algo con tus palabras; Neutron
reparte el trabajo entre varias IAs (las gratis primero), lo construye en una copia aparte de tu proyecto, lo prueba
y te lo muestra. Nada llega a tu proyecto hasta que tú dices «Sirve».

### ⬇ [Descargar el instalador para Windows](https://github.com/johanesteb94/Neutron-Public/releases/latest)

[![Ver el video de presentación (1 minuto)](medios/video-portada.jpg)](medios/neutron-presentacion.mp4)

▶ **[Ver la presentación (1 minuto, con voz y subtítulos)](medios/neutron-presentacion.mp4)** — la hizo el propio
Neutron, en un computador, sin servicios de video en la nube.

> **Versión preliminar.** Se usa a diario, pero sigue mejorando. Si algo
> falla, en **Doctor** está el botón «Copiar diagnóstico» para pedir ayuda.

---

## Empieza en 6 pasos

[![Primeros pasos (2 minutos)](medios/primeros-pasos-portada.jpg)](medios/neutron-primeros-pasos.mp4)

▶ **[Ver «Primeros pasos» (2 minutos)](medios/neutron-primeros-pasos.mp4)**

1. **Instala Neutron.** Doble clic en `NeutronSetup-….exe` y sigue los pasos. No pide permisos de administrador.
   Para actualizar, instala el nuevo encima: conserva tus proyectos, llaves y datos.
2. **Ábrelo y mira el Doctor.** En el menú, **Doctor** dice qué le falta a tu equipo (por ejemplo OpenCode, que es
   gratis) y cómo conseguirlo. Sigue lo que esté en rojo.
3. **Antes de empezar, enlaza tus IAs.** Entre más IAs tenga Neutron, mejor reparte el trabajo:
   - **IAs web con tu sesión** (ChatGPT, Gemini, DeepSeek…): en **Asesores**, pulsa **Encender asesores** y
     **Abrir el navegador**, e inicia sesión una vez en cada una.
   - **Llaves de API** (por ejemplo una gratis de Google): en **Doctor → Tus llaves**. La IA nunca las ve.
   - **Modelos en tu propio equipo, con [Ollama](https://ollama.com):** los grandes piden una tarjeta de video
     potente. Si tu equipo es modesto, igual sirven los modelos pequeños: mueven a los ayudantes que hacen tareas
     puntuales, como resumir, clasificar documentos, revisar seguridad o aprender de cada error.
4. **Abre tu IA después de Neutron y preséntaselo.** Neutron se conecta solo con **Claude Code**, **OpenCode** y
   **Codex** si los tienes. Si tu IA ya estaba abierta, ciérrala y ábrela otra vez. Luego escríbele algo como:
   **«Ahora cuentas con Neutron: conéctate e instala las skills necesarias para usarlo»**. Si te responde con sus
   herramientas y lo pendiente, ya están conectados.
5. **Elige cómo usarlo.** Hay dos modos:
   - **Crear y programar:** «Neutron, crea un proyecto de una página para mi tienda y empecemos». Lo ves avanzar en
     el **Laboratorio**, lo pruebas y pulsas **Sirve** cuando te guste: solo entonces llega a tu proyecto.
   - **Videos y presentaciones:** «Neutron, haz un video corto que presente mi proyecto». Se hace en tu equipo, con
     voz y música, y queda en el **Estudio**. También puede narrar con **tu propia voz** (o la de alguien que te dé permiso):
     **Estudio → Tus voces**. El audio no sale de tu equipo.
6. **Antes de programar, pide información.** ¿Tienes una idea y te falta información? Pídesela a tu IA de confianza
   (Claude, OpenCode…): «Neutron, consulta a los asesores sobre esta idea y dame un resumen para armar el plan: …».
   Neutron pregunta a las IAs web donde iniciaste sesión y a las de API (primero las gratis), y te devuelve la
   información **consolidada y resumida**. Así tu IA no se desgasta buscando, no gasta su cupo, y tú armas el plan con
   todo a la mano. Lo consultado queda guardado en **Asesores**.

Dentro de Neutron, **Primeros pasos** (en el menú) explica lo mismo con botones, y cómo agregar llaves y otras IAs.

## Úsalo con tu IA

Neutron no reemplaza a tu IA: le da manos. Tú le hablas a tu IA de siempre y ella usa a Neutron para repartir el
trabajo, probarlo aparte y mostrártelo.

| Tu IA | Qué hace Neutron solo | Qué le dices |
|---|---|---|
| **[Claude Code](https://claude.com/claude-code)** (recomendado) | La conecta (servidor `orq-puente`) y le instala todas las skills de Neutron | «Neutron, ¿qué puedes hacer?» y luego «Neutron, haz…» |
| **[OpenCode](https://opencode.ai)** | La conecta (servidor `neutron`); lee las mismas skills | «Usa la skill usar-neutron y haz…» |
| **[Codex](https://developers.openai.com/codex)** (CLI o la app de ChatGPT) | La conecta (servidor `neutron`) y le instala las skills `usar-neutron`, `preparar-encargo` y `desarrollo-seguro` | «Lee la skill usar-neutron y usa Neutron para…» |
| **Otra IA que hable MCP** (Cursor, Windsurf, VS Code, Gemini CLI…) | Nada: se conecta a mano, una vez | Ver abajo |
| **Ninguna** | — | Pide desde el panel: **Pedir a Neutron**, o **Modo simple** (arriba) |

**Conectar otra IA a mano:** en los ajustes de servidores MCP de esa IA, agrega uno de tipo **stdio** con el comando
`neutron-mcp.exe` de la carpeta donde instalaste Neutron (sin argumentos), de nombre `neutron`, con la variable
`NEUTRON_CLIENTE` igual al nombre de la IA (así no ve nada de tus proyectos privados). Luego dile: **«Lee la guía
usar-neutron con skill_leer y úsala»**. Cualquier IA conectada puede leer todas las skills así, sin instalar nada.

**Cómo pedir para que salga bien**

- **Una cosa a la vez.** «Agrega un botón de WhatsApp» sale mejor que «arregla toda la página».
- **Di cómo sabrás que quedó bien.** «Que al tocarlo abra el chat con mi número». Neutron lo usa para comprobarlo.
- **Si algo falla, pega el error tal cual.** «Me sale esto: …» basta: lo reproduce, lo arregla y comprueba.
- **Pregunta qué quedó pendiente.** «Neutron, ¿qué quedó pendiente?». El tablero lo recuerda aunque cambies de IA o
  de día.

Lo que puedes pedirle: crear algo nuevo (una página, un juego para el navegador, un programa que ordene tus
archivos), arreglar lo que falla, preguntar sobre tu proyecto sin cambiar nada («¿dónde se calcula el precio?»),
hacer videos y presentaciones, comparar lo que proponen varias IAs y volver a la versión anterior si algo se dañó.

## Prueba tu app antes de entregarla

Que el código compile no quiere decir que la app sirva ni que sea segura. Neutron la enciende en una **copia
desechable, encerrada y sin internet**, y la prueba como la usaría la gente:

| Prueba | Qué responde | Cómo |
|---|---|---|
| **🧭 Prueba de flujo** (`probar_flujo`) | ¿Funciona? Llena el formulario, pulsa los botones y comprueba el resultado | Una IA pequeña de tu equipo propone cada paso y **el código decide** si pasó. Lo que funcionó queda como receta que se repite sin IA. Sirve también para bocetos HTML (escritorio y celular) y videos |
| **🛡 Prueba de seguridad** (`prueba_seguridad`, **BETA**) | ¿Se puede romper? Inyección SQL, XSS, comandos, lectura de archivos, `.env` expuesto, cabeceras y cookies | Manda datos de prueba **inofensivos** y solo da una falla por **confirmada** si el resultado la demuestra, con los pasos para repetirla. Lo que no puede demostrar lo marca «por revisar». Sin IA y sin gastar cupo |

**Antes de la primera vez (una sola vez por proyecto):** en el panel, **Proyectos → tu proyecto → Perfil**, escribe
**`probar`** (el comando que enciende tu app, por ejemplo `python app.py`) y **`salud`** (la dirección que responde
cuando ya encendió, por ejemplo `http://127.0.0.1:8000/`). Sin eso Neutron no puede encender tu app, y lo dice. Lo
escribes tú a propósito: una IA no puede cambiar qué comando se ejecuta en tu equipo.

**Qué le dices a tu IA:** «Neutron, prueba el flujo de registro de mi app» o «Neutron, haz la prueba de seguridad de
mi proyecto». También están en la ventana de cada tarea: **Probar el flujo** y **🛡 Prueba de seguridad**. Por omisión
solo visita páginas; si quieres que también llene formularios, pídelo («prueba completa»). Luego: «Neutron, arregla
lo confirmado» y la vuelves a correr.

> ⚠ **La prueba de seguridad está en beta y en pruebas: úsala bajo tu propio riesgo.** Es una ayuda para dar más
> rigor a lo que construyes, no un certificado de que tu app es segura: puede dejar pasar fallas o marcar de más, y
> no reemplaza una revisión profesional ni juzga la lógica de tu negocio. **Es solo para tu propio software**, en tu
> equipo: solo habla con `127.0.0.1` y rechaza cualquier otra dirección. Nunca la uses con sistemas de otras
> personas. Detalles en [SEGURIDAD.md](SEGURIDAD.md#la-prueba-de-seguridad-de-tu-app-beta).

## Quién hace el trabajo

Neutron empieza siempre por lo gratis y sube un escalón solo si hace falta:

1. **Modelos gratis de OpenCode** y las IAs gratis que agregues.
2. **Gemini** (con una llave gratis de Google, si la pones).
3. **El plan Go de OpenCode**, si lo tienes: rinde mucho más.
4. **Antigravity** de Google, si lo instalas con tu cuenta: bueno para pantallas finales y código exigente. Como su
   cupo es semanal, Neutron lo deja de usar solo cuando queda poco.
5. **Una IA web con tu sesión** (ChatGPT), cuando lo demás se acabó.
6. **Lo de pago**, solo si hace falta y con el tope por día y por mes que pongas en **Agentes → Gasto**.

Las llaves se pegan en **Doctor → Tus llaves**: la IA nunca las ve y no salen de tu equipo. Cualquier IA «compatible
con OpenAI» (por ejemplo una gratis con límite) se agrega en **Doctor → Otras APIs**.

## Los asesores: otras IAs que opinan

Con tu propia sesión en ChatGPT, Gemini, DeepSeek o Mistral (o la IA web que uses), tu IA puede pedirles ideas,
críticas o bocetos antes de construir.

1. En el menú, **Asesores**.
2. En la tarjeta **Navegador de asesores**, pulsa **Encender asesores** (vienen apagados en cada equipo nuevo).
3. Pulsa **Abrir el navegador**: se abre una ventana con una pestaña por IA. Inicia sesión una vez en cada una.
4. ¿Usas otra IA en la web? Pega su dirección en **Agregar mi IA**.
5. Desde ahí, pídeselo a tu IA: «Neutron, pregúntale a Gemini qué opina de este diseño». La respuesta queda en
   **Asesores**.

Es tu cuenta y tus términos de uso: úsalo con moderación. Nunca con un proyecto marcado «solo en este equipo». Si
una página pide iniciar sesión o aparece un CAPTCHA, Neutron se detiene y te avisa.

## Las skills (guías de trabajo para tu IA)

Vienen con Neutron y se ponen al día solas cada vez que se abre.

| Para | Skills |
|---|---|
| **Usar Neutron** | `neutron` (Claude) · `usar-neutron` (Codex, OpenCode y las demás IAs) · `preparar-encargo` (pedir para que salga al primer intento) |
| **Construir bien** | `desarrollo-seguro` (13 reglas para que lo construido sea seguro) · `recuperar-proyecto` (cuando «ya no funciona») · `entregar` (terminar en algo que puedas abrir) · `documentar-para-usuarios` (guías y mensajes que entiende cualquiera) |
| **Que se vea bien** | `diseno` (la que manda) · `frontend-design` · `ui-ux-pro-max` · `densidad-y-profundidad` (que quepa en un portátil y no se vea plano) |
| **Videos y presentaciones** | `video` (la que manda) · `contar-historias` · `direccion-de-arte` · `estilos-visuales` · `video-por-codigo` · `control-visual` |
| **Investigar y comparar** | `ias-web` (segundas opiniones) · `leer-repos` (revisar un proyecto de GitHub sin instalarlo) |
| **Más fuerza** | `codex` (usar Codex de OpenAI para lo más difícil, si tienes su plan) |

## Desde la terminal

Las mismas herramientas, sin abrir ninguna IA. En la carpeta donde instalaste Neutron:

```powershell
.\neutron-mcp.exe herramientas
.\neutron-mcp.exe ayuda encolar_tarea
.\neutron-mcp.exe salud dias=30
```

`herramientas` muestra las del circuito (con `--todas`, las más de 100); `ayuda <herramienta>` explica sus datos;
`<herramienta> clave=valor` la usa. `clave=@archivo.md` lee el valor de un archivo y `--como codex` dice quién pide.
Sirve para cualquier IA o programa que corra comandos.

## ¿Por qué es seguro?

- **Nada entra a tu proyecto sin tu aprobación.** Cada tarea trabaja en su propia copia. Si no sirve, se borra.
- **Las pruebas corren en una «jaula»**: sin tus llaves, con internet frenado y con límites de memoria. Es un freno,
  no una caja fuerte: lee [SEGURIDAD.md](SEGURIDAD.md).
- **Lo privado no sale.** En **Proyectos**, marca un proyecto «solo en este equipo» y nada de él va a internet.
- **Antes de traer algo**, un solo veredicto: «Puedes traerlo», «Revisa esto antes» o «No lo traigas».
- **Si algo se dañó**, en **Proyectos** está «Volver a la versión anterior»: lo deshace y recuerda qué falló.
- **🛡 Antes de entregar, prueba tu app** (flujo y seguridad, esta última en **BETA**): ver
  [Prueba tu app antes de entregarla](#prueba-tu-app-antes-de-entregarla).

![La oficinita de Neutron: los ayudantes trabajando](medios/oficinita.gif)

*La oficinita: cada personaje es una IA o un ayudante de Neutron. Ves quién trabaja, en qué y cómo le fue.*

## Lo que necesitas

- **Windows 10 u 11.**
- **Una IA que coordine** con tu cuenta: Claude Code (recomendado), Codex u OpenCode.
- **[OpenCode](https://opencode.ai)** (gratis): es quien escribe la mayor parte del código.
- El Doctor te avisa de lo demás (Git, Python) y lo puede instalar.

**Opcional:** [Ollama](https://ollama.com) para tareas pequeñas sin internet; voz y música para tus videos
(**Estudio → Instalar voz / Instalar música**); Antigravity CLI de Google; las IAs web con tu sesión.

### ¿Y la tarjeta de video?

Neutron funciona sin ella. Una **tarjeta NVIDIA** solo hace falta para lo más pesado que corre en tu equipo:

| Qué | Sin tarjeta NVIDIA | Con tarjeta NVIDIA |
|---|---|---|
| **Voz para narrar** | Dora (Kokoro) y las voces de Piper: rápidas, algo robóticas | **Lola** (Qwen3-TTS), la más natural. Pide unos 3 GB libres en la tarjeta (probada con una de 4 GB, ~30 s por frase) y ~6 GB de disco: **Estudio → Instalar Lola**. Si la tarjeta está ocupada en ese momento, habla Dora y te lo dice |
| **Música** | No | Se compone en tu equipo (ACE-Step) |
| **Modelos locales con Ollama** | Los pequeños, en el procesador: más lentos | Los medianos caben según la memoria de la tarjeta (4 a 8 GB) |
| **Escribir código** | Lo hacen las IAs de internet: no depende de tu tarjeta | Igual |

## Más

- [USO.md](USO.md) — el día a día: proyectos, Laboratorio, tablero, memoria y trabajar desde OpenCode.
- [INSTALAR.md](INSTALAR.md) — instalación detallada y qué hacer si el Doctor marca algo en rojo.
- [ALCANCE.md](ALCANCE.md) — qué hace, qué no hace y sus límites.
- [SEGURIDAD.md](SEGURIDAD.md) — privacidad y seguridad, con honestidad.
- [CONTRIBUIR.md](CONTRIBUIR.md) — para quien quiera aportar. Si copias el repositorio en vez de usar el
  instalador, abre `Neutron.bat`: prepara todo solo.
- [LICENSE](LICENSE) — MIT: libre para usar, cambiar y compartir, conservando la firma del autor.

## In English

Neutron gives the AI you already use (Claude Code, Codex, OpenCode or any MCP client) a team behind it. You ask in
plain words; it splits the work across several AIs (free ones first), builds it in a separate copy of your project,
tests it in a sandbox and shows it to you. Nothing reaches your project until you approve it. After installing, open
your AI and say «Neutron, what can you do?». Windows 10/11. Download the installer from
[Releases](https://github.com/johanesteb94/Neutron-Public/releases/latest).

**Test your app before you hand it over:** `probar_flujo` uses it the way a person would (a small local AI proposes
each step, code decides whether it passed) and `prueba_seguridad` looks for common flaws. First set the project's
`probar` (start command) and `salud` (health URL) in **Projects → Profile**.

> ⚠ **The app security test (`prueba_seguridad`) is in BETA and still being tested: use it at your own risk.** It
> runs a disposable, offline copy of *your own* app and sends harmless test inputs to find common flaws (SQL
> injection, XSS, leaked files). It helps, but it is not a guarantee your app is safe and does not replace a
> professional review. Only for your own software, never for other people's systems.
