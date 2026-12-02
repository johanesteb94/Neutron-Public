---
name: control-visual
description: Revisar una animación o un video HTML (contrato de video-por-codigo) ANTES de renderizarlo, y su resultado después, para que no salga con textos fuera de límites, cortados, encimados, sin contraste, con demasiado texto o con aspecto de diapositiva. Usar siempre antes de html_a_video o de entregar un video, una presentación o una animación; cuando digan «se sale de la pantalla», «se ve cortado», «fuera de límites», «detalles mal hechos»; y como criterio verificable en cada encargo visual.
disable-model-invocation: true
---

# Control visual

Un video puede pasar todas las pruebas y verse de aficionado. Esta revisión tiene dos partes: una **medida** (sin
modelo, la hace la máquina) y una **mirada** (la hace quien revisa, con capturas). Las dos van antes de renderizar.

## 1. La medida: `control_visual`

Herramienta MCP de Neutron: `control_visual(proyecto, ruta, ancho=1080, alto=1920)`. Abre la página sin red, la lleva a
un instante cada 0,25 s con `neutronSeek(t)` y mide la **tinta** de cada texto (no la caja del elemento):

| Revisa | Nivel |
|---|---|
| Texto que se sale de la pantalla, que se corta (overflow) o que se pisa con otro | error |
| Contraste WCAG bajo (4,5:1 en texto normal, 3:1 en grande) | error |
| Código no determinista (@keyframes, transition, timers, `Math.random` sin semilla) o que carga de internet | error |
| Fuera de la zona segura (9:16: lados 6 %, arriba 12 %, abajo 18 %; 16:9: 5 %) | aviso |
| Más de 6 palabras en una frase grande, más de 14 en pantalla, más de dos niveles de tamaño | aviso |
| Rótulos numerados de diapositiva (01, 02…) y escenas hechas con 3 o más `<section>` | aviso |
| Una frase grande encima de trazos del dibujo (SVG) sin un fondo o velo que la separe | aviso |

Los trazos se recorren punto a punto y se confirman con `elementsFromPoint` (un elemento con `pointer-events: none`
no cuenta como tapa). Los subtítulos (`data-nv="subtitulo"` o clase `subtitulos`) pueden ir en la franja de abajo.

**Regla:** con un error no se renderiza; los avisos se corrigen o se justifica por qué no. En un encargo, el criterio es
«`control_visual` dice BIEN» (desde Python: `puente.control_visual.revisar(html)` y `texto(r)`).

## 2. La mirada: lo que la máquina no ve

Capturar inicio, mitad y final de cada plano (o los cuadros del MP4 con FFmpeg) y mirarlos contra:
- Las preguntas de calibración de `direccion-de-arte` (¿podría ser una diapositiva?, ¿sé dónde mirar en 0,2 s?).
- El estilo elegido (`estilos-visuales`): ¿la paleta y las tipografías son las del estilo y nada más?, ¿los íconos tienen
  el mismo trazo?, ¿los subtítulos tienen el tratamiento del estilo?
- Los detalles: íconos que tocan el texto, elementos que se cruzan a medias, líneas que no cierran, alineaciones que
  casi coinciden (o coinciden o están claramente separadas).
- La rúbrica de `skill/diseno/criterio-visual.md` (10 criterios 0–4; entregar con 32/40 o más).

Un ejecutor no se califica a sí mismo con capturas (gasta mucho y se aprueba solo): las mira quien revisa.

## 3. Después de renderizar

Sacar 3–5 cuadros del MP4 (`ffmpeg -ss <t> -i video.mp4 -frames:v 1 cuadro.png`) en los momentos especiales y en los
cambios de plano, y revisar que el video final se vea como la página: tamaño, subtítulos dentro de su franja, audio.
