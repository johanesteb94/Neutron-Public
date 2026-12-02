---
name: direccion-de-arte
description: Dirección de arte y composición ANTES de animar: decidir el concepto, el estilo y cómo se compone cada plano de un video, una animación o una presentación, para que no parezca hecho por aficionado ni una diapositiva. Usar cuando se pida un video, una animación, un explicador, un opener, una presentación o una pieza visual; cuando la persona diga «se ve genérico», «parece PowerPoint», «parece de aficionado» o «dale estilo»; y siempre antes de video-por-codigo. Trabaja con estilos-visuales (el catálogo) y control-visual (el chequeo).
disable-model-invocation: true
---

# Dirección de arte

Un video técnicamente correcto puede verse de aficionado. Lo que lo arregla no es animar más, es **decidir antes**:
qué se quiere decir, con qué estilo y dónde mira el ojo en cada plano. Esta skill termina en un **plan**; no programa.

Fuentes: método de composición de `iart-ai/motion-design-skills` (MIT) y leyes «anti-PPT» de `bangtutorial/bang-motion`
(MIT), adaptados a Neutron (ver `NOTICE.md`).

## 0. Lee primero el proyecto

- Si la pieza presenta un programa o una app, primero la skill `contar-historias`: la historia (quién, dolor, giro,
  después, lema) decide los planos; esta skill decide cómo se ven.

- `directorio/PROYECTO.md` (o `.neutron/PROYECTO.md`): qué es, para quién y su **estilo propio** si lo tiene.
- Si el proyecto tiene estilo propio (colores, logo, tono), se usa ese. Si no, se elige uno del catálogo
  (`estilos-visuales`). Nunca se copia el estilo de otro proyecto ni el de un video de referencia: de una referencia se
  toma el ritmo, no la piel.

## 1. Tres conceptos, uno elegido

Antes de escribir código, tres ideas en una línea cada una (metáfora visual + qué hace la cámara + estilo), y se elige
una por el carácter del proyecto. Ejemplo para «¿Quién es Neutron?»:
1. *Una oficina en miniatura* (isométrico): la cámara recorre los puestos; cada IA es un personaje que pasa la tarea.
2. *Un plano técnico que se arma* (plano técnico): un esquema que se dibuja trazo a trazo mientras habla la voz.
3. *Tipografía que construye* (editorial suizo): las palabras ocupan la pantalla y forman la idea.

Prohibido como idea central: átomos, cerebros brillantes, candados, escudos, globos terráqueos, engranajes, manos de
robot. Son clichés de banco de imágenes: se leen como «plantilla» en medio segundo.

## 2. Leyes que se pueden comprobar (anti-PowerPoint)

1. **Un plano = una afirmación.** Frase de 5 palabras o menos en pantalla; si necesita más de 6, son dos planos o es un
   dibujo. La voz explica; la pantalla afirma.
2. **Como mucho dos niveles de texto** por plano: una frase grande + una etiqueta. Nada de «03 ——» + título + cuerpo.
3. **Un protagonista que se queda.** Un objeto, personaje o mundo presente más del 60 % del video; el video no es una
   sucesión de láminas.
4. **El mundo se mueve, no las láminas.** Las escenas cambian porque la cámara se mueve (acercarse, recorrer, alejarse) o
   un objeto pasa por delante; no porque una sección se apaga y otra se prende.
5. **Entrar lento, salir rápido.** Entradas 0,7–1,3 s con salida suave (ease-out fuerte); salidas 0,35–0,55 s (ease-in).
   Simétrico se siente mecánico.
6. **Uno o dos momentos especiales.** El efecto caro (construir el logo, una transición en profundidad) se usa una o dos
   veces. Usado en todo, deja de serlo.
7. **Fondo vivo y en capas.** El fondo tiene al menos dos capas (un degradado con horizonte, manchas, textura) y se
   mueve despacio siempre; nunca un color plano quieto de principio a fin.
8. **Mayúscula solo al inicio, sin punto final** en frases de pantalla (salvo preguntas). El punto vuelve todo plantilla.

## 3. Composición de cada plano

- **Un punto focal** en un punto fuerte de los tercios (33 % / 67 %), no clavado al centro salvo simetría buscada.
- **Jerarquía:** tamaño > contraste > color > posición. Lo más grande y contrastado se mira primero; lo demás no compite.
- **Espacio negativo** alrededor del foco: llenar el cuadro se ve barato.
- **Capas de profundidad:** fondo (lento, 0,2×, bajo contraste) · medio (el sujeto, 0,6×) · frente (rápido, 1,2×, puede
  desenfocar). Nunca dos capas compitiendo por el movimiento principal.
- **Una sola cámara por momento:** acercar, recorrer o alejar; nunca acercar + girar + desplazar a la vez.
- **Recorrido corto:** nada cruza más de un tercio del cuadro sin un paso intermedio o un cambio de escala/opacidad.
- **Zonas seguras 9:16 (1080×1920):** lados 6 % (65 px), arriba 12 % (230 px), abajo 18 % (345 px; ahí van los
  subtítulos). En 16:9: 5 % en todos los lados.
- **Vertical se re-apila, no se recorta:** lo que en horizontal va lado a lado, en vertical va uno encima del otro.

## 4. El plan que se entrega (contrato)

```
proyecto: <nombre> · formato: 1080x1920 · fps: 30 · duración: <s>
concepto: <la idea elegida en una línea> (descartadas: <las otras dos>)
estilo: <nombre del catálogo | propio: paleta y tipografías>
protagonista: <qué se queda en pantalla > 60 %>
plano N (inicio–fin s, frase de la voz):
  pantalla: «<≤ 5 palabras>» + <etiqueta opcional>
  foco: <qué> en <x%, y%> · capas: fondo <…> / medio <…> / frente <…>
  cámara: <acercar|recorrer|alejar|quieta> de <valor> a <valor>, <duración>, <curva>
  entra/sale: <cómo, por dónde, cuánto dura>
momentos especiales: <1–2, en qué plano>
subtítulos: estilo del catálogo (no blanco con borde negro genérico)
```

Ese plan va al encargo de `video-por-codigo` y lo revisa `control-visual` antes de renderizar.

## 5. Calibrar el gusto (preguntas rápidas a un cuadro)

- ¿Este cuadro podría ser una diapositiva corporativa sin cambiarlo? → falla: rehacer.
- ¿Sé dónde mirar en 0,2 s? → si no, quitar elementos.
- Sin el texto, ¿el fondo sigue siendo bonito y no ruidoso? → tienen que ser las dos.
- ¿Algo se mueve por la cámara y no solo porque un elemento se anima solo? → en cada cambio de escena, sí.
