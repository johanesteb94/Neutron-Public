---
name: documentar-para-usuarios
description: Escribir para quien USA lo que se construyó, no para quien lo programa (guía de primeros pasos, «cómo hago…», preguntas frecuentes, qué hacer cuando sale un error, notas de lo nuevo en una versión y textos de la propia pantalla con sus botones, mensajes y estados vacíos). Usar cuando pidan «un manual», «instrucciones», «explícale cómo se usa», «un tutorial», «qué cambió», «una guía para mi equipo», «que lo entienda cualquiera»; al entregar algo a personas que no programan; y al escribir mensajes de error o de ayuda. Comprueba cada paso abriendo el programa de verdad.
---

# Documentar para quien lo usa

La persona no quiere saber cómo está hecho: quiere **lograr algo** («sacar el informe del mes») y saber **qué hacer
cuando algo sale mal**. Si un paso no se puede seguir mirando la pantalla, está mal escrito.

## 1. Antes de escribir

- **Para quién**: qué sabe ya, desde dónde lo va a leer (celular, impreso, junto a la app) y qué quiere lograr.
- **Las tareas reales**: 3 a 7 cosas que de verdad va a hacer, en sus palabras. Esas son las secciones; no los menús
  ni los archivos del programa.
- **Ábrelo y hazlo tú**: cada paso se escribe mientras se hace en el programa de verdad, con los nombres **exactos**
  de botones y pantallas como aparecen. Un paso que no comprobaste, no va.

## 2. Qué escribir (de lo más útil a lo menos)

1. **Primeros pasos** (una página): qué es en una frase, cómo se abre, y la primera tarea completa de principio a
   fin, hasta ver el resultado.
2. **«Cómo hago…»**: una por tarea. Título con el verbo («Cómo agregar una sede»), pasos numerados, una acción por
   paso, y al final **cómo sé que salió bien** («verás la sede en la lista con un ✓»).
3. **Si algo sale mal**: cada mensaje de error que puede ver, qué significa y qué hacer, con su texto exacto para que
   lo encuentre buscando. Y a quién escribir, con qué datos (el mensaje completo, qué estaba haciendo).
4. **Preguntas frecuentes**: solo las que de verdad alguien hizo o va a hacer.
5. **Qué cambió** (en cada versión): lo que ahora puede hacer o lo que se mueve de lugar, nunca la lista de commits.

## 3. Cómo se escribe

- Palabras de todos los días; la jerga que no se pueda evitar se explica la primera vez («la carpeta de respaldo, donde
  se guarda una copia antes de cada cambio»).
- Frases cortas, en segunda persona y en presente: «Aprieta **Guardar**». Los nombres de botones, en negrita y tal
  cual.
- Un ejemplo concreto vale más que una regla: datos de ejemplo verosímiles, **nunca datos reales** de nadie.
- Capturas solo donde ayudan a encontrar algo; `revisar_pagina(proyecto, ruta)` las toma de una página del proyecto.
  Que la captura no muestre datos personales ni llaves.
- Nada de «simplemente», «obviamente», «fácil»: si no le sale, se siente torpe.

## 4. Los textos de la propia pantalla

Muchas veces la mejor documentación es que la pantalla se explique sola (skill diseno, §2):
- Un **botón** dice el resultado: «Traer a mi proyecto», no «Ejecutar».
- Un **error** dice qué pasó, qué hacer y ofrece el botón para hacerlo: «No encontré el archivo *ventas.xlsx*. Elige
  otro o revisa que no lo hayas movido. [Elegir archivo]». Nunca una traza.
- Un **estado vacío** guía: «Aún no tienes sedes. [Agregar la primera]».

## 5. Dónde dejarla y en qué formato

- Junto al proyecto, donde la persona lo encuentre: `GUIA.md` o `AYUDA.md` en la carpeta, o una página de ayuda
  dentro de la app. Si la pide en Word o PDF, con la skill docx o pdf.
- Para mostrar un flujo, un video corto narrado puede servir más que una página: skills video-por-codigo y
  direccion-de-arte, con la voz local de Neutron.
- Cuando cambie el programa, cambia la guía en el mismo trabajo: una guía vieja confunde más que ninguna.

## 6. Comprobar antes de entregar

- Sigue la guía tú, desde cero, solo con lo que está escrito. Donde dudaste, falta un paso.
- Si se puede, que la lea alguien que no la escribió (o una IA web con la guía y una captura: «¿qué no entiendes?»).
  Es una opinión: se valida.
