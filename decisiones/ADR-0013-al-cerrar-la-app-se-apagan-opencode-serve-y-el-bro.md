# ADR-0013: Al cerrar la app se apagan OpenCode serve y el broker si no hay tareas en curso

- Estado: aceptada
- Fecha: 2026-11-18
- Autor: claude
- Archivos: puente/arranque.py, puente/opencode.py, puente/broker.py, puente/escritorio.py

## Contexto
OpenCode serve y el broker se lanzan desprendidos para que el MCP de Claude Code los use sin la app; al cerrar la ventana quedaban vivos y el dueño lo vio como procesos fantasma.

## Decisión
arranque.apagar_servicios los cierra al cerrar la app si ninguna tarea está en_curso y detiene al vigilante para que no los relance; con una tarea en curso quedan encendidos. laboratorio.delegar_inicio los vuelve a levantar cuando hacen falta.

## Alternativas descartadas
- Dejarlos siempre vivos (como antes)
- cerrarlos siempre aunque haya una tarea (la mataría)

## Consecuencias
Probado en la app instalada: cero procesos de Neutron al cerrar. El neutron-mcp que cuelga de claude.exe es el MCP de la sesión de Claude y vive con ella. Un instalador que cierra la app a la fuerza puede dejar un OpenCode huérfano; la siguiente apertura lo adopta.
