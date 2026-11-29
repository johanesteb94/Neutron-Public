# Contrato — obra piloto «Modo día y ¿Cómo usarlo?»

Primera obra colaborativa de Neutron (`DISENO_COLABORATIVO.md`, fase 1). Diseño aprobado: `DISENO_VISUAL.md` y el
boceto `borradores/boceto_modo_dia_y_ayuda.html`. Escrito por Claude el 2026-11-04.

## Segmentos y dueños de archivos

Un segmento **solo edita sus archivos**. Si necesita algo de otro, no lo cambia: lo anota en su respuesta final.

| Segmento | Archivos propios | Prueba que debe pasar |
|---|---|---|
| **A · estilos del panel** | `borradores/panel.html`, `scripts/armar_panel.py` | `pytest tests/test_tema.py -k "panel or armar"` |
| **B · modo simple** | `puente/panel/simple.html` | `pytest tests/test_tema.py -k simple` |
| **C · selector y ayuda** | `puente/panel/plantilla.html` | `pytest tests/test_tema.py -k plantilla` |
| Contrato (Claude) | `tests/test_tema.py`, este archivo | — |

`puente/panel/index.html` **no es de nadie**: se genera con `scripts/armar_panel.py` al integrar (lo hace Claude).

## Interfaz común (todos la respetan igual)

1. **Tokens de color** (nombres de uso, no de color). Noche en `:root{…}`; día en `:root[data-tema="dia"]{…}` y
   repetido en `@media (prefers-color-scheme: light){:root[data-tema="auto"]{…}}` para «Automático».
   Valores exactos:

```css
:root{
  --fondo:#0b1020;--fondo-luz:#1b2442;--superficie:#111a2e;--superficie-2:#18233a;--borde:#2b3855;
  --texto:#f3f6ff;--texto-suave:#9eacc9;--acento:#8b9cff;--acento-fuerte:#6577e9;--sobre-acento:#ffffff;
  --ok:#63d7ad;--ok-fondo:#16372f;--aviso:#f3c878;--aviso-fondo:#3a301c;--error:#ff8c98;--error-fondo:#3b202b;
  --info:#81baff;--sombra:0 8px 24px #00000055;color-scheme:dark}
:root[data-tema="dia"]{
  --fondo:#f5f7fb;--fondo-luz:#e8ecf8;--superficie:#ffffff;--superficie-2:#eef1f8;--borde:#d7deeb;
  --texto:#18213a;--texto-suave:#55617f;--acento:#4f5fd8;--acento-fuerte:#4453c9;--sobre-acento:#ffffff;
  --ok:#0f7a54;--ok-fondo:#ddf3ea;--aviso:#8a5a00;--aviso-fondo:#fbefd6;--error:#b8283f;--error-fondo:#fbe2e6;
  --info:#1f5fbf;--sombra:0 6px 18px #1a24401a;color-scheme:light}
```

   - Se pueden **agregar** tokens (p. ej. `--nvidia`, `--codigo`, `--superficie-3`) si se definen en noche y en día.
   - Los nombres viejos (`--bg`, `--panel`, `--text`, `--muted`, `--purple`…) pueden quedar como **alias** en
     `:root` (`--bg:var(--fondo)`) para no reescribir todo; un alias no lleva color propio.
   - **Fuera de esos bloques no queda ningún color fijo** (`#xxxxxx`, `rgb(…)`, `rgba(…)`): todo con `var(--…)`.
     Para transparencias, `color-mix(in srgb, var(--acento) 20%, transparent)`.
   - En noche el panel debe **verse igual que hoy**: se elige el token más cercano al color que había.
2. **Atributo y preferencia:** `<html data-tema="auto">`; valores `auto`, `dia`, `noche`. Se guarda en
   `localStorage["neutron.tema"]` (el panel y el modo simple comparten el mismo origen: elegir en uno vale en el
   otro). Botones con `data-elegir-tema="auto|dia|noche"`. Todo acceso a `localStorage` va en `try/catch`.
3. **Ayuda:** botón de menú `data-tab="ayuda"` (último, «❓ ¿Cómo usarlo?») y `<section class="section" id="ayuda">`,
   con los textos del boceto. El saludo de la primera vez se recuerda en `localStorage["neutron.saludo"]`.

## Criterios de la obra (fase 5–6, los revisa Claude)

- `tests/test_tema.py` completo en verde y la suite entera sin fallas.
- Capturas del panel y del modo simple en día y en noche con el revisor de páginas: sin errores de consola,
  texto legible, nada oscuro sobre fondo claro.

## Resumen de la obra (fase 7, 2026-11-04)

| Segmento | Tarea | Quién | Tiempo | Resultado |
|---|---|---|---|---|
| Contrato y prueba | — | Claude | — | `tests/test_tema.py` (9 pruebas) |
| A · estilos del panel | 212 | go/kimi-k3.1-pro | 22 min | A la primera. ~52 tokens en vez de 16: prefirió que la noche quedara idéntica |
| B · modo simple | 213 → 216 → 217 | kimi → gratis → deepseek-v4-pro | 7 min + 2 min | Se cortó en 15 turnos (muchas ediciones chicas); el reintento gratis lo terminó |
| C · selector y ayuda | 214 | go/kimi-k3.1-pro | 12 min | Se cortó por 500 k tokens (plantilla de 106 KB releída cada turno), pero ya estaba completo: lo revisó Claude |

Integrados en orden A → B → C; la suite completa pasa (472). Capturas en día y en noche con el revisor de páginas.

**Lo que enseñó la obra (para C4–C6 de `DISENO_COLABORATIVO.md`):**
1. **No hubo paralelo de verdad:** el trabajador del panel corre una tarea a la vez; los segmentos esperaron en fila.
   C4 debe lanzar hasta 3 a la vez.
2. **Cada segmento debe verificar solo su parte:** la verificación de siempre corre la suite entera, falla por las
   pruebas de los otros segmentos (que aún no llegan) y por eso escaló B al modelo de pago sin necesidad.
3. **Un archivo grande se come el presupuesto:** C releía 106 KB por turno. Partir `plantilla.html` (o dar al
   ejecutor solo el fragmento que le toca) ahorra tokens y turnos.
4. **Cortado no es fallido:** C se abortó con el trabajo hecho y las pruebas en verde. Antes de reintentar,
   correr la prueba del segmento.
5. **El contrato con una prueba por segmento funcionó:** nadie tocó archivos ajenos y los tres encajaron sin conflictos.
