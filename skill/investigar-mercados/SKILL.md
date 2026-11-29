---
name: investigar-mercados
description: Investigación de mercados con cifras verificables, pensada para mercadeo de educación superior en Colombia (competencia, oferta y demanda de programas, matrícula, graduados, Saber Pro/TyT, población) y para cualquier estudio de mercado. Usar cuando el dueño pida «¿quién tiene más estudiantes en X?», «cómo va la competencia», «qué programas crecen», «haz un informe de mercado», «busca datos de…», «tendencias», «precios», o prepare una presentación o decisión de mercadeo. Usa las herramientas MCP de Neutron datos_abiertos (datos.gov.co), investigar_web y los asesores web.
---

# Investigar mercados

La regla de oro: **ninguna cifra sin fuente**. Cada número del informe lleva de dónde salió (conjunto, consulta y
fecha). Lo que no se puede comprobar se dice como hipótesis, no como dato.

## Las capas, en este orden

1. **Datos oficiales** (`datos_abiertos`, datos.gov.co, API pública del Estado, sin llave, sin IA): lo más fiable.
   - `accion="buscar", texto="..."` → conjuntos con id y columnas. Luego `accion="columnas", id=...` para saber qué
     significa cada campo **antes de sumar** (un conjunto puede mezclar años y semestres: filtra con `where`).
   - `accion="ranking"` para «quién tiene más»; `accion="consultar"` con SoQL para lo demás.
   - `guardar_como="nombre"` deja CSV (se abre en Excel) y su procedencia en `datos/mercados/`.
   - Probados (2026-11-20): `5wck-szir` matrícula de educación superior del MEN 2015–2024 (por institución,
     programa, municipio, nivel, metodología, género, año y semestre); `y9ga-zwzy` matrícula por municipio y nivel;
     `u37r-hjmu` Saber Pro y `iwgf-bkfk` Saber TyT 2018–2022 (anonimizados).
2. **Páginas oficiales** (`investigar_web` con `urls`): MEN/SNIES, OLE, DANE, ICFES. Extrae con cita textual; solo lee
   sitios de la lista blanca (`investigar.sitios`). Si una fuente no está, pídele al dueño que la apruebe.
3. **Asesores web** (`asesor_web`, `consejo_ias`): para ideas, marcos de análisis, borradores del informe y
   tendencias generales. Lo que digan es opinión: **cualquier cifra suya se verifica en la capa 1 o 2** o va marcada
   como «sin verificar». Nunca les mandes datos personales ni internos de la universidad.

## Informes típicos (qué fuente alimenta cada uno)

| Informe | Fuente |
|---|---|
| Competencia: cuota de matrícula por institución en un programa o región | `5wck-szir` (ranking por institución con `where` de programa, departamento y año) |
| Oferta y demanda: qué programas crecen o caen | `5wck-szir` por año (compara años con `group` año) |
| Mercado potencial por municipio | `y9ga-zwzy` + población del DANE |
| Calidad comparada | Saber Pro/TyT (`u37r-hjmu`, `iwgf-bkfk`) por institución y programa |
| Empleabilidad y salarios de egresados | OLE (página oficial, capa 2) |
| Precios de matrícula | SNIES (capa 2); si no hay dato abierto, dilo |

## Entrega

- Para el dueño, en palabras simples: la respuesta primero, luego la tabla, luego las fuentes con su enlace y fecha.
- Señala lo que puede engañar: participación calculada sobre el top y no sobre el total, años incompletos, nombres de
  instituciones escritos distinto.
- Para presentar: una página HTML (skill `diseno`) o un CSV para Excel. Con video o música, la skill `video-por-codigo`.

## Lo que NO se hace

- Raspar sitios privados (competidores, LinkedIn, portales de empleo) ni saltarse sus términos de uso.
- Tratar datos personales (Ley 1581 de 2012, Habeas Data): solo datos agregados o anonimizados.
- Presentar como dato lo que dijo un modelo de IA.
