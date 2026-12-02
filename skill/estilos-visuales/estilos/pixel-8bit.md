# Estilo: Pixel 8 bits (`pixel-8bit`)

## Esencia

Una pantalla de consola vieja: píxeles grandes y nítidos, 8 colores, letra de 5×7 dibujada por código, movimiento a
saltos. Nostalgia con cariño, no parodia. Todo es nuestro: sprites, letra y paleta salen del código, nada se copia.

## Cuándo sí y cuándo no

Sí: cartas y saludos animados, juegos, logros («subiste de nivel»), cumpleaños, algo íntimo o divertido, cuando el
concepto lo pide. No: datos, temas serios, explicar algo técnico (para eso, `terminal-brutalista` o `plano-tecnico`).
Nunca imitar personajes, logos, pantallas ni sonidos de un juego o consola reales.

## Paleta

--fondo #14112B (noche) · --fondo-2 #2A2A5C · --tinta #F3EFE0 (blanco hueso) · --tenue #8A8FB8 · --acento #FFC24A
(oro) · --acento-2 #E8566C (corazón) · --verde #4FBF6A · --cielo #4D9BE6. Y #000000 solo para el contorno y la
sombra. Ocho colores y nada más: ni degradados ni transparencias (el «degradado» es tramado).

## Tipografía

Titulares y textos cortos con `Estilos.textoPixel` (letra 5×7 propia, un píxel = 6 a 12 px, siempre múltiplo del
píxel del plano). Lo largo (subtítulos, créditos) en Cascadia Mono 36-40 px. Mayúsculas; la letra pixel quita las
tildes (la Ñ tiene la suya), así que las palabras con tilde importante van en Cascadia Mono.

## Formas y texturas

Todo en una rejilla de píxel fija (p. ej. 8 px en 1080×1920): posiciones redondeadas a esa rejilla, nada en medio
píxel. Sprites con `Estilos.sprite` (filas de texto, contorno negro de un píxel). Cielos y luces con
`Estilos.tramado` en franjas (k creciente). Ventanas de diálogo: caja con borde de 6 px y sombra dura. Textura:
líneas de barrido muy tenues (`.textura`).

## Movimiento

Personalidad: a saltos y con rebote corto. Los sprites cambian de cuadro con `Estilos.cuadro(t, 6, n)` (6-8 cuadros
por segundo); las posiciones se mueven con `Estilos.aSaltos(t, 12)` y se redondean a la rejilla. El texto se
escribe letra por letra con la opción `hasta` de textoPixel (15-20 letras por segundo). Destellos de estrellas por
semilla. Nada suave ni elástico: si se ve fluido, no es 8 bits.

## Cámara y composición 9:16

Cámara quieta o paneo a saltos de un píxel de rejilla. Escena de «pantalla» en el centro (márgenes 80 px), suelo en
el tercio de abajo, el diálogo arriba o abajo sin tapar al personaje. Un foco por plano.

## Subtítulos

Cascadia Mono 40 px en una caja de diálogo: fondo --fondo, borde 4 px --tinta, sombra dura negra.

## Piezas del kit

`<body data-estilo="pixel-8bit">` · Estilos.sprite, Estilos.textoPixel / anchoPixel, Estilos.tramado,
Estilos.cuadro, Estilos.aSaltos, Estilos.semilla · Mov para los tiempos de cada escena. Ejemplo completo:
`plantillas/estilos/demos/carta-8bit.html`. Para un GIF que se pueda mandar por chat: `animacion_html(accion="gif",
fps=12)`; con `pixelado=true` y `ancho_final` múltiplo del lienzo lógico (540 = 135×4) los píxeles quedan nítidos.

## Prohibido

Suavizado (antialias) en sprites o letras, degradados, sombras difusas, más de 8 colores, fuentes «pixel» de
internet, personajes o sprites de juegos reales, movimiento fluido a 60 cuadros.

## Referencias

Pixel art propio a mano en rejilla; la disciplina de paleta limitada de las demoscenes; tramado ordenado (Bayer).
