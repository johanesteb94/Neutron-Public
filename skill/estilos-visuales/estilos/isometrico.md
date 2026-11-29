# Estilo: Isométrico (`isometrico`)

## Esencia

Un mundo en miniatura visto en isométrico: oficinas, ciudades o máquinas donde pasan cosas. La cámara lo recorre como una maqueta.

## Cuándo sí y cuándo no

Sí: flujos con varios actores, «quién hace qué», procesos con lugares. No: ideas abstractas sin lugar.

## Paleta

--fondo #EEF1F7 · --suelo #DCE3EF · --cara-a #FFFFFF · --cara-b #C9D3E6 · --cara-c #A9B7D0 (las tres caras de cada volumen) · --acento #FF7A59 · --acento-2 #4C7CF0 · --tinta #23304A. Noche: fondo #141A26 y caras más oscuras.

## Tipografía

Segoe UI Variable Display 700 para titulares (90-130 px) fuera de la maqueta; etiquetas flotantes en 26 px.

## Formas y texturas

Volúmenes en ángulo 30° (cada cara con su tono fijo, sin degradados), personajes simples de 2-3 piezas, sombras proyectadas al 15 % siempre hacia el mismo lado.

## Movimiento

Personalidad: viva y ordenada. Los objetos suben desde el suelo, los personajes caminan por rutas en la retícula isométrica, las cosas pasan de mano en mano. Entradas 0,9 s backOut suave, salidas 0,4 s.

## Cámara y composición 9:16

La maqueta es más grande que la pantalla: la cámara la recorre y se acerca al puesto que habla; al final se aleja para mostrar todo. Protagonista: el mundo.

## Subtítulos

Segoe UI Variable 44 px en --tinta sobre píldora blanca con sombra corta.

## Piezas del kit

`<body data-estilo="isometrico">` con plantillas/estilos/estilos.css · Estilos.isoCubo e Estilos.isoPunto (volúmenes con --cara-a/b/c), Mov.camara.capa (recorrer la maqueta), Mov.escalonar.

## Prohibido

Mezclar perspectivas, sombras en direcciones distintas, degradados, objetos sin las tres caras.

## Referencias

Ilustración isométrica editorial; la oficinita de Neutron (borradores/oficinita.html).
