# ADR-0010: La memoria USB lleva el programa y también el código de Neutron

- Estado: aceptada
- Fecha: 2026-11-12
- Autor: claude
- Archivos: scripts/armar_usb.ps1, scripts/Guardar en mi memoria.bat, scripts/LEEME-desarrollo.txt

## Contexto
El 2026-11-12 se pidió poder seguir desarrollando Neutron en otro equipo y llevar una copia identificable. Copiar la carpeta de desarrollo tal cual arrastra varios GB que son de cada equipo (.venv, cache-uv, worktrees, datos) y no sirven en otro.

## Decisión
Neutron-USB/Neutron para llevar trae «1 - Instalar Neutron» (instalador + LEEME) y «2 - Codigo de Neutron» (un git bundle de main con todo el historial, Neutron-codigo-<fecha>-<commit>.bundle, ~1 MB). «Guardar en mi memoria.bat» la pone al día y la copia a la memoria.

## Alternativas descartadas
- Copiar la carpeta de desarrollo entera: varios GB y cosas de cada equipo.
- Repositorio privado en GitHub: requiere cuenta y push.

## Consecuencias
En el otro equipo se clona el bundle y se arma su propio .venv. No hay que desarrollar en los dos equipos a la vez sin traer los cambios del otro.
