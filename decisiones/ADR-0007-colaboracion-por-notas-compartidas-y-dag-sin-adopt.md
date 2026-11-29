# ADR-0007: Colaboración por notas compartidas y DAG, sin adoptar CAMEL ni Eigent

- Estado: aceptada
- Fecha: 2026-11-12
- Autor: claude
- Archivos: puente/obra.py, puente/pizarra.py, puente/colaboracion.py

## Contexto
Neutron sabía asignar pero no colaborar. Eigent/CAMEL Workforce lo resuelven con un canal de resultados y notas compartidas, pero traen React, Electron, PostgreSQL y Docker.

## Decisión
Se replicó el patrón, no la dependencia: obras con segmentos en DAG y un dueño por archivo; cada ejecutor deja su nota y Neutron la pasa en la pizarra a los segmentos que dependen de él, y lanza lo desbloqueado.

## Alternativas descartadas
- Usar CAMEL Workforce como dependencia: dos fuentes de verdad sobre tareas.
- Memoria compartida de todo el historial: cara y ruidosa.

## Consecuencias
Un dependiente recibe la nota (interfaces) del anterior, no su código; el código se junta al integrar.
