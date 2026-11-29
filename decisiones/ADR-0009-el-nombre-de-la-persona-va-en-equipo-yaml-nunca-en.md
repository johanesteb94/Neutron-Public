# ADR-0009: El nombre de la persona va en equipo.yaml, nunca en el código

- Estado: aceptada
- Fecha: 2026-11-12
- Autor: claude
- Archivos: puente/asesores_web.py

## Contexto
Los agentes se presentan ante las IAs web; la persona no quiere que la llamen «mi dueño» sino por su nombre, y la regla 5 prohíbe datos personales en el código o en el paquete para compartir.

## Decisión
El saludo usa `persona:` de equipo.yaml de cada equipo (no viaja por git); sin persona, un saludo neutro.

## Alternativas descartadas
- Escribir el nombre en el código: llegaría al paquete público.

## Consecuencias
Cada equipo debe poner su persona en su equipo.yaml.
