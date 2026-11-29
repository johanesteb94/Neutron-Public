# Neutron ⚛

Pasa de una idea a algo que funciona usando IAs gratis o baratas, sin perder el control.

> **Versión preliminar.** Funciona a diario en el equipo de su autor, pero todavía no se ha probado con
> personas no técnicas ni en un Windows recién instalado. Antes de empezar, lee
> **[ALCANCE.md](ALCANCE.md)**: qué hace, qué necesitas y qué no hace.

Neutron reparte el trabajo entre varias IAs. Las gratis o muy baratas escriben el código y, si quieres, una
IA principal como Claude coordina y revisa. Tú ves todo en un **panel**: qué se pidió, qué respondió cada
IA, si el resultado funciona y cuánto costó. **Nada entra a tu proyecto sin tu aprobación**: cada tarea se
hace en una copia aparte.

Licencia: **MIT** — libre para usar, modificar y compartir, incluso
comercialmente, conservando el aviso de autoría de [LICENSE](LICENSE).

## Qué hace por ti

- **Laboratorio**: cada tarea se hace en una copia aparte de tu proyecto. Ves
  los cambios, los tests en verde o en rojo y, si es una página web, la vista
  previa funcionando. Si sirve, «Integrar»; si no, «Reintentar» con otro modelo
  o «Descartar». Tu proyecto no cambia hasta que tú lo decides.
- **Escalera de modelos**: empieza con un modelo gratis. Si falla o no pasa los
  tests, pasa solo al siguiente escalón; lo de pago (centavos) se usa únicamente
  si hace falta, y con un tope de gasto.
- **Privacidad `solo_local`**: marca un proyecto como `solo_local` y nada de su
  contenido sale a internet (ni APIs ni IAs web).
- **Consejo de IAs**: pide a varias IAs gratis que critiquen una idea o un plan
  en paralelo, para tener una segunda (y tercera) opinión antes de decidir.
- **Auditoría local**: revisa tu código en busca de llaves, contraseñas y
  problemas de seguridad, con modelos que corren en tu propio equipo (nada sale
  a internet).
- **Memoria**: guarda el contexto de cada proyecto para retomar el trabajo sin
  releerlo todo desde cero.
- **Doctor**: revisa tu equipo y te dice qué falta y cómo arreglarlo.
- **Úsalo desde OpenCode**: también puedes pedirle a Neutron desde OpenCode y,
  al terminar, «entregar a Claude» lo avanzado para que lo revise.

## Qué necesitas

- Windows 10 u 11.
- [Python 3.12](https://www.python.org/downloads/).
- [Git](https://git-scm.com/download/win).
- [Node.js LTS](https://nodejs.org/) (para instalar OpenCode, el que escribe el código).
- La app de escritorio de **OpenCode 2**, desde [opencode.ai](https://opencode.ai) (con ella funcionan los modelos gratis).
- Opcional: [Ollama](https://ollama.com) para resúmenes y auditorías 100 % locales.
- Opcional: [Claude Code](https://claude.com/claude-code) u otra IA que hable MCP, para coordinar desde ella.
- Llaves, según lo que uses ([ALCANCE.md](ALCANCE.md)). Las tareas de código funcionan sin llaves con los modelos
  gratis de OpenCode; **el modo simple necesita hoy una llave de DeepSeek o de OpenCode Go**.

## Instalación rápida

1. Descomprime la carpeta `Neutron` donde quieras (también sirve en una USB).
2. Doble clic en **`Neutron.bat`**. La primera vez tarda unos minutos: instala lo
   que falta y abre el panel en tu navegador.
3. En el panel, entra a **Doctor**: si algo sale en rojo, dice cómo arreglarlo.
4. Sigue [USO.md](USO.md) para tu primer proyecto.

Cada vez que quieras usarlo, doble clic en `Neutron.bat` y deja esa ventana abierta.
Si prefieres una ventana de app en vez del navegador, usa **`Neutron-app.bat`**
(pywebview; si falta WebView2 o la ventana no abre, cae al navegador).

## Documentación

- [ALCANCE.md](ALCANCE.md) — qué hace, qué necesita y qué no hace.
- [INSTALAR.md](INSTALAR.md) — instalación paso a paso.
- [USO.md](USO.md) — cómo usarlo día a día.
- [SEGURIDAD.md](SEGURIDAD.md) — privacidad y límites.
- [CONTRIBUIR.md](CONTRIBUIR.md) — para quien quiera aportar código.
- [LICENSE](LICENSE) — licencia MIT: libre, conservando la firma del autor.

## In English

Neutron is an early preview that helps you go from an idea to something that works, using free or cheap
AIs. They write the code in a separate copy; you watch everything in a local panel, and nothing reaches your
project without approval. It works on Windows 10/11 and starts with `Neutron.bat`.
Projects marked `solo_local` never send their content to the internet. See the
other files for installation, usage, security and contribution guides.
