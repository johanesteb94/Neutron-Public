# ADR-0005: Memorias y llaves por OneDrive; el disco portátil solo lleva el instalador

- Estado: aceptada
- Fecha: 2026-11-07
- Autor: claude
- Archivos: puente/nube.py, scripts/instalador.ps1

## Contexto
El 2026-11-07 se vio: «el encuentro por disco así no va a funcionar»; copiar o fusionar carpetas entre equipos daba choques.

## Decisión
Llaves (.env), proyectos, memorias de Claude, tablero, bandeja, lecciones e instantánea del historial viajan por OneDrive (carpeta «Neutron memorias»), sin lo solo_local; el código llega con el instalador.

## Alternativas descartadas
- Disco de encuentro con fusiones git: frágil para quien no programa.

## Consecuencias
Cada equipo instala con el instalador; las rutas de proyectos van en equipo.yaml de cada equipo.
