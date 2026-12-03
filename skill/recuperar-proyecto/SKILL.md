---
name: recuperar-proyecto
description: Arreglar un proyecto cuando la persona dice que «no funciona», «se dañó», «sale un error», «ya no abre», «antes servía» o pega un mensaje de error, sobre todo si no programa. Primero que vuelva a funcionar (deshacer lo último si hace falta), luego reproducir el fallo con una prueba, arreglarlo con un encargo que tenga esa prueba como criterio, comprobarlo como lo usaría la persona y explicarle en palabras sencillas qué pasó. Usa las herramientas MCP de Neutron diagnosticar, deshacer_tarea, revisar_pagina, probar_tarea, veredicto y lecciones.
---

# Recuperar un proyecto que «no funciona»

Quien no programa no puede decir qué falló: dice lo que ve. El trabajo es pasar de «se dañó» a **una prueba que falla**
y de ahí a **una prueba que pasa**, sin adivinar y sin dejar a la persona frente a un error en inglés.
Orden fijo: **que vuelva a servir → entender → reproducir → arreglar → comprobar como la persona → explicar.**

## 1. Escuchar (dos minutos, no más)

Pregunta solo lo que falta, en palabras de todos los días:
- ¿Qué hacías cuando pasó? ¿Qué esperabas ver y qué viste?
- ¿Pasa siempre o a veces? ¿Desde cuándo? ¿Cambió algo antes (una tarea traída, una actualización, otro equipo)?
- El mensaje **completo**: que lo copie tal cual o mande una captura. Una traza a medias lleva a arreglar otra cosa.

No pidas «abre la consola» ni «corre este comando» a quien no programa: búscalo tú (registro de la app, log del
servidor, `revisar_pagina` para ver los errores de consola de una página).

## 2. Si algo que la persona usa está roto, primero que vuelva a servir

- Si empezó tras traer una tarea: `deshacer_tarea(proyecto=..., que_fallo="lo que se dañó")` deja en *Por aprobar*
  volver a la versión anterior (revierte lo último que se trajo con un commit nuevo; la persona lo aprueba con un clic;
  nada se revierte solo). O la persona misma: Proyectos → «↩ Volver a la versión anterior». **Di siempre qué falló**:
  queda como lección del proyecto y el arreglo siguiente no repite el error. Si fue una publicación a producción: «Deshacer la última» en Proyectos.
- Dile qué se va a deshacer y qué se pierde mientras tanto. Arreglar con calma viene después.

## 3. Reproducir antes de arreglar

- **Con traza** (Python, Node, Rust): `diagnosticar(proyecto, error)`. Ubica el archivo y la línea del proyecto y las
  pruebas que cubren esa función. En Python, un modelo local escribe una prueba mínima que **solo cuenta si falla con
  la misma excepción en la misma línea**, y propone la causa con una cita comprobada en el código. Si reprodujo,
  trae el borrador del encargo del arreglo.
- **Sin traza** (se ve mal, un botón no hace nada, una página en blanco): `revisar_pagina(proyecto, ruta, temas=True,
  movil=True)` para errores de consola y capturas; para un flujo con clics, la skill browser-automation.
- **No se reproduce**: no arregles a ciegas. Di qué probaste, pide el dato que falta (la hora, el archivo que usó, el
  equipo) y deja un pendiente en el tablero con lo que se sabe.
- `lecciones(proyecto)`: si este fallo ya pasó antes, la lección dice qué fue.

## 4. Arreglar con la prueba como criterio

- El encargo (skill preparar-encargo) lleva **la prueba que reproduce el fallo** como primer criterio: «esta prueba
  falla hoy y debe pasar». Corrige el borrador de `diagnosticar` si nombra mal un archivo.
- Una o dos líneas evidentes: hazlo directo, pero igual con la prueba primero.
- Arregla la causa, no el síntoma: tapar la excepción con un `try` que no hace nada **no** es un arreglo.

## 5. Comprobar como lo usaría la persona

- Que pasen la prueba nueva y la suite (`probar_tarea(n)`), y `veredicto(tarea=n)` antes de traerla.
- Y además, **repetir lo que hizo la persona** (abrir la página, apretar el botón, cargar el archivo): `revisar_pagina`
  o browser-automation. Las pruebas en verde con la pantalla rota no cuentan.

## 6. Explicarle (sin culpar a nadie)

Tres frases, sin jerga (la jerga va en un «detalle» aparte si la pide):
- **Qué pasó**: «El programa se confundía cuando el archivo traía punto y coma en vez de comas».
- **Qué se hizo**: «Ahora entiende los dos. Lo probé con tu archivo y con uno vacío».
- **Qué hacer si vuelve**: «Si vuelve a salir, mándame el mensaje completo». Si hubo que deshacer algo, di si ya se
  recuperó o qué falta.

## Lo que no se hace

- Pedir a la persona que borre carpetas, reinstale o ejecute comandos «a ver si así».
- Arreglar sin haber visto fallar la prueba.
- Decir «ya quedó» sin haberlo comprobado en la vista de la persona.
- Desactivar pruebas, validaciones o reglas de seguridad para que «funcione» (skill desarrollo-seguro).
