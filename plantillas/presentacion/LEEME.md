# Presentaciones HTML

Una presentación es un único archivo HTML autocontenido (sin CDN, sin red): un lienzo de
1920×1080 que se escala a la ventana y se puede presentar en vivo, reproducir sola, exportar
a PDF o convertir en video.

## Cómo escribir `PRESENTACION`

Dentro del HTML hay una constante con el contenido:

```js
const PRESENTACION = {
  titulo: "Mi proyecto",          // nombre que aparece en la cabecera de cada diapositiva
  tema: "Subtítulo de la portada", // opcional
  diapositivas: [ /* ... */ ]
};
```

Cada diapositiva es un objeto con un `tipo` y, opcionalmente, `duracion` (segundos para el modo
video; por defecto 4). Tipos disponibles:

| tipo | campos | notas |
|---|---|---|
| `portada` | `titulo`, `subtitulo`, `pie` | tapa inicial |
| `seccion` | `titulo`, `subtitulo` | divisor de sección |
| `puntos` | `titulo`, `puntos: [1..5]` | aparecen uno a uno |
| `cifra` | `numero`, `etiqueta`, `contexto` | número grande |
| `comparacion` | `titulo`, `antes: {etiqueta, puntos}`, `despues: {etiqueta, puntos}` | dos columnas |
| `cita` | `texto`, `autor`, `cargo` | cita destacada |
| `codigo` | `titulo`, `lenguaje`, `lineas: [...]`, `resaltar` | `resaltar` = número de línea (1-based) a destacar |
| `pasos` | `titulo`, `pasos: [{titulo, detalle}, ...]` (3 a 5) | flujo con flechas |
| `cierre` | `titulo`, `subtitulo`, `contacto` | despedida |

Ejemplo mínimo:

```js
const PRESENTACION = {
  titulo: "Mi proyecto",
  diapositivas: [
    { tipo: "portada", titulo: "Mi proyecto", subtitulo: "Qué es y por qué" },
    { tipo: "puntos", titulo: "Tres ideas", puntos: ["Una", "Dos", "Tres"], duracion: 5 },
    { tipo: "cifra", numero: "90%", etiqueta: "menos errores", contexto: "tras automatizar" },
    { tipo: "cierre", titulo: "Gracias" }
  ]
};
```

## Modos

- **En vivo:** abre el HTML. Flechas, espacio o clic avanzan (en `puntos`, uno a uno);
  `F` entra/sale de pantalla completa; abajo a la derecha se ve el número de diapositiva.
- **Reproducir sola:** abre con `?play` al final (`presentacion.html?play`): se reproduce en
  bucle sola.
- **Video:** la página expone `window.neutronDuracion` y `window.neutronSeek(t)` (ver
  `puente/html_a_video.py`), que se usan para capturar cuadro a cuadro.
- **Imprimir / PDF:** con la impresión del navegador (o `puente/presentaciones.py`) sale una
  diapositiva por página de 1920×1080, con todo visible.

## Exportar

```python
from puente.presentaciones import a_pdf, a_video

a_pdf("plantillas/presentacion/presentacion.html", "salida.pdf")        # PDF, una página por diapositiva
a_video("plantillas/presentacion/presentacion.html", "salida.mp4")      # video 1920×1080
```

`a_video` admite `fps=30`, `voz=...`, `musica=...`, `srt=...` y `carpeta_trabajo=...` (igual que
el video de `puente/html_a_video.py`).
