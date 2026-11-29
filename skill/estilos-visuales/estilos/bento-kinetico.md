# Estilo: Bento kinético (`bento-kinetico`)

## Esencia

Cajas muy redondeadas que se ordenan en una cuadrícula como una caja bento; cada caja muestra una cosa. Limpio, premium, de lanzamiento.

## Cuándo sí y cuándo no

Sí: funciones de un producto, comparativas cortas, lanzamientos. No: historias con emoción o explicaciones paso a paso.

## Paleta

--fondo #0E0F12 · --caja #1A1C22 · --caja-2 #23262E · --texto #F5F5F7 · --tenue #9A9DA6 · --acento #5E8BFF (uno solo). Variante día: fondo #F5F5F7, cajas #FFFFFF con sombra suave.

## Tipografía

Segoe UI Variable Display, peso 600 para titulares (90-140 px), 400 para etiquetas; interletra -1 %.

## Formas y texturas

Cajas con radio 48 px, separación 24 px, un brillo de borde de 1 px arriba; dentro, un número grande, un ícono de trazo 3 px o una mini interfaz. Fondo con un halo muy suave detrás de la caja foco.

## Movimiento

Personalidad: premium y lenta. Las cajas se reacomodan con inercia (spring con amortiguación alta, sin rebote visible); entradas 1,0 s, salidas 0,45 s. Una caja crece hasta llenar la pantalla para pasar al siguiente plano.

## Cámara y composición 9:16

Cuadrícula de 2 columnas; la caja foco ocupa 2 celdas en el tercio superior. Cámara: acercamiento lento a la caja que habla (1,00→1,12).

## Subtítulos

Segoe UI Variable 44 px dentro de una píldora --caja-2 al 90 %, centrada.

## Piezas del kit

`<body data-estilo="bento-kinetico">` con plantillas/estilos/estilos.css · Mov.easings.spring, Mov.transiciones.zoomATraves (la caja crece a pantalla), Mov.camara.estilo; .caja con radio 48 px.

## Prohibido

Bordes de neón, muchas cajas a la vez (más de 5), cajas del mismo tamaño en fila (eso es una tabla), textos largos dentro de las cajas.

## Referencias

Keynotes de Apple; lanzamientos de Linear.
