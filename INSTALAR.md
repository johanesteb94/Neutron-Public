# Instalar Neutron

Guía paso a paso para Windows 10 u 11. No hace falta saber programar: sigue el
orden y al final tendrás Neutron funcionando.

## 1. Programas que Neutron necesita

Instala (o comprueba que ya tienes) estos programas. Todos son gratuitos:

1. **Python 3.12** — desde [python.org](https://www.python.org/downloads/).
   Al instalar, marca las casillas **«Add python.exe to PATH»** y **«py launcher»**.
2. **Git** — desde [git-scm.com](https://git-scm.com/download/win). Sirve para
   que Neutron haga copias de tu proyecto y pueda deshacer cambios.
3. **Node.js LTS** — desde [nodejs.org](https://nodejs.org/). Hace falta para
   instalar OpenCode, la herramienta que escribe el código.
4. **OpenCode 2** (app de escritorio) — desde [opencode.ai](https://opencode.ai).
   Es la que permite usar los modelos gratuitos que escriben código. (Neutron
   también puede instalarse OpenCode con Node.js, pero los modelos gratis solo
   responden con la app 2.)

### Opcionales

- **Claude Code** u otra IA que hable MCP — para coordinar a Neutron desde ella.
- **Ollama** — desde [ollama.com](https://ollama.com). Solo si quieres resúmenes
  y auditorías 100 % locales (para proyectos `solo_local`).
- **uv** — un instalador rápido de Python. Neutron lo usa para preparar entornos
  sin tocar el tuyo; si no está, Neutron usa lo que ya tienes.

## 2. Tus llaves (opcional)

Las tareas de código funcionan sin llaves, con los modelos gratis de OpenCode. **El modo simple necesita
hoy una llave de DeepSeek o de OpenCode Go.** Qué pide cada función está en [ALCANCE.md](ALCANCE.md).

1. Abre Neutron y, en el modo experto, entra a **Doctor → Tus llaves**.
2. Pega cada llave y guárdala. El panel no vuelve a mostrarla completa.
3. Quedan en el archivo `.env`, junto a Neutron. **Nunca lo subas a git ni lo compartas.**

Neutron guarda las llaves solo en `.env` y no se las da a OpenCode: usa un
intermediario local (el «broker») que pone la llave en cada petición.

## 3. Primer arranque

**Lo más fácil: el instalador.** Descarga `NeutronSetup-….exe` desde
[Releases](https://github.com/johanesteb94/Neutron-Public/releases/latest), ábrelo y sigue los pasos (no pide
administrador). Al terminar, abre **Neutron** desde el menú Inicio. Para actualizar, instala el nuevo encima:
conserva tus proyectos, llaves y datos.

**Si copiaste el repositorio** (para aportar código):

1. Doble clic en **`Neutron.bat`**.
2. La primera vez tarda unos minutos: revisa el equipo, instala lo que falta, crea tu `.env` y
   abre el panel en tu navegador. Si prefieres una ventana propia, doble clic en
   **`Neutron-app.bat`** (lo mismo, con ventana nativa; si falta WebView2, usa el navegador).
3. Deja esa ventana abierta mientras uses Neutron.

## 4. Si el Doctor marca algo en rojo

El panel tiene una pestaña **Doctor** que revisa tu equipo. Cada línea tiene una
marca: ✓ bien, ! aviso, ✗ error.

- Si sale algo en **rojo (✗)**, léelo: al lado dice cómo arreglarlo. Muchos
  arreglos tienen un botón que lo hace solo.
- Lo más común: que falte algún programa (Python, Git, Node, OpenCode), que las
  llaves no estén, o que git no confíe en la carpeta porque llegó de otro equipo
  (lo arregla `Neutron.bat` solo al arrancar).
- Si necesitas ayuda, el Doctor tiene un botón **«Copiar diagnóstico»** para
  compartir un resumen sin tus llaves ni contraseñas.
