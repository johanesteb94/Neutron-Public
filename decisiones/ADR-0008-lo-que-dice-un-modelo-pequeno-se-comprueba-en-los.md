# ADR-0008: Lo que dice un modelo pequeño se comprueba en los datos

- Estado: aceptada
- Fecha: 2026-11-11
- Autor: claude
- Archivos: puente/vigilantes.py, puente/lecciones.py, puente/terminado.py

## Contexto
En vivo, bonsai dijo «versión 2.7» cuando era la 2.2.7, y escribió lecciones con archivos inventados.

## Decisión
Todo lo que un modelo local afirma (vigilantes, lecciones, criterios de terminado) trae una cita que debe aparecer en los datos, y sus números tal cual; lo que no se comprueba no se avisa ni se guarda.

## Alternativas descartadas
- Confiar en el modelo pequeño: inventa.
- Usar siempre un modelo grande: gasta cupo en tareas simples.

## Consecuencias
Se pierden algunas pistas válidas mal citadas, a cambio de no propagar invenciones.
