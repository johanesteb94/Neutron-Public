# Estilo: Editorial suizo (`editorial-suizo`)

## Esencia

La tipografía ES la imagen. Retícula visible, palabras gigantes, un solo color de acento que corta el blanco y negro. Orden, autoridad y aire.

## Cuándo sí y cuándo no

Sí: ideas fuertes, cifras, manifiestos, presentaciones de resultados. No: temas infantiles o de mucha emoción cálida.

## Paleta

--fondo #F2F0EB (papel blanco hueso) · --tinta #111111 · --gris #8A8A85 (retícula y etiquetas) · --acento #E8401C (rojo naranja, solo una cosa por plano). Variante noche: fondo #111111, tinta #F2F0EB, mismo acento.

## Tipografía

Bahnschrift (condensada para titulares enormes: font-stretch 75 %, peso 700) y Segoe UI Variable Text para etiquetas en 28-32 px. Titulares 180-320 px, interlineado 0,9, interletra -2 %. Números en Bahnschrift con cifras tabulares.

## Formas y texturas

Líneas finas de retícula (1 px, --gris al 30 %) en 12 columnas; bloques rectangulares de color plano; flechas y subrayados rectos. Cero sombras, cero degradados, cero bordes redondeados.

## Movimiento

Personalidad: precisa. Entradas por máscara (la palabra aparece recortada de abajo hacia arriba) 0,8 s con quartOut; salidas 0,4 s quartIn. Las palabras se empujan entre sí (una entra y desplaza a la otra), la retícula se dibuja una vez al inicio.

## Cámara y composición 9:16

Cámara casi quieta con respiración mínima (escala 1,00→1,02 por plano); los cambios son tipográficos. Texto alineado a la izquierda en la columna 2, foco en el tercio superior. Mucho espacio vacío a la derecha.

## Subtítulos

Bahnschrift 44 px, tinta sobre una franja de --fondo al 92 %, alineados a la izquierda con margen de retícula.

## Piezas del kit

`<body data-estilo="editorial-suizo">` con plantillas/estilos/estilos.css · Mov.texto.mascara (palabras que entran recortadas), Mov.timeline, Mov.camara.estilo (respiración 1,00→1,02); textura de retícula en .textura; .titular con font-stretch 75 %.

## Prohibido

Íconos decorativos, emojis, sombras, más de un color de acento, centrar todo, títulos en mayúsculas sostenidas.

## Referencias

Carteles de Josef Müller-Brockmann; aperturas de Vox; informes de Pentagram.
