# Neutron ⚛

**Crea y arregla programas con varias inteligencias artificiales, aunque no sepas programar.**
Tú pides con tus palabras; las IAs trabajan en una copia aparte; tú ves todo y decides con un botón.

### ⬇ [Descargar el instalador para Windows](https://github.com/johanesteb94/Neutron-Public/releases/latest)

Doble clic en `NeutronSetup-….exe`, siguiente, siguiente. No pide permisos de administrador. Al abrirlo,
el **Doctor** te dice qué le falta a tu equipo y cómo conseguirlo.

[![Ver el video de presentación (1 minuto)](medios/video-portada.jpg)](https://github.com/johanesteb94/Neutron-Public/releases/latest/download/neutron-presentacion.mp4)

▶ **[Ver el video de presentación (1 minuto, con voz y subtítulos)](https://github.com/johanesteb94/Neutron-Public/releases/latest/download/neutron-presentacion.mp4)**
— hecho por el propio Neutron, en un computador, sin servicios de video en la nube.

![La oficinita de Neutron: los ayudantes trabajando](medios/oficinita.gif)

*La oficinita: cada personaje es una IA o un ayudante de Neutron. Ves quién trabaja, en qué y cómo le fue.*

> **Versión preliminar.** Se usa a diario, pero todavía se está probando con personas que no programan.
> Si algo falla, el Doctor tiene un botón «Copiar diagnóstico» para pedir ayuda.

---

## ¿Qué hace?

1. **Pides algo con tus palabras.** «Haz una página para mi tienda», «arregla este error», «un juego para
   el navegador».
2. **Claude arma el plan y reparte el trabajo.** Las IAs gratis o de bajo costo escriben el código.
3. **Todo se hace en una copia aparte de tu proyecto.** Lo tuyo no se toca hasta que tú lo apruebas.
4. **Las pruebas corren solas** y ves el resultado: en verde si funciona, en rojo si no.
5. **Tú decides:** «Sirve», «Otro intento» (con otra IA) o «Descartar».

Además: un **modo simple** para empezar sin saber nada, un **tablero** de pendientes, **asesores**
(otras IAs web que opinan sobre una idea), **memoria** de cada proyecto para no empezar de cero y el
**Doctor**, que revisa tu equipo.

## ¿Cómo se usa?

[![Primeros pasos: cómo empezar y usarlo con Claude (40 segundos)](medios/primeros-pasos-portada.jpg)](https://github.com/johanesteb94/Neutron-Public/releases/latest/download/neutron-primeros-pasos.mp4)

▶ **[Ver «Primeros pasos» (40 segundos): cómo empezar y cómo pedirle algo a Claude](https://github.com/johanesteb94/Neutron-Public/releases/latest/download/neutron-primeros-pasos.mp4)**

1. Instala Neutron (arriba) y ábrelo.
2. En **Doctor**, sigue lo que marque en rojo (por ejemplo, instalar OpenCode).
3. Neutron se conecta solo con tu IA: **Claude Code**, **Codex** u **OpenCode**. Ábrela después de Neutron y
   escríbele «Neutron, ¿qué puedes hacer?».
4. Pide lo que quieras con tus palabras («Neutron, agrega un botón de WhatsApp a mi página»), a tu IA o desde el panel.
5. Mira el avance en el **Laboratorio** o en la **oficinita**, pruébalo y di «Sirve»: solo entonces llega a tu proyecto.

Dentro de Neutron, **Primeros pasos** (en el menú) lo explica paso a paso, con cómo agregar llaves y otras IAs.

Guía paso a paso: [USO.md](USO.md) · Instalación detallada: [INSTALAR.md](INSTALAR.md)

## ¿Por qué es seguro?

- **Nada entra a tu proyecto sin tu aprobación.** Cada tarea trabaja en su propia copia (una rama de git
  aparte). Si no sirve, se borra y tu proyecto queda igual.
- **Las pruebas corren en una «jaula»**: sin tus llaves, con internet frenado y con límites de memoria y
  de procesos. Es un freno, no una caja fuerte: lee [SEGURIDAD.md](SEGURIDAD.md).
- **Tus llaves nunca las ve la IA.** Se guardan en tu equipo y Neutron las pone por ella al conectarse.
- **Lo privado no sale.** Marca un proyecto como `solo_local` y nada de él va a internet.
- **Tope de gasto.** Lo de pago solo se usa si hace falta, con un límite por día y por mes.
- **Antes de traer algo a tu proyecto**, Neutron te da un solo veredicto: «Puedes traerlo», «Revisa esto
  antes» o «No lo traigas» (pruebas, dependencias nuevas, posibles secretos y qué podría romperse).

## ¿Dónde pasa cada cosa?

| Qué | Dónde |
|---|---|
| El código que escriben las IAs | En una copia aparte de tu proyecto (el **Laboratorio**) |
| Las pruebas | En la jaula, dentro de esa copia |
| Bocetos y diseños (páginas de prueba) | En la **vista previa** del Laboratorio, aislada de todo |
| Las opiniones de otras IAs | En **Asesores**, con la decisión que se tomó |
| Lo que está listo | En la **zona de pruebas**, hasta que eliges «Traer a mi proyecto» |
| Videos, voz y música | En el **Estudio** |

## Lo que necesitas

- **Windows 10 u 11.**
- **Una IA que coordine**, con tu cuenta: [Claude Code](https://claude.com/claude-code) (recomendado) o
  [Codex](https://developers.openai.com/codex). Neutron se conecta solo con la que tengas.
- **[OpenCode](https://opencode.ai)** (gratis): es quien escribe el código. Con su plan **Go** rinde mucho más.
- El Doctor te avisa de lo demás (Git, Python) y lo puede instalar.

**Recomendado:** Claude y OpenCode Go. Con eso Neutron hace el trabajo pesado bien y barato. Sin planes
de pago también funciona, con las versiones gratis (y sus límites).

## Extras opcionales (compatibles, se instalan cuando los quieras)

| Extra | Para qué sirve |
|---|---|
| **[Ollama](https://ollama.com)** (IA local) | Tareas pequeñas en tu propio equipo, sin internet: resumir, clasificar, revisar seguridad. Limitado por tu tarjeta de video |
| **Voz** (Piper y Kokoro) | Narrar videos con voz natural en español, sin internet. Estudio → «Instalar voz» |
| **Música** (ACE-Step) | Componer música para tus videos en tu equipo. Pide una tarjeta de video. Estudio → «Instalar música» |
| **Efectos y música libre** | Efectos de sonido hechos en tu equipo y música con licencia abierta (con su crédito) |
| **Video por código** | Animaciones y videos como el de presentación, hechos en tu computador. FFmpeg los une |
| **Otras APIs** | Agrega cualquier IA compatible (por ejemplo, una gratis con límite) desde Doctor → «Otras APIs» |
| **Asesores web** | Pregunta a ChatGPT, Gemini o DeepSeek con tu propia sesión. Úsalo según los términos de cada servicio |

## Habilidades incluidas (skills)

Neutron trae instrucciones listas para que Claude y OpenCode trabajen mejor:

- **neutron** — cómo repartir el trabajo entre las IAs y revisarlo.
- **preparar-encargo** — pedir las cosas para que salgan al primer intento.
- **desarrollo-seguro** — 13 reglas para construir para quien no programa.
- **recuperar-proyecto** — cuando «ya no funciona»: que vuelva a servir y arreglarlo bien.
- **entregar** — terminar en algo que puedas abrir y usar.
- **documentar-para-usuarios** — guías y mensajes que entiende cualquiera.
- **diseno**, **frontend-design**, **ui-ux-pro-max** — que lo que construye se vea bien.
- **direccion-de-arte**, **estilos-visuales**, **control-visual**, **video-por-codigo** — videos y
  presentaciones que no parecen de aficionado.
- **ias-web** — pedir segundas opiniones a otras IAs.
- **leer-repos** — revisar un proyecto de GitHub sin instalarlo.
- **investigar-mercados** — investigación con cifras verificables.
- **codex** — usar Codex de OpenAI para lo más difícil, si tienes su plan.

## Más

- [ALCANCE.md](ALCANCE.md) — qué hace, qué no hace y sus límites.
- [SEGURIDAD.md](SEGURIDAD.md) — privacidad y seguridad, con honestidad.
- [CONTRIBUIR.md](CONTRIBUIR.md) — para quien quiera aportar. Si copias el repositorio en vez de usar el
  instalador, abre `Neutron.bat`: prepara todo solo.
- [LICENSE](LICENSE) — MIT: libre para usar, cambiar y compartir, conservando la firma del autor.

## In English

Neutron lets non-programmers build and fix software with several AIs. You ask in plain words; Claude plans
and delegates; free or low-cost models write the code in a separate copy; tests run in a sandbox; you
approve with one click. Windows 10/11. Download the installer from
[Releases](https://github.com/johanesteb94/Neutron-Public/releases/latest).
