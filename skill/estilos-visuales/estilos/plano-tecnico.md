# Estilo: Plano técnico (`plano-tecnico`)

## Esencia

Un plano de ingeniería que se dibuja: trazos blancos sobre azul, cotas, cruces de registro y esquemas que se arman mientras se explica.

## Cuándo sí y cuándo no

Sí: arquitectura de software, procesos, cómo se conectan las piezas. No: emociones o temas de consumo masivo.

## Paleta

--fondo #13305C (azul plano) · --trazo #EAF2FF · --tenue #7FA2D6 (cotas y rejilla) · --acento #FFD166 (lo que importa ahora). Variante gris pizarra: fondo #1E2328.

## Tipografía

Bahnschrift para titulares (peso 600, 100-150 px) y Cascadia Mono para cotas y etiquetas (26-30 px), en mayúscula solo en cotas.

## Formas y texturas

Rejilla de 40 px al 15 %, trazos de 3 px, líneas punteadas para lo que todavía no existe, cajas sin relleno, flechas con punta abierta, cotas con números, cruces de registro en las esquinas.

## Movimiento

Personalidad: constructiva. Los trazos se dibujan (stroke-dashoffset calculado con t) a velocidad constante; las cajas aparecen primero como línea punteada y luego se rellenan de trazo. Entradas 1,0 s, salidas 0,4 s.

## Cámara y composición 9:16

La cámara recorre el plano como si fuera más grande que la pantalla (paneo y acercamiento a la zona que se explica). El esquema completo se ve solo al final (alejar).

## Subtítulos

Cascadia Mono 40 px en --trazo sobre franja --fondo al 97 % (opaca: que el dibujo no se transparente) con línea superior de 2 px.

## Piezas del kit

`<body data-estilo="plano-tecnico">` con plantillas/estilos/estilos.css · Estilos.progresoTrazo (trazos que se dibujan), Estilos.flechaCurva, Estilos.cota, Mov.camara.capa (recorrer el plano); rejilla de 40 px en .textura.

## Prohibido

Sombras, degradados, íconos rellenos, más de un acento, fotos.

## Referencias

Diagramas de ingeniería de Stripe y Vercel; planos de arquitectura.
