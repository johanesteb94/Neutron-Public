---
name: estilos-visuales
description: Catálogo de estilos visuales con nombre para videos, animaciones y presentaciones hechas por código (editorial suizo, terminal brutalista, papel táctil, bento kinético, plano técnico, neo-brutalismo pop, isométrico, dibujo a mano) o el estilo PROPIO de un proyecto. Cada estilo trae paleta, tipografías del sistema, formas, texturas, movimiento, cámara, subtítulos y lo prohibido, y usa el kit determinista de plantillas/estilos. Usar cuando se pida un estilo, «que se vea como…», «dale un estilo», un video o una presentación que no se vea genérica, o cuando direccion-de-arte elija estilo.
---

# Estilos visuales

Un modelo pequeño diseña mal desde cero y **ensambla bien**. Este catálogo le da un estilo cerrado: paleta, tipografías,
formas, movimiento y prohibiciones, más el **kit** de piezas probadas (`plantillas/estilos/`). Se usa UN estilo por pieza.

## Cómo se elige

1. Si el proyecto tiene estilo propio en `directorio/PROYECTO.md` («Estilo e identidad»), se usa ese: se escribe como
   un estilo más con las mismas secciones (ver «Estilo propio» abajo).
2. Si no, `direccion-de-arte` elige del catálogo por el carácter del proyecto y del mensaje.
3. El encargo nombra el estilo («estilo: plano-tecnico») y se lee SOLO su archivo: `estilos/<nombre>.md`.

| Estilo | Para qué sirve mejor |
|---|---|
| `editorial-suizo` | Ideas y datos con autoridad; la tipografía es la imagen |
| `terminal-brutalista` | Herramientas técnicas, desarrolladores, lo que pasa «por dentro» |
| `papel-tactil` | Cercano y humano; educación, bienestar, explicar a no técnicos |
| `bento-kinetico` | Producto y funciones; lanzamientos limpios tipo keynote |
| `plano-tecnico` | Cómo funciona algo: arquitectura, procesos, esquemas que se arman |
| `neo-brutalismo-pop` | Energía, comunidad, redes sociales; joven y directo |
| `isometrico` | Mundos en miniatura: oficinas, ciudades, flujos con personajes |
| `dibujo-a-mano` | Explicadores de pizarra; ideas que se dibujan mientras se cuentan |

## Reglas comunes a todos

- **Fuentes del sistema de Windows** (nada de CDN ni Google Fonts): Bahnschrift, Segoe UI Variable Display/Text,
  Cascadia Code/Mono, Sitka (Banner/Heading/Text), Georgia, Arial Black, Consolas.
- **Todo movimiento en JavaScript determinista** dentro de `neutronSeek(t)` (contrato de video-por-codigo): nada de
  `@keyframes`, `transition`, `setTimeout` ni `requestAnimationFrame`.
- **Paleta cerrada**: los colores del estilo y nada más; prohibido inventar hexadecimales.
- **Íconos y dibujos** con el trazo del estilo (grosor fijo); nunca mezclar íconos rellenos con íconos de trazo.
- **Subtítulos** con el tratamiento del estilo (no el blanco con borde negro genérico).
- Se cumplen las leyes de `direccion-de-arte` y el chequeo de `control-visual`.

## Estilo propio (cuando el proyecto lo tiene)

Copiar `estilos/_plantilla.md`, llenarlo con la identidad del proyecto (colores del logo, tono, tipografías) y guardarlo en
el proyecto como `directorio/ESTILO.md` (o `.neutron/ESTILO.md`). Desde ahí cuenta como un estilo más.

## El kit

- `plantillas/estilos/estilos.css`: los tokens de cada estilo con los mismos nombres (`--fondo`, `--tinta`, `--acento`,
  `--letra-titular`…), texturas y el tratamiento de subtítulos. Se usa con `<body data-estilo="<nombre>">` y solo `var(--…)`.
- `plantillas/movimiento/movimiento.js` (`window.Mov`): easings, tiempo, texto cinético, cámara y parallax, transiciones.
- `plantillas/estilos/estilos.js` (`window.Estilos`): dibujo determinista con semilla (trazo y círculo a mano, flecha
  curva, cota, progreso de trazo, isométrico, ruido de papel).

Una pieza nueva **arma** con esas piezas (con rutas relativas al HTML, o copiadas a su carpeta); no reescribe un motor.

Fuentes de las reglas: `iart-ai/motion-design-skills` y `bangtutorial/bang-motion` (MIT); estilos propuestos por Gemini
(2026-11-23) y adaptados a Neutron.
