# Estilo: Terminal brutalista (`terminal-brutalista`)

## Esencia

La pantalla de un sistema que trabaja: negro puro, monoespaciada, bloques invertidos, cursores. Honesto y técnico, sin adornos.

## Cuándo sí y cuándo no

Sí: herramientas para desarrolladores, cómo funciona un motor, registros y procesos. No: público no técnico que se asusta con código.

## Paleta

--fondo #000000 · --texto #E6E6E6 · --tenue #5C5C5C · --acento #39FF88 (verde fósforo, estados ok) · --alerta #FFB000 (ámbar). Bloques invertidos: texto negro sobre --texto.

## Tipografía

Cascadia Code (ligaduras apagadas) para todo; titulares 96-140 px en peso 700, cuerpo 34-40 px. Todo alineado a una cuadrícula de caracteres.

## Formas y texturas

Rectángulos de borde 2 px, barras de progreso hechas de caracteres (█▓▒░), líneas de escaneo muy tenues (opacidad 4 %), ningún radio, ningún degradado.

## Movimiento

Personalidad: mecánica y exacta. El texto se escribe carácter por carácter (25-40 caracteres por segundo) con cursor que parpadea a 2 Hz (calculado con t). Cortes secos y desplazamientos de líneas como en una consola; nada elástico.

## Cámara y composición 9:16

Cámara quieta; los «movimientos» son desplazamientos de la consola hacia arriba. Un bloque invertido marca el foco por plano. Márgenes 80 px.

## Subtítulos

Cascadia Code 40 px sobre bloque negro con un «>» en --acento al inicio.

## Piezas del kit

`<body data-estilo="terminal-brutalista">` con plantillas/estilos/estilos.css · Mov.texto.maquina (tecleado), cursor calculado con t, Mov.transiciones.deslizarApilado; .caja con borde 2 px; textura de líneas de escaneo.

## Prohibido

Glow de neón en todo, degradados, ilustraciones, tipografías que no sean monoespaciadas, efectos de «hacker de película».

## Referencias

Teenage Engineering; interfaz de Nothing; consolas reales con buena tipografía.
