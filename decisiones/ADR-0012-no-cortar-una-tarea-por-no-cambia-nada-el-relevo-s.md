# ADR-0012: No cortar una tarea por «no cambia nada»: el relevo sigue siendo por fallo o por silencio

- Estado: aceptada
- Fecha: 2026-11-18
- Autor: claude
- Archivos: puente/laboratorio.py, puente/panel/oficina.html, DISENO_OBRA_EN_VIVO.md

## Contexto
Se propuso pasar una tarea a otro modelo si no avanzaba en unos 6 minutos sin escribir archivos. Se midió en el historial desde el 2026-10-25 el mayor tiempo sin escribir de cada intento.

## Decisión
No se agrega el corte por falta de cambios. Se mantienen el freno por silencio (60 s en los gratis, 300 s en Go) y el paso al fallar; el relevo que ya ocurre se hace visible en la oficina.

## Alternativas descartadas
- Corte a los 6 u 8 minutos sin cambios en el worktree (descartado por la medición)

## Consecuencias
Intentos buenos (57): mediana 4,0 min y p90 11,1 min sin escribir; malos (86): mediana 1,6 y p90 6,8. El corte habría matado 13 buenos por cada 4 malos. Si cambia el patrón, volver a medir con el mismo cálculo antes de reabrirlo.
