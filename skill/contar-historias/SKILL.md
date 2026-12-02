---
name: contar-historias
description: Contar la HISTORIA de un programa o una app en video por código, en vez de un instructivo o una presentación de funciones. Una persona con un problema, un momento de cambio y el programa como ayuda, en el estilo que pida el tono (papel, pixel, risografía, collage, pizarra…). Usar cuando pidan «un video de mi programa», «cuenta la historia de…», «que no parezca un tutorial», «un video para presentar la app en un evento», «algo que emocione»; antes de direccion-de-arte y video-por-codigo. Sirve para los proyectos que construye Neutron.
disable-model-invocation: true
---

# Contar historias de programas

Un instructivo dice **qué botones hay**. Una historia dice **qué le pasó a alguien** y por qué ese programa importa. El
video de un asistente de datos funcionó así: no listaba funciones; mostraba a alguien que pregunta con sus palabras y recibe la
respuesta en segundos. La gente recuerda a la persona y el cambio, no el menú.

Esta skill decide la HISTORIA. Después: `direccion-de-arte` (concepto y planos), `estilos-visuales` (el estilo),
`video-por-codigo` (el HTML) y `control-visual` (el chequeo).

## 1. Antes de escribir: cinco respuestas

1. **¿Quién?** Una persona concreta y verosímil (rol, no nombre real): «la coordinadora que arma el informe del lunes».
2. **¿Qué le duele?** Algo que se pueda VER: pilas de archivos, el reloj, diez pestañas, la misma pregunta repetida.
3. **¿Qué cambia?** El momento en que aparece el programa. Es el giro: uno solo y claro.
4. **¿Cómo queda después?** Lo mismo del principio, resuelto (el mismo reloj, ahora con tiempo de sobra).
5. **¿Qué frase se lleva quien lo ve?** Una, de seis palabras o menos (el lema). Si no sale, la historia no está clara.

Los datos que aparezcan (cifras, resultados) son reales y comprobables, o son de ejemplo y se ven como tales. Nada
personal: ni nombres reales, ni correos, ni capturas con datos de personas.

## 2. Elige una estructura (no todas son «problema-solución»)

| Estructura | Cómo va | Para qué programa |
|---|---|---|
| **Antes y después** | El mismo lugar dos veces: caótico y luego en orden | Automatizar algo tedioso |
| **Un día en la vida** | Mañana, mediodía, tarde de una persona; el programa aparece en el momento que duele | Herramientas de trabajo diario |
| **La pregunta** | Alguien tiene una duda; vemos lo difícil que era responderla; el programa la responde en segundos | Datos, búsqueda, asistentes |
| **La carta** | El programa (o el equipo) le escribe a quien lo usa | Agradecer, lanzar, cerrar un proyecto |
| **El viaje del dato** | Seguimos a un dato o archivo de punta a punta por dentro | Explicar cómo funciona por dentro |
| **El misterio** | Empieza por el resultado asombroso y luego cuenta cómo se llegó | Logros, cifras de impacto |

## 3. El guion por momentos (se entrega ANTES de animar)

De 20 a 60 segundos, entre 4 y 6 momentos. Cada momento: tiempo, qué se ve, qué se oye y qué se siente.

```
LEMA: <seis palabras>
ESTRUCTURA: <una de la tabla>   ESTILO: <de estilos-visuales, por el tono>   FORMATO: 1080×1920 | 1920×1080
1. 0–4 s   Gancho      Se ve: ...  Se oye: ...  Se siente: curiosidad
2. 4–10 s  El dolor    Se ve: ...  (el problema hecho imagen, sin texto que lo explique)
3. 10–16 s El giro     Se ve: el programa entra (captura real dentro del estilo)
4. 16–24 s El después  Se ve: el mismo lugar del momento 2, resuelto
5. 24–28 s El lema     Se ve: lema + nombre del programa
```

Reglas: **el dolor se muestra, no se dice** (nada de «¿cansado de…?»); **una idea por momento**; el programa aparece
en el giro, no antes; el final rima con el principio (mismo encuadre, mismo personaje, otro estado).

## 4. El tono elige el estilo

| Tono de la historia | Estilos que lo cuentan bien |
|---|---|
| Cercano, humano, educativo | `papel-tactil`, `dibujo-a-mano` (cuaderno), `collage-recortes` |
| Divertido, joven, logro | `pixel-8bit`, `neo-brutalismo-pop` |
| Evento, cultura, comunidad | `risografia`, `editorial-suizo` |
| Cómo funciona por dentro | `plano-tecnico`, `isometrico`, `terminal-brutalista` |

Una historia puede pasar de un estilo a otro **solo en el giro** (el mundo «antes» en un estilo apagado y el
«después» en el estilo con color): es la única mezcla permitida, y se justifica en el guion.

## 5. El programa real dentro de la historia

- **Capturas reales** con Playwright de la app corriendo (en la vista previa del proyecto, con datos de ejemplo),
  guardadas junto al HTML: el render bloquea la red. Se enmarcan en un objeto del estilo (una pantalla de papel, un
  monitor pixelado, un recorte con cinta), no flotando sobre un fondo.
- **Cursor y escritura** cuando importa CÓMO se usa: el cursor se mueve con easing (no con resorte: se pasa del
  botón), un cambio por clic, y lo que se escribe se escribe letra por letra.
- **Acercar** a la parte de la pantalla que cuenta el momento; nunca la pantalla entera con letra de 10 px.
- Fotos o ilustraciones de apoyo: `imagen_libre` (con crédito). Voz: `voz_local`; música: `audio_libre` o `audio_local`.

## 6. Cómo se comprueba

- Ver el video sin sonido: ¿se entiende la historia? Si no, sobran palabras y faltan imágenes.
- Ver solo el primer y el último momento: ¿riman?
- Un cuadro de cada momento (`animacion_html(accion="foto", t=...)`): ¿cada uno dice UNA cosa?
- `control_visual` sin errores, y la rúbrica de `video-por-codigo`.

Ejemplo completo para copiar: `plantillas/estilos/demos/historia-informe.html` (estructura «antes y después», estilo
papel táctil, 20 s): la coordinadora del informe del lunes.
