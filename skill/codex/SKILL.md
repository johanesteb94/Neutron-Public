---
name: codex
description: Usar Codex CLI (el agente de código de OpenAI) en este equipo, con el plan de ChatGPT del dueño, para código denso o profundo que OpenCode no resolvió, o para una segunda revisión de un cambio importante. Usar cuando el dueño diga «usa Codex», «pásaselo a Codex» o «que lo revise Codex», o cuando una tarea delegada falló en la escalera de Neutron y vale la pena un modelo fuerte. Explica cómo instalarlo e iniciar sesión (lo hace el dueño), cómo correrlo sin ventanas (codex exec) dentro de una copia de trabajo aislada, y cómo revisar lo que devuelve.
---

# Codex local (codex exec)

Codex CLI corre en este equipo con la cuenta de ChatGPT del dueño: **su cupo es limitado y es del dueño**. Se usa
para lo que vale la pena (código denso, un fallo que OpenCode no resolvió, una segunda revisión), no para lo que
OpenCode gratis o un modelo local ya hacen bien. Lo que devuelve es una **propuesta**: el diff y las pruebas deciden.

## 1. Instalar e iniciar sesión (lo hace el dueño, una vez por equipo)

```powershell
npm install -g @openai/codex          # o: powershell -ExecutionPolicy ByPass -c "irm https://chatgpt.com/codex/install.ps1 | iex"
codex                                  # la primera vez: elegir «Sign in with ChatGPT» y entrar en el navegador
```

Claude **no** inicia sesión ni escribe credenciales: si `codex exec` dice que falta la sesión, se le pide al dueño
que abra `codex` y entre. Comprobar que está listo: `codex --version`. Antes del primer uso en una sesión, mirar las
opciones reales con `codex exec --help`: la CLI cambia y esta skill no debe inventar banderas.

## 2. Antes de llamarlo

- **Privacidad**: nunca un proyecto `solo_local` (proyectos.yaml): Codex es un modelo en la nube. Nada de `.env`,
  llaves ni datos personales en el encargo.
- **Cupo**: si el dueño dijo que tiene pocos usos, preguntar antes de cada uno y anotar en el tablero en qué se gastó.
- **Copia aislada, nunca la carpeta real**: un worktree de Neutron (`worktrees\<proyecto>-<n>`, lo crea
  `laboratorio.delegar_inicio`) o uno propio: `git -C <repo> worktree add <ruta-en-worktrees> -b codex/<tema>`.
- **El encargo** se escribe con la skill `preparar-encargo` (objetivo, archivos permitidos, no tocar, criterios
  verificables y su línea `VERIFICACIÓN:`) y se guarda en un archivo; así sale al primer intento y gasta menos.
- **Las skills de su tipo de trabajo** (las mismas que recibiría OpenCode: video, interfaz, documentos o codigo):
  `.venv\Scripts\python.exe scripts\paquete_skills.py <worktree> <encargo.md> [paquete]` las copia a
  `<worktree>\.neutron\skills\` e imprime un índice corto: agrégalo al final del encargo.

## 3. Correrlo sin ventanas

Hacer cambios (permite escribir solo dentro de la carpeta de trabajo):

```powershell
Get-Content <encargo.md> -Raw | codex exec --sandbox workspace-write --cd <worktree> -o <scratchpad>\codex-final.md -
```

Solo revisar u opinar (por defecto `codex exec` corre en solo lectura):

```powershell
codex exec --cd <repo> -o <scratchpad>\codex-revision.md "Revisa el diff de la rama X contra main: errores reales, con archivo y línea"
```

- `-` lee el encargo de la entrada estándar; `-o` / `--output-last-message` deja el mensaje final en un archivo (y lo
  imprime). `--json` da el avance como líneas JSON si hace falta seguirlo.
- Si `--cd` no existe en la versión instalada (`codex exec --help`), correr el comando desde la carpeta de trabajo.
- **Nunca** `--sandbox danger-full-access` ni `--skip-git-repo-check` sin que el dueño lo pida.
- Es largo: correrlo en segundo plano y esperar el aviso, no sondear.

## 4. Después

1. `git -C <worktree> status` y `git -C <worktree> diff`: leer TODO el diff (no hacer `cd` dentro del worktree).
2. Correr la verificación del encargo y, si toca el proyecto entero, sus pruebas completas.
3. Si sirve, traerlo como cualquier tarea (integrar en Neutron o copiar los archivos revisados) y borrar el worktree;
   si no, descartarlo y decir por qué.
4. Contarle al dueño qué hizo Codex, qué se aceptó y qué no; anotarlo en el tablero.
