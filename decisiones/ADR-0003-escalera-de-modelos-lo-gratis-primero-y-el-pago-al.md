# ADR-0003: Escalera de modelos: lo gratis primero y el pago al final

- Estado: aceptada
- Fecha: 2026-11-10
- Autor: claude
- Archivos: puente/laboratorio.py, puente/cupos.py, config/orquestador.yaml

## Contexto
Medido el 2026-11-10: de 257 intentos de código casi ningún fallo era del código, sino de cupos y conexiones; el plan con cupo se agotaba a mitad de semana.

## Decisión
Cada tarea empieza por el modelo gratis y baja de escalón solo si falla: gratis → Gemini → plan Go (con ración por día, semana y mes entre los dos equipos) → IA web con la sesión del usuario → API de pago con tope de gasto. El siguiente recibe un relevo con lo que hizo el anterior.

## Alternativas descartadas
- Elegir el mejor modelo siempre: agota el cupo en días.
- Una escalera larga de muchos gratis: lentitud sin mejorar el acierto.

## Consecuencias
Pedir un modelo de pago a mano también respeta la ración.
