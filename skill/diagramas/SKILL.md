---
name: diagramas
description: Diagramas claros en HTML con SVG (arquitectura, flujo, secuencia, estados, línea de tiempo, dependencias, capas, embudo) para documentar un programa o explicar cómo funciona algo. Se lee desde la skill diseno cuando pidan «hazme un diagrama», «explícalo con un esquema», «dibuja la arquitectura», «un flujo de cómo funciona» o al documentar un proyecto.
disable-model-invocation: true
---

# Diagramas

Adaptada de Diagram Design (Cathryn Lavery, MIT; atribución en [NOTICE.md](NOTICE.md)) a las reglas de Neutron:
sus colores, fuentes del sistema y sin nada de internet. Ejemplo que cumple todo:
`plantillas/diagramas/arquitectura-neutron.html`.

## 1. Antes de dibujar: ¿hace falta?

- **Lo mejor suele ser quitar.** Cada caja es una idea distinta (dos que siempre van juntas son una sola). Cada
  flecha dice algo que el acomodo no dice ya. Está terminado cuando no se puede quitar nada más.
- **Si una tabla de tres columnas dice lo mismo, va la tabla.** Una lista va en viñetas; una sola caja es una frase.
- Pregunta: ¿quien lo lea entiende más con el dibujo que con un buen párrafo? Si no, no se dibuja.

## 2. Elegir el tipo

| Lo que quieres mostrar | Tipo |
|---|---|
| Qué piezas hay y cómo se hablan | Arquitectura |
| Pasos con decisiones (sí/no) | Flujo |
| Quién le habla a quién, en orden | Secuencia |
| Estados de una cosa (pendiente, en curso, hecha, falló) | Máquina de estados |
| Qué pasó y cuándo | Línea de tiempo |
| Qué depende de qué | Dependencias |
| Capas o controles (de afuera hacia adentro) | Capas |
| Cuántos quedan en cada etapa | Embudo |

Si dos sirven, elige el eje que manda. Antes de dibujar, di en una frase el tipo, el tamaño y qué vas a dejar fuera
por el presupuesto (§3); si la persona puede, que corrija antes.

## 3. Presupuesto (por diagrama)

| Límite | Máximo |
|---|---|
| Cajas | 9 |
| Flechas | 12 |
| Elementos en color de acento | 2 |
| Notas al margen | 2 |

**Densidad objetivo: 4 de 10.** Si te pasas, son dos diagramas: uno general y uno de detalle.

## 4. Reglas del dibujo (no se negocian)

1. **Flechas en ángulo recto.** Entre cajas que no están alineadas, un codo redondeado (radio 8); una recta solo si
   comparten x o y. Nada en diagonal.
2. **Etiquetas fuera de la línea.** Máximo 14 caracteres, en mayúsculas, a 6-10 px de la línea, nunca encima.
3. **Sin cruces ni líneas encimadas.** Paralelas a 12 px o más; si dos se cruzan, un puente.
4. **Cada flecha con su punto propio** en el borde de la caja, a 12 px o más de la siguiente.
5. **Ninguna flecha pasa por detrás de una caja** que no es su inicio ni su fin: se desvía.
6. **Rejilla de 4 px**: posiciones, anchos, altos y espacios divisibles entre 4.
7. **El acento es editorial, no una alarma**: 1 o 2 cajas, las que importan. Si quieres acentuar cuatro, todavía no
   decidiste cuál es la principal.

## 5. Estilo Neutron

- Colores: fondo `#13151a`, caja `#1c2028`, borde `#363d4d`, texto `#f2efe9`, secundario `#a9a49b`, acento
  `#f08a4b`. Para un proyecto con su propia marca, sus tokens (skill diseno §3).
- Letra: `"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif`; la monoespaciada (`"Cascadia Mono",
  Consolas, monospace`) solo para etiquetas técnicas de las flechas. **Sin Google Fonts ni CDN.**
- Tipos de caja por forma, no por color: lo externo con borde punteado; la persona, con esquinas muy redondas.

## 6. Accesible y comprobado

- El `<svg>` lleva `role="img"`, un `<title>` y un `<desc>` que dice en una frase lo que muestra. Debajo, el
  diagrama en una frase de texto normal, para quien no lo ve.
- Archivo HTML autocontenido. Míralo antes de entregar: `revisar_pagina` (día, noche y celular) o
  `probar_flujo` sobre el boceto; nada cortado, nada encimado, nada fuera de la pantalla en 375 px (si no cabe,
  el diagrama va en un contenedor con desplazamiento horizontal propio).
- Para video o presentación, el mismo SVG entra en `animacion_html`.
