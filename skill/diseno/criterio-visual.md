# Criterio visual medible

Referencia para páginas, paneles, videos y diapositivas. Se aplica al **resultado renderizado**, no solo al código. Los números son puntos de partida comprobables; si el encargo fija otro sistema, documenta la excepción. Atribución en `NOTICE.md`.

## 1. Señales de diseño genérico hecho por IA que hay que evitar

Una pieza no mejora por añadir efectos: mejora cuando cada decisión nace del mensaje, el contenido y el proyecto.

- **La portada de siempre:** etiqueta o *eyebrow*, titular vago centrado, texto con degradado, dos botones y una captura dentro de una tarjeta redonda. Sustituir por una afirmación concreta y una muestra real del producto, lugar o trabajo.
- **La cuadrícula perezosa:** tres o cuatro tarjetas idénticas de icono + título + párrafo usadas como toda la estructura. Repetir solo contenido verdaderamente equivalente; agrupar primero por proximidad, no meter cada grupo en una caja.
- **Cajas dentro de cajas:** paneles anidados, bordes y sombras simultáneos, radios excesivos y píldoras en todos lados. Usar una sola señal de elevación y como máximo dos niveles de contenedor.
- **Decoración sin mundo propio:** violeta o neón como atajo para «tecnología», cristal y desenfoque sin función, halos, brillos, rejillas y ruido de fondo, sombras duras fuera de un estilo neobrutalista elegido. No basta con cambiar el violeta por naranja: hace falta una idea visual propia.
- **Tipografía disfrazada:** mayúsculas espaciadas en cada etiqueta, monoespaciada para «parecer técnico», texto gris diminuto o titulares grandes sin contrastar peso, espacio y medida. La monoespaciada es para código, cifras o medición.
- **Contenido de utilería:** tableros genéricos, anillos de progreso y minigráficas sin datos, ilustraciones SVG que imitan mal una fotografía, iconos inventados de marcas, emojis como sistema de iconos o fotos de archivo presentadas como si fueran del cliente. Mostrar el sujeto real y rotular los datos ilustrativos como tales.
- **Una sola imagen repetida:** el mismo objeto, captura o composición sostiene todas las secciones. Cambiar el punto de vista o el tipo de evidencia; no repetir una foto ni una promesa salvo que ayude a comparar.
- **Sistema incoherente:** varios estilos de botón, enlace, radio, sombra o tarjeta sin diferencia de función; todos los elementos compiten con el mismo peso. Una pantalla necesita una acción principal y una idea memorable, no diez acentos.
- **Movimiento de plantilla:** todas las secciones aparecen con el mismo desvanecimiento al hacer scroll, tarjetas que se inclinan, parallax en texto, carruseles automáticos, partículas o cursores magnéticos. Son señales de efecto buscado antes que propósito.
- **Prueba social inventada:** testimonios, nombres, cargos, avatares o logos de clientes que no existen, y afirmaciones de seguridad, cumplimiento o rendimiento sin evidencia («cumple SOC 2», «300 % más rápido»). Si no hay dato real, la sección no va o queda con un marcador que se nota (`[DATO REAL]`, «Próximamente»), nunca disfrazado de final: una sección vacía es mejor que una inventada.
- **El clon:** que el conjunto imite a un producto famoso (Linear, Vercel, Stripe, Notion, Apple) sin que lo hayan pedido. Es lo que más abunda en lo que aprendieron los modelos; una referencia inspira, no es la plantilla.
- **Lenguaje intercambiable:** «solución innovadora», «eleva tu experiencia» y titulares que podrían pertenecer a cualquier producto. Nombrar qué hace, para quién y qué resultado obtiene; los botones usan verbo + objeto.

**Corrección:** escribe la tesis visual («qué se muestra, qué lidera y por qué»), elige material real y una composición. Originalidad no es variar por variar.

**Un porqué por decisión.** Antes de entregar, escribe una línea por cada decisión grande: por qué este color, esta distribución, esta tipografía, este espaciado, tarjetas o no, esta ilustración o icono. Si el porqué no cabe en una línea, la decisión no está tomada: revísala. Es lo que separa un recurso con propósito de un adorno.

## 2. Composición, jerarquía, tipografía y espaciado

### Composición y jerarquía

- Definir **una acción principal por pantalla** y como máximo dos secundarias. En una decisión, mostrar idealmente hasta cuatro opciones; si hay más, agrupar o revelar por pasos.
- Aplicar la **prueba del entrecerrar los ojos**: al difuminar el detalle deben reconocerse, en orden, elemento principal, apoyo y grupos. En cinco segundos una persona debe poder decir qué es, qué importa y qué hacer.
- Mantener un eje común de contenido. Como base web: contenedor máximo **1280 px**, márgenes laterales **80 px** en escritorio, **48 px** en tableta y **24 px** en móvil. A 390 px quedan 342 px útiles; a 375 px, 327 px.
- Para una cuadrícula editorial: **12 columnas con 24 px** de separación; en móvil, una columna y **12 px** entre elementos. Alinear bordes izquierdo y derecho; evitar sangrías a un solo lado y bloques que terminan «casi» en la línea.
- Agrupar por significado: elementos relacionados cerca, grupos distintos separados. Un borde no corrige una mala proximidad. La repetida alternancia izquierda/derecha no es ritmo si rompe el recorrido de lectura.
- En páginas de presentación, planificar por pantallas: una idea por sección y una portada que presenta el trabajo, no solo ambiente. En herramientas densas, **no forzar `100vh`**: la altura debe aceptar contenido, errores y zoom sin solapamientos.
- En móvil, reordenar de forma estructural: primero el texto o la tarea, después el apoyo visual. El orden visual, el DOM y el foco deben coincidir. Probar contenido largo, vacío y traducido, no solo el texto ideal.
- Para Neutron, la identidad nocturna parte de fondo `#13151a`, superficie `#1c2028`, borde `#363d4d`, acento `#f08a4b`, ámbar `#f5b942`, verde `#4cd48b`, azul `#79b8ff` y texto `#f2efe9`. Es una base, no permiso para pintar todo con acentos: mantener la interfaz mayoritariamente neutra.

### Tipografía: escala y contraste de tamaños

En Neutron usar `"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif`; código con `"Cascadia Mono", Consolas, monospace`. Una familia basta. Una segunda solo si cumple una función clara, es local y tiene licencia.

| Rol | Escritorio: tamaño / interlineado | Móvil: tamaño / interlineado |
|---|---|---|
| H1 | 72 / 80 px | 38 / 46 px |
| H2 | 48 / 56 px | 30 / 38 px |
| H3 o cita | 28 / 36 px | 24 / 32 px |
| Introducción | 20 / 30 px | 18 / 28 px |
| Cuerpo | 16 / 26 px | 16 / 26 px |
| Texto secundario | 14 / 20 px | 14 / 20 px |
| Etiqueta | 13 / 16 px, peso 500 | 13 / 16 px, peso 500 |

- Entre niveles jerárquicos adyacentes buscar al menos **1,3×** en escritorio y **1,2×** en móvil. Si dos tamaños parecen iguales, separar también peso, espacio o tono; no crear tamaños arbitrarios intermedios.
- Una composición editorial puede llegar a **96 px (6 rem)** como máximo, no por defecto. Una escala fluida útil para H1 es `clamp(38px, 5vw, 72px)`, siempre comprobando los cortes reales.
- Cuerpo normal **16 px**; nada esencial por debajo de **13 px**. Peso 400 para lectura, 500 para énfasis y controles, 600 solo cuando el rol lo necesita. Evitar 700/800 y pesos ligeros bajo 20 px como solución automática.
- Titulares de 40 px o más: interlineado **1,05–1,2** y tracking aproximado **−0,01 a −0,03 em**, nunca menos de **−0,04 em**. Cuerpo: **1,5–1,8**; introducciones: **1,4–1,6**. A mayor medida, algo más de interlineado.
- Medida de prosa: **45–75 caracteres**, con **60–65 ch** como objetivo cómodo. No reducir la fuente para hacer caber un titular: editar el texto o cambiar la composición.
- Usar `text-wrap: balance` en titulares y `text-wrap: pretty` en prosa como mejoras progresivas. Revisar viudas, cortes manuales y palabras largas en cada ancho.
- En texto claro sobre fondo oscuro, compensar si hace falta con un poco más de interlineado, tracking o peso, sin bajar el contraste. Conservar zoom del navegador y escalado de texto al **200 %**.

### Espaciado y legibilidad funcional

- Usar una sola escala: **4, 8, 12, 16, 24, 32, 48, 64, 96, 128 px**. Los cuatro últimos son principalmente ritmo de sección; no inventar valores para arreglar cada caja.
- Relaciones de partida: icono–texto **8–12 px**; campos del mismo grupo **12–16 px**; tarjetas **24 px** en escritorio y **12–16 px** en móvil; relleno de tarjeta **24/16 px**; título de sección a contenido **48/32 px**.
- Separar secciones con **64–128 px** según densidad. Dejar más espacio **sobre** un encabezado que debajo: por ejemplo, 32–48 px arriba y 12–16 px debajo dentro de un grupo.
- Contraste mínimo: **4,5:1** para cuerpo y placeholders; **3:1** para texto grande, iconos esenciales, límites de controles y foco. No comunicar estados solo con color.
- Objetivos táctiles de **44 × 44 px** y al menos **8 px** entre objetivos próximos. Foco visible de **2 px**, separado **2 px** del control, sin animarlo.
- Revisar como mínimo a **1440, 768 y 375 px**, más una pasada de estrés a **320 px**: sin scroll horizontal, recortes, colisiones ni contenido bajo barras fijas.

## 3. Movimiento: duración, easing y coreografía

El movimiento debe explicar una acción, un cambio de estado, una relación espacial o una jerarquía; también puede sostener **un** momento de identidad. Antes de implementar, escribir cuatro líneas: momento focal, continuidad, feedback y presupuesto de rendimiento.

### Duraciones y distancias

| Uso | Duración de referencia |
|---|---:|
| Pulsación o respuesta inmediata | 90–100 ms |
| Hover y cambios pequeños | 120–180 ms |
| Cambio rutinario de estado | 150–300 ms |
| Indicador o desplazamiento acotado | 240 ms |
| Panel, overlay o transición de vista | 300–500 ms |
| Entrada focal deliberada | 500–800 ms |
| Entrada completa de portada | como máximo ≈1,1 s |
| Ciclo justificado dentro de una visual | 2,5–4 s |

- Salidas más rápidas que entradas: aproximadamente **60–80 %** de su duración. Referencias: hover 150 ms al entrar y 120 ms al salir; menú 200/120 ms; foto 600/400 ms.
- Curvas: UI `cubic-bezier(.2,.8,.2,1)`; llegadas `cubic-bezier(.22,1,.36,1)`; recorridos reversibles `cubic-bezier(.65,0,.35,1)`; `linear` solo para ciclos continuos. Sin rebote, elasticidad ni sobreimpulso salvo que el concepto lo justifique.
- Distancias pequeñas: botón **1 px**, tarjeta enlazada **2 px**, flecha **3 px**, menú **6 px**, entrada de apoyo **12 px**; zoom de foto **1,02–1,03**. Ningún hover debe mover vecinos ni hacer perder el puntero.
- Animar principalmente `transform` y `opacity`; color para feedback. No animar `width`, `height`, `top`, `left`, márgenes o padding. Limitar `clip-path`, filtros, sombras y desenfoque a zonas pequeñas y medir su fluidez.

### Coreografía y escalonado

- Una portada puede ordenar: titular → apoyo → acción → evidencia visual. Como referencia, líneas del H1 de **700 ms**, separadas **80 ms**; apoyo de **520 ms**, separado **60 ms**. Todo reposa alrededor de **1,1 s**.
- Escalonar hermanos solo cuando aparecen como una lista: **40–80 ms** entre elementos y **240 ms** como retraso acumulado máximo. No convertir cada sección recorrida en otra lista escalonada.
- Un momento focal por pantalla; en una página larga, uno o dos como máximo. Lo demás responde bajo el puntero o cambia de estado sin competir por atención.
- El contenido nace visible y legible sin JavaScript. No usar loaders, retrasos para poder leer ni entradas que ocultan información. La animación termina en un estado completo, también al interrumpirla.
- Todo loop no esencial se detiene fuera de pantalla o en pestaña oculta. Si algo sigue moviéndose después de **5 s**, ofrece pausa visible y accesible; nunca dos loops en un mismo panel.

### Cuándo NO animar

No animar una zona estática solo porque existe; no animar lectura densa, tablas, cada entrada por scroll, texto en parallax ni foco. Evitar scroll-jacking, pestañas o carruseles automáticos, parpadeos aleatorios, texto revuelto, tarjetas que siguen el cursor y movimiento que retrasa una tarea. Si quitar la animación no elimina significado, continuidad o carácter deliberado, quitarla.

### `prefers-reduced-motion`

Toda animación web necesita una alternativa con `@media (prefers-reduced-motion: reduce)`: eliminar o reducir mucho el desplazamiento espacial y mostrar el estado final. Conservar cambios inmediatos de color u opacidad cuando comunican feedback. Contadores con su cifra final, visuales con su fotograma terminado, nada oculto y sin loops. Comprobar la misma interacción en modo normal y reducido; acortar una duración no basta si el recorrido sigue completo.

### Video HTML determinista en Neutron

Para cualquier HTML que capture `puente/html_a_video.py`, el contrato de movimiento es distinto de una página interactiva:

- `window.neutronDuracion`: duración total en segundos.
- `window.neutronSeek(t)`: función **síncrona y determinista**; todo el estado visual se calcula desde `t`, sin reloj de pared ni azar no sembrado.
- `window.neutronListo = true` cuando terminó de armarse el DOM.
- Para ese movimiento están prohibidos CSS `animation`/`transition`, `setTimeout`, `setInterval` y `requestAnimationFrame`. El parámetro `?play` puede activar un bucle rAF **solo para la vista previa**.

## 4. Video vertical y diapositivas

### Video vertical 9:16

- Lienzo base **1080 × 1920 px**. Fondo a sangre; texto, rostro, producto y dato esencial dentro de la zona segura.
- Zona segura interna conservadora de Neutron: **108 px a cada lado, 192 px arriba y 420 px abajo**; es decir, esenciales entre `x=108…972` e `y=192…1500`. Además, no poner texto en la franja derecha de **180 px** entre `y=700…1500`, donde suelen aparecer controles de plataformas. No es una medida universal: si el destino publica otra, prevalece la más restrictiva y se comprueba con su interfaz.
- Tamaños sobre el lienzo de salida: gancho **80–104 px**, título **64–80 px**, cuerpo y subtítulos **42–52 px**; interlineado **1,05–1,15** en titulares y **1,25–1,45** en apoyo. Mínimo absoluto **36 px** solo para crédito no esencial.
- Titular en hasta **3 líneas**; subtítulos en hasta **2 líneas** y aproximadamente **24–36 caracteres por línea**. Una idea por escena, una acción o dato dominante; dividir antes que encoger.
- Tiempo de lectura: `duración_visible ≥ máx(1,5 s; palabras / 3 + 0,5 s)`. Redondear a fotogramas enteros. El primer mensaje reconocible aparece en los primeros **0,8 s**, sin intro vacía.
- Un movimiento focal a la vez; entradas de **300–600 ms** y una pausa final suficiente para leer. Revisar fotogramas de inicio, mitad y fin, cortes entre escenas y la zona segura en todo `t`, no solo en el fotograma final.

### Diapositivas 16:9

- Lienzo base **1920 × 1080 px**. Mantener una zona segura mínima de **5 %: 96 px laterales y 54 px verticales**; para texto usar preferiblemente **120 px laterales y 72 px verticales**. Nada esencial pegado al borde ni bajo controles del reproductor.
- **Una idea por diapositiva.** El título comunica la conclusión, no solo el tema. Como máximo orientativo: título de **2 líneas**, **5 apoyos** de hasta **12 palabras** cada uno y una visual o gráfico principal. Si hace falta más, dividir en pasos o diapositivas.
- Título **64–80 px**, cuerpo **36–44 px**, fuentes o créditos **28–32 px**; **28 px** es el mínimo, no el objetivo. Interlineado **1,15–1,3** en títulos y **1,25–1,45** en cuerpo; líneas de aproximadamente **35–60 caracteres**.
- Contraste de **4,5:1** en texto normal y **3:1** en texto grande y marcas esenciales. Etiquetar directamente líneas y barras; no depender de una leyenda lejana ni solo del color.
- Prueba de fondo de sala: reducir la diapositiva al **25 % (480 × 270 px)** y comprobar que en **3 segundos** se identifican titular, idea y foco visual. Si solo se distingue una mancha de texto, simplificar o ampliar; no presumir legibilidad porque se ve bien en el monitor.
- Animar únicamente para revelar una secuencia o relación. Si la presentación se exporta a video con Neutron, aplicar también el contrato determinista y los tiempos de lectura del apartado anterior.

## 5. Rúbrica de revisión: 10 criterios, escala 0–4

Puntuar con capturas, recorridos o fotogramas identificados. **0** = roto o ausente; **1** = deficiente, fallos importantes; **2** = suficiente, debilidades visibles; **3** = sólido, retoques menores; **4** = excelente, intencional y verificado. En la tabla se anclan 0, 2 y 4; 1 y 3 son los niveles intermedios. Un 4 no significa simplemente «no encontré errores».

| # | Criterio | Qué mirar | 0 | 2 | 4 |
|---:|---|---|---|---|---|
| 1 | **Jerarquía y composición** | Prueba de entrecerrar los ojos, foco principal, recorrido, agrupación, alineación, densidad y una idea por pantalla. | No hay recorrido o hay solapamientos que impiden usarla. | Se reconoce lo principal, pero compiten elementos o el ritmo es irregular. | Recorrido inequívoco y composición deliberada en todos los tamaños. |
| 2 | **Originalidad y coherencia** | Tesis visual, señales genéricas de IA, material real, un sistema de componentes y un momento memorable sin adornos gratuitos. | Plantilla intercambiable o estilos incompatibles. | Hay identidad parcial, pero persisten recursos genéricos o variantes sin función. | Se reconoce un mundo propio y cada recurso pertenece al mismo sistema. |
| 3 | **Tipografía y espaciado** | Escala por roles, contraste de tamaños, pesos, medida, interlineado, tracking, escala de espacios y ritmo. | Texto ilegible, desbordado o sin jerarquía. | Se lee, pero hay tamaños arbitrarios, medidas pobres o espaciado monótono. | Roles claros, lectura cómoda y ritmo consistente incluso con texto extremo. |
| 4 | **Responsive** | 1440/768/375 px, estrés a 320 px, zoom 200 %, contenido largo, orden visual/DOM y ausencia de scroll horizontal. | Se rompe, se corta o impide la tarea en un tamaño. | Funciona en los anchos principales, con apreturas o cortes menores acotados. | La estructura se adapta y conserva prioridad y controles en todos los casos probados. |
| 5 | **Accesibilidad** | Contraste, teclado, foco, nombres y etiquetas, alt, 44 × 44 px, no depender del color y reduced motion. | Hay un bloqueo de teclado, contraste o percepción. | Recorrido básico posible, pero faltan señales o alternativas no críticas. | Flujo completo verificado con alternativas y estados perceptibles. |
| 6 | **Movimiento** | Propósito, duración, easing, coreografía, interrupción, rendimiento, pausa, reduced motion y determinismo si es video. | Movimiento que bloquea, marea o deja contenido oculto. | Cumple en general, pero sobra movimiento o hay saltos y tiempos torpes. | Cada movimiento explica algo; normal y reducido conservan el significado. |
| 7 | **Errores visuales** | Recortes, colisiones, desbordes, imágenes vacías o deformadas, estados vacío/carga/error, controles y superficies del navegador. | Errores graves en el flujo principal. | Persisten defectos visibles localizados sin bloqueo total. | No quedan defectos sin explicar en los estados y capturas revisados. |
| 8 | **Legibilidad** | Tamaño real, contraste, medida, densidad, lectura a distancia, subtítulos, zona segura y tiempo en pantalla. | El mensaje esencial no puede leerse en su contexto. | Se lee en condiciones ideales, pero hay zonas pequeñas, densas o fugaces. | Se entiende con comodidad en el dispositivo, distancia y tiempo previstos. |
| 9 | **Identidad del proyecto** | Paleta, voz, tipografía, recursos reales y continuidad; en Neutron, su paleta y lenguaje para personas no técnicas. | Podría ser de cualquier marca o contradice la identidad dada. | Usa algunos tokens, pero el conjunto sigue siendo genérico. | Es reconocible sin ocultar el logo y nunca sacrifica claridad por marca. |
| 10 | **Claridad del mensaje** | Qué es, para quién, una idea y una acción; titulares concretos, lenguaje cotidiano, honestidad de datos y próximos pasos. | No se entiende qué se ofrece o qué hacer. | Se entiende tras leer con atención; quedan jerga o mensajes competidores. | Se comprende en cinco segundos y cada elemento apoya la misma conclusión. |

**Cómo cerrar la revisión:** sumar **0–40 puntos**. El objetivo de entrega es **32/40 o más**, sin ningún 0 y sin un 1 en responsive, accesibilidad, errores visuales o legibilidad. Una nota alta no compensa un bloqueo. Si no alcanza, corregir primero el criterio más bajo y volver a capturar. Si el diseño no necesita animación, movimiento puede obtener 4 cuando los cambios de estado sean claros y no falte una transición necesaria.

Registrar cada puntaje como `criterio | 0–4 | evidencia (archivo/captura, ancho o tiempo) | corrección pendiente`. Una puntuación sin evidencia no cuenta.

## 6. Lista de comprobación antes de entregar: 14 puntos

1. **Mensaje y tarea:** en cinco segundos se distingue qué es, para quién, la idea principal y una acción con verbo + objeto.
2. **Dirección propia:** se eliminaron las señales genéricas de IA y existe una tesis visual coherente con el proyecto y material real.
3. **Sistema:** bordes alineados, escala tipográfica por roles, medida de 45–75ch y espacios tomados de una sola escala.
4. **Responsive:** capturas a 1440, 768 y 375 px, estrés a 320 px y zoom 200 %; no hay scroll horizontal, cortes ni solapamientos.
5. **Contraste y controles:** 4,5:1 en texto normal, 3:1 en texto grande y controles; objetivos de 44 × 44 px y estados no comunicados solo por color.
6. **Teclado y semántica:** foco visible, orden DOM/visual coincidente, nombres, etiquetas, alt y encabezados comprobados en el flujo principal.
7. **Contenido y estados:** textos largos, vacío, carga, error y éxito revisados; no quedan placeholders, recursos rotos ni datos ilustrativos sin rotular.
8. **Movimiento normal:** cada animación tiene propósito, entra en los tiempos y curvas definidos, no provoca saltos y todo loop largo puede pausarse.
9. **Movimiento reducido y video:** la alternativa reduced motion conserva el significado; el video de Neutron pasa `neutronSeek(t)` en varios tiempos con resultados deterministas.
10. **Formato de salida:** en vertical y diapositivas se respetan zona segura, tamaños mínimos, una idea por pantalla y tiempo de lectura.
11. **Evidencia visual:** se miraron capturas día/noche cuando aplica y fotogramas inicio/mitad/fin; no hay imágenes vacías, deformadas, texto cortado ni diferencias sin explicar.
12. **Rúbrica y restos:** los 10 criterios tienen nota 0–4 y evidencia, se alcanza el umbral de entrega y toda excepción o fallo restante queda escrito con su siguiente acción.
13. **Recorrido control por control:** se pulsó cada botón, enlace, menú, pestaña, formulario y ventana, uno por uno, en cada tema y en celular, y se anotó qué hizo («Registrarme → abre el formulario, sin errores en la consola»; «formulario vacío → avisa qué falta»). Un control que parece activo y no hace nada es un fallo. La receta de `probar_flujo` sirve de evidencia; si la pieza no se puede abrir (boceto estático), se dice y se revisa el código.
14. **Nada inventado y un porqué por decisión:** sin testimonios, logos ni afirmaciones sin respaldo, sin clonar un producto famoso, y una línea de porqué por cada decisión grande.
