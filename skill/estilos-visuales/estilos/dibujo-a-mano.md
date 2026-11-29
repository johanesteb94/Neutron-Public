# Estilo: Dibujo a mano (`dibujo-a-mano`)

## Esencia

Una pizarra o un cuaderno donde la idea se dibuja mientras se cuenta: trazos que tiemblan un poco, flechas y círculos a mano.

## Cuándo sí y cuándo no

Sí: explicadores de pizarra, enseñar algo paso a paso, tono cercano. No: marcas de lujo o tono muy corporativo.

## Paleta

Pizarra: --fondo #22302B · --tiza #F1F1E8 · --tiza-2 #A7C4A0 · --acento #F2C94C. Cuaderno: --fondo #FBFAF5 con renglones #D8E3F0, --tinta #1F2A44, --acento #E4572E.

## Tipografía

Segoe Print para notas a mano (si el equipo no la tiene, Segoe UI Variable Text en cursiva) y Segoe UI Variable Display 700 para el titular (100-140 px).

## Formas y texturas

Trazos con temblor leve (SVG con pequeñas variaciones calculadas con una semilla fija, al estilo rough.js), rellenos de rayado, flechas curvas, círculos que no cierran, textura de tiza o de papel al 5 %.

## Movimiento

Personalidad: narrativa. Todo se DIBUJA (stroke-dashoffset con t) al ritmo de la voz; lo que ya se explicó queda en el pizarrón y se va llenando. Entradas por trazo 0,8-1,5 s; borrar con un barrido.

## Cámara y composición 9:16

Una sola pizarra que se llena de arriba hacia abajo; la cámara baja y se acerca a lo que se está dibujando, y al final se aleja para ver todo el esquema.

## Subtítulos

Segoe UI Variable 44 px en --tiza sobre franja --fondo al 90 %.

## Piezas del kit

`<body data-estilo="dibujo-a-mano">` con plantillas/estilos/estilos.css · Estilos.trazoMano, Estilos.circuloMano, Estilos.flechaCurva y Estilos.progresoTrazo (todo se dibuja con semilla fija), Estilos.ruido (tiza); variante data-variante="cuaderno".

## Prohibido

Formas geométricas perfectas, sombras, degradados, aleatorio sin semilla (rompe el video: cada cuadro saldría distinto).

## Referencias

Explicadores de pizarra tipo RSA Animate; rough.js (MIT).
