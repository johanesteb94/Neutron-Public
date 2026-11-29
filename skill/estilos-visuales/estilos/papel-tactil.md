# Estilo: Papel táctil (`papel-tactil`)

## Esencia

Recortes de papel sobre una mesa cálida: formas orgánicas con sombra dura, tinta carbón. Cercano, humano, hecho a mano pero ordenado.

## Cuándo sí y cuándo no

Sí: explicar a no técnicos, educación, bienestar, historias. No: datos densos o tono corporativo frío.

## Paleta

--fondo #F4F1EA (crema) · --tinta #2B2A28 (carbón) · --barro #D9764A · --salvia #8FA98A · --cielo #8BB4D6 · --sombra rgba(43,42,40,.25). Máximo tres colores de papel por plano.

## Tipografía

Sitka Heading para titulares (peso 600, 110-170 px) y Segoe UI Variable Text para etiquetas. Frases en minúscula salvo la inicial.

## Formas y texturas

Formas blandas con borde irregular leve (SVG con curvas), sombra dura desplazada 8-12 px sin difuminar, grano de papel con ruido SVG al 6 %, cinta adhesiva y clips como detalles. Capas superpuestas como collage.

## Movimiento

Personalidad: amable. Las piezas caen y se asientan con un rebote corto (backOut suave), giros de 2-4°, sombras que crecen al levantarse. Entradas 0,9 s, salidas 0,4 s.

## Cámara y composición 9:16

La cámara recorre la mesa de arriba hacia abajo (paneo lento) y se acerca a la pieza que habla. Protagonista: un personaje o un objeto de papel que acompaña todo el video.

## Subtítulos

Segoe UI Variable 46 px en carbón sobre una tira de papel crema con borde irregular y sombra dura.

## Piezas del kit

`<body data-estilo="papel-tactil">` con plantillas/estilos/estilos.css · Mov.easings.backOut para asentar recortes, Mov.camara.capa (recorrer la mesa), Estilos.ruido (grano), Estilos.trazoMano (bordes irregulares); .caja con --sombra dura.

## Prohibido

Brillos, neón, degradados digitales, fotos, sombras difuminadas, más de tres colores de papel juntos.

## Referencias

Headspace; ilustraciones de Mailchimp; animación de recortes tipo stop motion.
