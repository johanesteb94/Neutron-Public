---
name: densidad-y-profundidad
description: Que una interfaz se vea pulida y no plana, y que quepa en un portátil. Densidad fluida (letra y espacios con clamp para 1366 a 1920 px) y rango dinámico (escalera de superficies teñidas con el acento, bordes del acento en transparencia, cifras grandes y finas frente a etiquetas chicas, luz ambiental). Se lee desde la skill diseno cuando digan «se ve muy grande», «se ve plano», «le falta profundidad», «que se vea pulido como el otro proyecto» o al rediseñar un panel.
disable-model-invocation: true
---

# Densidad y profundidad

Aprendido de dos rediseños que el dueño aprobó: **un asistente de reuniones del dueño** (estilos suaves y pizarra Grafito, de Gemini, 2026-12-04)
y el **boceto de densidad de Neutron** (`borradores/boceto_densidad_gemini.html`, Gemini, 2026-12-04). Va encima de
las reglas de `diseno` (tokens, contraste, sin CDN): no las cambia, les da volumen.

Dos síntomas, dos causas:
- **«Se ve muy grande en el portátil»**: tamaños fijos pensados para 1920 px. En 1366×768 una base de 16 px y tarjetas
  de 24 px de relleno dejan media pantalla vacía.
- **«Se ve plano»**: todas las cajas al mismo nivel, con el mismo borde gris y la misma sombra. No hay primer plano.

## 1. Densidad fluida (para portátiles)

Una base que crece con el ancho y todo lo demás en `rem`:

```css
:root{
  --base: clamp(13px, 10.1px + .255vw, 15.2px);   /* ~13,5 px en 1366, ~15 px en 1920 */
  --t-xs: clamp(.75rem, .72rem + .1vw, .8rem);     /* etiquetas */
  --t-sm: clamp(.84rem, .81rem + .12vw, .9rem);    /* apoyo */
  --t-md: 1rem;                                     /* texto */
  --t-lg: clamp(1.12rem, 1.05rem + .25vw, 1.25rem); /* sección */
  --t-xl: clamp(1.45rem, 1.32rem + .45vw, 1.72rem); /* título */
  --t-cifra: clamp(1.85rem, 1.65rem + .7vw, 2.3rem);/* cifras */
  --sp-1: clamp(4px,.3vw,6px); --sp-2: clamp(8px,.6vw,10px); --sp-3: clamp(12px,.9vw,15px);
  --sp-4: clamp(16px,1.25vw,22px); --sp-5: clamp(22px,1.7vw,30px);
}
html{font-size:var(--base)}
```

- Son los **mismos seis tamaños** de `diseno` §3, solo que fluidos: no se agregan tamaños nuevos.
- Los objetivos táctiles siguen en 40 px o más (los botones no se encogen con la letra: `min-height: 40px`).
- Comprueba en **1366×768** (el portátil común) y en 1920×1080: en 1366 debe caber la primera pantalla de trabajo
  sin desplazar.

## 2. Rango dinámico (para que no sea plano)

**Escalera de superficies**, de lo más hondo a lo más alto, teñidas con el acento con `color-mix`:

| Nivel | Para qué | Noche (acento %) | Día (acento %) |
|---|---|---|---|
| `--s-hondo` | cajas de texto, código, lo que se escribe | 5 | 3–4 |
| `--s-fondo` | el fondo de la página | 3 | 2 |
| `--s-1` | tarjetas | 4 | 1–2 |
| `--s-2` | una tarjeta dentro de otra, filas | 9 | 4 |
| `--s-elevada` | lo que está «aquí» (la parada actual, un diálogo) | 14 | blanco puro |

- **En día, el teñido va a la mitad**: con el 8 % de terracota el papel se veía rosado (medido en el boceto). El día
  gana profundidad con la sombra, no con el color.
- **Bordes del acento en transparencia**, no gris: `--borde-suave: color-mix(in srgb, var(--acento) 14%,
  transparent)` y `--borde-medio` al 26–28 %. Así el borde pertenece al tema (el asistente de reuniones pasó 19 grises escritos a mano a
  variables por esto).
- **Contraste de jerarquía**: cifras grandes y **finas** (peso 300, `font-variant-numeric: tabular-nums`) frente a
  etiquetas chicas y **firmes** (peso 600). Lo grande no grita; lo chico se lee.
- **Una sola sombra por tema**: noche `0 12px 28px -12px rgba(0,0,0,.55)`; día
  `0 10px 26px -10px color-mix(in srgb, var(--acento) 16%, rgba(28,22,16,.14))`. Solo en `--s-elevada` y en la
  tarjeta protagonista.
- **Luz ambiental**: un `radial-gradient` muy suave del acento (8–9 %) arriba a la derecha del fondo. Si se nota a
  simple vista, está muy fuerte.
- **Menos neón**: nada de `box-shadow` de brillo en botones o en lo activo (el asistente de reuniones los quitó en sus estilos suaves);
  lo activo se marca con `--s-elevada` y `--borde-medio`.

## 3. Lo memorable, uno solo

Una pieza con un poco más de vida que el resto, y lo demás tranquilo. En Neutron es el **riel** (la parada actual en
`--s-elevada` con el borde del acento y un pulso sereno, respetando `prefers-reduced-motion`); en el asistente de reuniones, la esfera.

## 4. Cómo se comprueba

1. `revisar_pagina(temas=True)`: noche y día. El día no debe verse rosado ni el noche negro plano.
2. Captura en 1366×768: ¿cabe la pantalla principal? ¿Se distinguen al menos tres niveles de superficie?
3. Contraste 4.5:1 del texto sobre cada nivel de la escalera (no solo sobre el fondo): `--texto-3` sobre `--s-2` es el
   par que suele fallar.
4. `tests/test_sistema_visual.py` sigue pasando (colores dentro de la paleta: los `color-mix` parten de ella).

## 5. Cómo se aplica a algo que ya existe

No se rehace: se **cambian los tokens** y se suben los niveles. Primero la escala (`--base` y los `--t-*`), luego la
escalera de superficies, luego bordes y sombra, y al final lo memorable. Un cambio por paso, con captura antes y
después.
