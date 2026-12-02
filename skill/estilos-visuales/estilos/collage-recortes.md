# Estilo: Collage y stop-motion (`collage-recortes`)

## Esencia

Recortes de fotos y papel pegados sobre cartulina, animados a mano cuadro a cuadro: bordes rasgados, cinta adhesiva,
sombras de papel levantado y un temblor de stop-motion. Cálido, artesanal, con historias reales. Sus fotos salen de
`imagen_libre` (licencia abierta, con crédito): es el estilo que más provecho saca de las imágenes ya hechas.

## Cuándo sí y cuándo no

Sí: historias, memorias, viajes, campañas sociales, presentar una ciudad o un tema con fotos, cuando no hay cómo
generar imágenes en el equipo. No: algo técnico o de interfaz, datos.

## Paleta

--fondo #E6D9BF (cartulina) · --tinta #1E1A17 · --acento #C8372D (rojo de recorte) · --acento-2 #2F6690 (azul) ·
--cinta rgba(246,232,170,.82). Las fotos ponen sus colores; si chocan, van en escala de grises con un solo papel de
color detrás.

## Tipografía

Titulares en Arial Black (900) recortados en tiras o letras sueltas sobre papeles de colores (letras de «nota de
rescate» con mesura: 3 o 4 papeles, no 20). Etiquetas a mano en Segoe Print; texto largo en Georgia.

## Formas y texturas

Cada foto o papel lleva `clip-path` con `Estilos.bordeRasgado(x, y, ancho, alto, {semilla})` (una semilla por recorte,
fija), sombra de papel (--sombra) y a veces un trozo de cinta (rectángulo --cinta girado 3-8°). Rotaciones pequeñas
fijas por recorte (de -4° a 4°). Grano de cartulina (`.textura`).

## Movimiento

Personalidad: stop-motion. TODO se mueve con el tiempo escalonado `Estilos.aSaltos(t, 12)` (12 cuadros por
segundo; 8 para algo más artesanal) y cada recorte tiembla con `Estilos.hervor(semilla, t, {amplitud: 1.5, fps: 12})`.
Los recortes entran deslizándose desde fuera y «caen» con un pequeño giro; las letras del titular llegan una por una.
Render del video a 24 o 30 cuadros: la animación sigue viéndose a saltos porque el tiempo está escalonado.

## Cámara y composición 9:16

Mesa vista desde arriba. Un recorte grande protagonista por plano y dos o tres pequeños alrededor; texto en un papel
aparte. Paneos lentos a saltos sobre la mesa para pasar de un grupo de recortes al siguiente.

## Subtítulos

Georgia 42 px sobre una tira de papel blanco recortada, con la sombra de papel.

## Piezas del kit

`<body data-estilo="collage-recortes">` · Estilos.bordeRasgado (clip-path de cada foto), Estilos.aSaltos,
Estilos.hervor, Estilos.semilla · Mov para las entradas. Fotos: `imagen_libre(consulta, tipo="foto")` y
`imagen_libre(accion="descargar", id)`, copiadas junto al HTML (el render bloquea la red); su CREDITOS.md va en los
créditos del video.

## Prohibido

Movimiento fluido (sin escalonar), bordes perfectos, sombras de interfaz, fotos sin licencia o sin crédito, más de
tres papeles de color por plano, imágenes de personas reconocibles sin su permiso.

## Referencias

Collages de revistas y fanzines; animación de recortes (cut-out) hecha a mano; álbumes de fotos con cinta.
