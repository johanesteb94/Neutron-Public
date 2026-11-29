# ADR-0006: En el equipo personal solo Producción

- Estado: reemplazada por ADR-0010
- Fecha: 2026-11-11
- Autor: claude
- Archivos: scripts/armar_usb.ps1, puente/doctor.py

## Contexto
Decisión del 2026-11-11: se desarrolla solo en la oficina; lo importante es poder llevar Neutron en una USB.

## Decisión
El equipo personal recibe solo la app instalada (scripts\armar_usb.ps1 deja el instalador y un LEEME); el Doctor descarga allá los modelos locales que falten.

## Alternativas descartadas
- Repositorio privado en GitHub para desarrollar en los dos equipos.
- Repositorio git dentro de OneDrive.

## Consecuencias
No hay copia de desarrollo en el equipo personal.
