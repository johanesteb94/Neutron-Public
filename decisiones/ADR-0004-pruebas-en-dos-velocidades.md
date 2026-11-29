# ADR-0004: Pruebas en dos velocidades

- Estado: aceptada
- Fecha: 2026-11-10
- Autor: claude
- Archivos: puente/laboratorio.py

## Contexto
Medido el 2026-11-10: la suite completa tardaba ~10 min y corría en la tarea y otra vez al integrar: 20 min de pruebas por cambio.

## Decisión
En la tarea corren solo las pruebas del área que tocó (tests/test_<módulo>.py y pyflakes de lo tocado); la suite completa corre siempre al integrar.

## Alternativas descartadas
- Correr siempre la suite completa: lentísimo.
- No correr pruebas en la tarea: los errores llegan tarde.

## Consecuencias
Un error que solo se ve con todo junto aparece al integrar, no en la tarea.
