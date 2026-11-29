# Contrato — obra «Ayuda y revisor» (prueba de C4: segmentos a la vez)

Segunda obra de Neutron (`DISENO_COLABORATIVO.md`). Escrito por Claude el 2026-11-04. Los tres segmentos
corren **al mismo tiempo**: por eso cada uno solo edita sus archivos y prueba solo lo suyo.

| Segmento | Archivos propios | Su prueba (`VERIFICACIÓN:`) |
|---|---|---|
| **A · ayuda del modo simple** | `puente/panel/simple.html` | `pytest -q tests/test_obra_ayuda.py -k simple` y `tests/test_tema.py -k simple` |
| **B · revisor en celular** | `puente/revisor_web.py`, `scripts/revisar_pagina.py`, `tests/test_revisor_web.py` | `pytest -q tests/test_revisor_web.py` |
| **C · plantilla de obra** | `obras/PLANTILLA_CONTRATO.md`, `obras/README.md` | `pytest -q tests/test_obra_ayuda.py -k plantilla` |
| Contrato (Claude) | este archivo, `tests/test_obra_ayuda.py` | — |

Nadie toca `puente/panel/index.html`, `plantilla.html`, `borradores/` ni archivos de otro segmento.

## Interfaz común

- **A:** un botón `id="ayudaSimple"` («❓ Ayuda») en la barra de arriba de `simple.html` abre un panel con los
  tres pasos del modo simple (**Crear**, **Construyendo**, **Probar**), en palabras de alguien que no programa,
  y un enlace al panel completo (`/#ayuda`) para saber más. Solo colores con `var(--…)` (contrato de `obras/modo-dia`).
- **B:** `revisar(html, salida, tiempo_max_s=30, esquema=None, movil=False)`: con `movil=True` la ventana es de
  390×844, con `is_mobile` y `has_touch`, y la captura lleva `-movil` en el nombre (después de `-dia`/`-noche` si
  hay esquema). `scripts/revisar_pagina.py --movil`. Nada más del revisor cambia.
- **C:** `obras/PLANTILLA_CONTRATO.md` es la plantilla para empezar una obra: secciones **Segmentos**,
  **Interfaz común**, **Criterios** y **Resumen de la obra**, con la columna de `VERIFICACIÓN:` y las reglas
  (un dueño por archivo, interfaces primero, integración en orden). `obras/README.md` explica en lenguaje
  sencillo qué es una obra y cómo se pide, y enlaza las dos obras hechas.

## Resumen de la obra (2026-11-04)

| Segmento | Tarea | Arrancó | Trabajo | Su verificación |
|---|---|---|---|---|
| A · ayuda del modo simple | 218 | 13:57:32 | 129 s | 2,0 s |
| B · revisor en celular | 219 | 13:57:34 | 289 s | 38 s (Edge) |
| C · plantilla de obra | 220 | 13:57:38 | 149 s | 1,5 s |

Los tres con go/kimi-k3.1-pro, **a la vez** (C4), todos a la primera y sin pasar a pago. De encolar a tener los tres
listos: **unos 5,5 minutos**. La obra modo día (en fila, con la suite entera de verificación) tomó más de una hora.
Integrados en orden C → B → A; la suite completa pasa (485). Revisado en celular de día y en escritorio de noche.

**Lo que queda:** cuando el MCP se reinicie, encolar con `encolar_tarea(..., obra="…")` en lugar de un script;
la verificación de dev al integrar sigue siendo la suite entera (está bien: ahí sí se prueba todo junto).
