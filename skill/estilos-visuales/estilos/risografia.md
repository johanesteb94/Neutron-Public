# Estilo: Risografía (`risografia`)

## Esencia

Un afiche impreso en risógrafo: dos o tres tintas planas y vivas que se montan una encima de otra, semitono grueso,
grano de papel y un leve desregistro (cada tinta queda un par de píxeles corrida). Hecho a mano, artístico, cálido.

## Cuándo sí y cuándo no

Sí: cultura, eventos, música, educación con personalidad, portadas, anuncios de comunidad. No: datos exactos que
piden precisión, tonos corporativos fríos, interfaces.

## Paleta

--fondo #F3EEE2 (papel) · --acento #FF4FA3 (rosa fluorescente) · --acento-2 #1C7FC4 (azul) · --amarillo #FFD23A ·
--tinta #23305E (azul marino, para el texto). Dos tintas por plano (tres como mucho); donde se montan, el color sale
de `mix-blend-mode: multiply` (clase `.tinta`), no de un hexadecimal nuevo.

## Tipografía

Bahnschrift para titulares (peso 700, condensado con `font-stretch: 75%`, 120-200 px, en una sola tinta) y Segoe UI
Variable Text para el cuerpo. Titulares que se cortan con el borde o se montan con una forma, a propósito.

## Formas y texturas

Formas grandes y simples (círculos, arcos, bandas) en tinta plana; una forma con semitono (`Estilos.semitono`, paso
10-16, cada tinta con su ángulo: 15° y 75°). Grano de papel (`.textura`). Cada capa de tinta con su desregistro:
`Estilos.hervor(semillaDeLaTinta, t, {amplitud: 3, fps: 6})` aplicado como translate de la capa.

## Movimiento

Personalidad: de imprenta, a golpes. Las formas entran deslizándose como una hoja que pasa por la máquina (barridos
horizontales con Mov.easing fuerte), el semitono crece (k de 0 a 1) para «revelar» una forma, y las capas tiemblan
muy poco con el desregistro a 6 cuadros por segundo. Cortes secos entre planos.

## Cámara y composición 9:16

Composición de afiche: una forma grande que se sale del cuadro, el titular encima en otra tinta, mucho papel libre.
Cámara quieta; a lo sumo un empuje lento (escala 1 → 1,05).

## Subtítulos

Bahnschrift 42 px, tinta --tinta sobre papel, con una sombra corrida de 4 px en --acento (el desregistro).

## Piezas del kit

`<body data-estilo="risografia">` · capas con clase `.tinta` (multiply) · Estilos.semitono, Estilos.hervor,
Estilos.semilla · Mov para entradas y barridos. Ejemplo: `plantillas/estilos/demos/afiche-riso.html`.

## Prohibido

Degradados suaves, sombras difusas, más de tres tintas, negro puro, fotos a todo color (una foto va en una sola
tinta, como semitono), brillos, 3D.

## Referencias

Afiches de risografía de estudios independientes; carteles serigrafiados; la impresión a dos tintas de los fanzines.
