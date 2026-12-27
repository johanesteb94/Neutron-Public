---
name: video-por-codigo
description: Hacer animaciones y videos cortos POR CÓDIGO en este equipo, sin nube, con HVE (renderizador WebGPU) y FFmpeg a través de la herramienta MCP video_local de Neutron. Usar cuando se pida «haz una animación», «un video de N segundos», «un loop», «un GIF», «presenta el logo», «muestra cómo funciona X en video»; o para explicadores de un proyecto. No es para video generado por IA a partir de texto ni para editar video grabado.
disable-model-invocation: true
---

# Video por código

Cada cuadro es una **escena JSON** que se calcula con código (la cámara, las piezas y las luces en el instante t).
HVE la renderiza en la tarjeta de video de este equipo y FFmpeg une los cuadros en un MP4. Nada sale a internet.

**¿Calidad de cine, figuras, ambiente?** No se arma a mano con esferas y cajas: skill `cine-3d` y su kit
`plantillas/cine3d/` (mallas talladas, acumulación entre cuadros, acabado). Lo de abajo es para escenas sencillas.

## Flujo (siempre en este orden)

1. **`video_local(accion="estado")`**: que HVE, Node y FFmpeg estén listos; dice dónde está la guía completa de HVE
   (`skills/code-based-films/SKILL.md` dentro de su carpeta) para escenas avanzadas (personajes, materiales, sonido).
2. **Plan corto**: duración, cuadros por segundo (24), tamaño (960×540 basta; 1280×720 para algo final), qué se mueve.
3. **Generar las escenas** con un script de Python en una carpeta de trabajo (nunca dentro del proyecto):
   `escenas/f_0001.json … f_NNNN.json`, partiendo de una escena base y cambiando por cuadro lo que se mueve.
4. **`video_local(accion="secuencia", escena=".../escenas/f_%04d.json", desde=1, hasta=N, cuadros=".../cuadros",
   spp=32)`**: compila UNA vez y renderiza todos. Si Ollama ocupa la GPU, la herramienta pregunta; con
   `liberar_gpu=true` lo descarga y sigue.
5. **`video_local(accion="unir", cuadros=".../cuadros", salida=".../video.mp4", fps=24)`**.
6. Mirar 2 o 3 cuadros (imágenes) antes de dar el video por bueno, y contarle al dueño cuánto tardó.

## La escena (formato de HVE, lo mínimo)

```json
{"version": 1,
 "render": {"width": 960, "height": 540, "spp": 32, "maxBounces": 8, "post": {"tonemap": "agx", "exposure": 0.2}},
 "camera": {"position": [0, 0.9, 3.4], "target": [0, 0.45, 0], "fov": 36},
 "materials": [{"baseColor": [0.62, 0.6, 0.57], "roughness": 0.85},
               {"baseColor": [1, 0.77, 0.34], "metallic": 1, "roughness": 0.3},
               {"baseColor": [1, 1, 1], "transmission": 1, "ior": 1.5, "roughness": 0}],
 "meshes": [{"primitive": "box", "size": [6, 0.1, 6], "materials": [0]},
            {"primitive": "sphere", "radius": 0.4, "segments": 128, "rings": 64, "materials": [1]}],
 "instances": [{"mesh": 0, "position": [0, -0.05, 0]}, {"mesh": 1, "position": [0, 0.4, 0]}],
 "lights": [{"type": "rect", "position": [-2, 2.6, 2], "target": [0, 0.4, 0], "size": [1.2, 1.2],
             "color": [1, 0.9, 0.78], "intensity": 9}],
 "environment": {"type": "color", "color": [0.08, 0.09, 0.12], "intensity": 1}}
```

Ejemplo completo: `engine/examples/hello.json` de HVE. Movimientos típicos por cuadro `i` de `N`:
órbita de cámara `a = 2π·i/N` → `position = [r·sin a, h, r·cos a]`; objeto que sube con suavidad
`y = y0 + d·(3u² − 2u³)` con `u = i/N`; giro de una pieza cambiando su `rotation` si la escena la usa.

## Lo medido (RTX 3050 4 GB, GPU libre)

- 48 cuadros 960×540 a 32 spp: **64 s en total** (≈0.5 s por cuadro + ~10 s de arranque). 5 s de video ≈ 1-1.5 min.
- Escenas pesadas (millones de triángulos, cientos de miles de luces) son 20-40 veces más lentas: avisar antes.
- Con un juego o un modelo de Ollama en la GPU, todo es 2-3 veces más lento.

## Música y Estudio (2026-11-20)

- **Música local** (paquete OPCIONAL, ACE-Step 1.5, MIT): `audio_local(accion="estado")`. Si no está instalado, se le
  pregunta al dueño **dónde** instalarlo (`accion="revisar", destino=...` dice espacio y avisa si es C:; ocupa unos
  15–20 GB) y solo con su sí `accion="instalar"`. Generar: `accion="musica"`, `descripcion` en inglés (estilo,
  instrumentos, ánimo, p. ej. «calm corporate piano, soft strings, 90 bpm»), `duracion` 5–180 s, `letra` opcional y
  `salida` dentro de `datos/estudio/`. Con 4 GB de VRAM va sin el modelo de letras; la GPU se libera como en el video.
- **Sin ACE-Step (otro equipo, poca VRAM)**: música ya hecha con licencia abierta, `audio_libre(consulta, tipo="musica",
  largo="medio")` y `audio_libre(accion="descargar", id=...)`: queda en `datos/estudio/audio_libre/` con su crédito en
  `CREDITOS.md`, que **va en los créditos del video** (CC BY lo exige). Nunca NC ni ND.
- **Efectos de sonido** (2026-11-26, Earshot, CPU, sin red): `sonido_local(accion="efecto", descripcion="un whoosh para
  el título", duracion=1.5)` para transiciones, apariciones de texto, clics y ambientes. Un efecto por momento visual,
  sincronizado con el cuadro (el resumen dice `peak at`: el golpe cae en ese segundo). No hace melodías ni voz.
  Mezcla: primero música + efectos con FFmpeg (`adelay` y `amix`), luego `audio_local(accion="mezclar")` al video.
- **Ponerla al video**: `accion="mezclar", video, audio, salida, volumen, duracion_video` (fundido de salida).
- **Entregarlo**: lo que quede en `datos/estudio/` (con un `<archivo>.json` al lado: titulo, descripcion) aparece en
  **🎬 Estudio** del panel: el dueño lo ve, lo abre en VLC y escribe «¿qué quieres cambiar?» (llega al tablero con
  etiqueta `estudio`). `accion="abrir"` lo abre en VLC desde aquí.

## Estilo moderno

Para promos y videos HTML con nivel de redes sociales actuales, el acabado visual es parte del encargo, no una pasada opcional.

**El orden (2026-11-23, después de un video «genérico y fuera de límites»):**
1. `directorio/PROYECTO.md`: qué es el proyecto y si tiene estilo propio.
1b. Si el video presenta un programa: skill `contar-historias` (la historia y el guion por momentos), no un
   recorrido de botones.
2. Skill `direccion-de-arte`: tres conceptos, uno elegido, y el plan plano por plano (el contrato).
3. Skill `estilos-visuales`: UN estilo (del catálogo o el propio) y sus tokens de `plantillas/estilos/estilos.css`.
4. El HTML, armado con `plantillas/movimiento/movimiento.js` (Mov) y el kit del estilo; no un motor nuevo.
5. Skill `control-visual`: `control_visual` sin errores antes de renderizar, y la mirada a los cuadros.
6. **Sacarlo**: `animacion_html(accion="video"|"gif"|"foto", ruta, formato, ...)` en local, sin GPU. El video sale en tres
   versiones comprimidas una sola vez: `X.mp4` (Instagram, TikTok, YouTube), `X-original.mp4` (guardar y editar) y
   `X-ligera.mp4` (WhatsApp). **Nunca volver a comprimir un MP4**: para otra versión se sale de los cuadros otra vez.
   **Para redes se diseña en vertical desde el principio** (`formato="vertical"`, 1080×1920): un video apaisado metido en
   un celular deja el texto a un tercio de su tamaño y se ve sin calidad aunque el archivo sea perfecto. ¿Hacen falta los
   dos? Dos composiciones de la misma historia, no una estirada. Texto de 48 px o más, poco grano: el grano se come la
   compresión de la red. Por WhatsApp, enviarlo como documento conserva la calidad.
   Narración: `voz_local(accion="narrar", trozos, voz)` deja `voz.wav` y `subtitulos.srt`; una voz propia (`ref-…`) la
   agrega solo la persona en el Estudio, y su crédito («voz sintética…») va en el video. GIF para un chat o
   un correo (12 fps; `pixelado=true` en pixel art), PNG de un instante para la portada. Las demos de
   `plantillas/estilos/demos/` (carta 8 bits, afiche en risografía) son el punto de partida para copiar.
   Fotos o ilustraciones ya hechas: `imagen_libre` (con su crédito), copiadas junto al HTML.

1. **Empezar por el criterio.** Leer `skill/diseno/criterio-visual.md` y `plantillas/movimiento/LEEME.md` antes de dibujar. Escribir una tesis visual breve (qué se muestra, qué lidera y por qué), una idea por pantalla y una zona segura acorde al formato.
2. **Usar la librería común.** Cargar `plantillas/movimiento/movimiento.js` por ruta relativa desde el HTML y usar sus funciones en vez de crear otra colección de easings, gestores de escena o utilidades de interpolación. No se añaden npm, CDN, fuentes remotas ni otras dependencias. Las firmas y el nombre global se toman de `LEEME.md`; no se inventan.
3. **Dirección, no adornos.** La tipografía cinética lleva el mensaje: palabras clave grandes, contraste real de tamaños y entradas coreografiadas con pausas de lectura. Mover la cámara con zoom o paneo suave y separar fondo, sujeto y detalle en capas de parallax. La ilustración usa SVG limpio, nunca pixel-art salvo que el concepto lo pida expresamente. Degradados, brillos difusos y grano sutil aportan profundidad sin tapar el contenido.
4. **Variar con intención.** Alternar cortes, fundidos, máscaras, barridos y zoom según la relación entre escenas; no aplicar el mismo efecto a todas. Un movimiento focal a la vez: el siguiente elemento entra cuando el anterior ya se entiende.
5. **Mantener el contrato.** `window.neutronDuracion`, `window.neutronSeek(t)` síncrona y determinista, y `window.neutronListo = true` al terminar el DOM. Nada de `setTimeout`, `setInterval`, `animation` o `transition` de CSS; `requestAnimationFrame` solo en el bucle de vista previa activado por `?play`. Todo cuadro depende únicamente de `t`.
6. **Revisar lo renderizado.** Capturar inicio, mitad y final de cada escena y los tiempos críticos del encargo. Comprobar ancho, recortes, contraste, lectura, zona segura y determinismo. Puntuar los **10 criterios (0–4)** de la rúbrica de `criterio-visual.md`, con captura o tiempo como evidencia y corrección pendiente; entregar con **32/40 o más**, sin los bloqueos que indica la rúbrica.

### Efectos disponibles

La referencia normativa de nombres y parámetros es `plantillas/movimiento/LEEME.md`. El repertorio que se debe buscar allí y en `movimiento.js`, usando el efecto que exista en la versión integrada, es:

- **Entradas y salidas:** fundido, desplazamiento, escala y revelado por máscara.
- **Coreografía:** retardo, escalonado de hermanos, secuencias y solapamiento entre escenas.
- **Tipografía:** líneas enmascaradas, palabras clave, énfasis por escala y cambios de texto por tiempo.
- **Cámara:** zoom, paneo, deriva y parallax por capas.
- **Transiciones:** corte, fundido cruzado, barrido, círculo, división y máscara diagonal.
- **SVG:** trazo progresivo, recorrido sobre una ruta, rotación y cambio de forma interpolado.
- **Detalle continuo:** pulsos, órbitas, brillos y ciclos sembrados, siempre calculados desde `t` y sin competir con la lectura.

Si un efecto concreto no está en la librería, se propone allí como ampliación o se implementa con primitivas puras sin duplicar una función que ya exista. La lista anterior describe el repertorio visual, no sustituye las firmas documentadas en `LEEME.md`.

## Cuidados

- La calidad sube con `spp` (32 borrador, 128-256 final) y el tiempo también.
- Los videos y cuadros van a una carpeta de salida, no al repositorio.
- Nada de logos, personajes o marcas ajenas sin permiso del dueño.

## Voz para narrar

Neutron narra en local con `voz_local`: **Lola (Qwen3-TTS)** es la más natural y la de por omisión si está instalada (ganó una prueba a ciegas el 2026-12-07; pide tarjeta NVIDIA, ~30 s por frase en una de 4 GB; si la tarjeta está ocupada habla Dora y el resultado lo dice en `aviso`; no cambia de velocidad). **Dora, Alex y Santa (Kokoro)** son el respaldo rápido sin tarjeta; Claude y Ald (Piper), las más rápidas y más robóticas. Se instalan desde el Estudio («Instalar voz» y, aparte, «Instalar Lola, la voz más natural», ~6 GB). No clonar la voz de una persona sin su autorización.
