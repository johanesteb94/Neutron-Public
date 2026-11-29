# ADR-0002: Los proyectos solo_local nunca salen a la nube

- Estado: aceptada
- Fecha: 2026-10-21
- Autor: claude
- Archivos: puente/privacidad.py

## Contexto
Algunos proyectos tienen datos personales (memorias, reuniones) que no deben llegar a ningún proveedor externo.

## Decisión
Toda herramienta que manda contenido a la nube pasa por privacidad.exigir_nube(); los proyectos solo_local solo usan modelos locales, y esa privacidad se hereda en worktrees, contexto, lecciones y sincronización.

## Alternativas descartadas
- Confiar en que cada herramienta lo revise por su cuenta: un atajo olvidado filtra datos.

## Consecuencias
Algunas funciones (IAs web, APIs) no existen para esos proyectos.
