# ADR-0001: Una copia de trabajo (git worktree) por tarea

- Estado: aceptada
- Fecha: 2026-10-21
- Autor: claude
- Archivos: puente/aislamiento.py, puente/laboratorio.py, puente/jaula.py

## Contexto
Los ejecutores (modelos por OpenCode) proponen cambios que pueden estar mal; el proyecto real no debe cambiar hasta que alguien los revise, y varias tareas deben poder correr a la vez.

## Decisión
Cada tarea de código trabaja en su propio git worktree con su propio .venv (uv), dentro de una jaula sin llaves ni red. Lo aprobado entra a la rama neutron/dev y de ahí al proyecto.

## Alternativas descartadas
- Editar directamente en el proyecto real: un error lo rompe y no hay vuelta atrás limpia.
- Copiar la carpeta entera por tarea: lento y sin historial.

## Consecuencias
Integrar exige revisar el diff y pasar las pruebas. No se debe hacer cd dentro de worktrees\ (Windows no deja borrarlos).
