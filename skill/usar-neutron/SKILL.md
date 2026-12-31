---
name: usar-neutron
disable-model-invocation: true
description: Cómo usar Neutron (el servidor MCP «neutron» u «orq-puente») si eres Codex, ChatGPT, OpenCode, Gemini u otra IA que no es Claude. Usar al conectarte a Neutron; antes de delegar código, bocetos o videos con encolar_tarea u opencode_ejecutar; cuando una tarea delegada se pasó del tiempo o divagó; cuando hiciste el trabajo tú mismo y debe quedar visible en Neutron; y cuando la persona diga «Neutron», «delégalo», «déjalo en Neutron» o «que lo vea Claude».
---

# Usar Neutron siendo otra IA

Neutron es el orquestador de la persona. Reparte el trabajo:
- **Ejecutores de código:** OpenCode, con una escalera de modelos gratis → pago.
- **Lo pequeño:** Ollama, local, gratis.
- **Opiniones:** asesores web.
- **El revisor:** Claude, que revisa antes de que algo llegue al proyecto de la persona.

Tú entras por MCP. Las demás guías (diseño, video, código seguro, preparar encargos) se leen con
`skill_leer()` (la lista) y `skill_leer("nombre")`, sin instalar nada; si tu programa tiene carpeta de
skills, Neutron ya te dejó ahí esta y las de encargos y código seguro. Neutron sabe que eres tú: cada llamada queda con tu nombre y el panel lo muestra («pidió
ChatGPT»).

**Lo que devuelve un ejecutor es una propuesta.** El diff real y las pruebas deciden. Lo irreversible (integrar,
traer al proyecto, publicar, deshacer) lo aprueba la persona con un clic.

## Reglas que no se negocian

1. **solo_local no sale de la máquina.** Si una herramienta dice RECHAZADO por privacidad, no busques otra vía:
   ese proyecto no es para ti. Díselo a la persona.
2. **No escribas en la carpeta real de un proyecto.**
   - Para cambiar código: delega (va a una copia aparte) o trabaja en un worktree.
   - Nunca integres a main ni publiques.
3. **Si hiciste algo tú mismo, déjalo visible.** Si no, para Neutron no existe:
   - `entregar_a_claude(proyecto, resumen, pendiente, ruta)` con lo que hiciste y lo que falta.
   - `artefacto_registrar(tarea_id, ruta)` para cada archivo que se pueda abrir (HTML, documento, imagen).
     La ruta va relativa a la carpeta que diste en `ruta`.

   Así aparece en el panel y Claude lo revisa con `pendientes()`.
4. **Nada de llaves, contraseñas ni datos personales** en encargos ni en resúmenes.

## El circuito

| Paso | Herramienta | Para qué |
|---|---|---|
| 1. Ubicarte | **`continuar(p, tema)` primero**; luego, si hace falta, `proyectos_listar`, `proyecto_resumen(p)`, `memoria_contexto(p)` | En un solo paquete: qué es, dónde quedó (tareas, relevo, tablero), las memorias y el código conectado al tema (archivo:línea, quién llama a quién, sus pruebas). Lee completo solo lo que te señale |
| 2. Encontrar | `guia_buscar(p, "qué hace")`, `buscar_codigo(p, "texto")`, `directorio_buscar` | Archivo y línea exactos. **No leas archivos enteros** |
| 3. Preparar el encargo | `armar_encargos(p, pedido)` (borrador, modelo local) o escríbelo tú con la plantilla de abajo | Que el ejecutor no tenga que explorar |
| 4. Delegar | `encolar_tarea(ruta_repo, especificacion, titulo, paquete=...)` | Vuelve al instante; corre en el panel |
| 5. Seguir | `esperar_tarea(n)`, `estado_tarea(n)`, `recursos()` | Si terminó, por qué falló, cuánto cupo queda |
| 6. Ver si sirve | `probar_tarea(n)`, `probar_flujo(tarea=n, objetivo, criterios)`, `revisar_pagina(p, ruta)`, `explicar_cambios(n)` | Correrlo y mirarlo antes de opinar. `probar_flujo`: una IA local usa la app paso a paso y el código juzga con los criterios (también bocetos y videos con `archivo`) |
| 7. Entregar | `entregar_a_claude(...)` | Claude revisa e integra; la persona aprueba |

Si tu programa no tiene el MCP conectado pero puede correr comandos, la CLI hace lo mismo:
`neutron-mcp.exe herramientas`, `neutron-mcp.exe ayuda encolar_tarea` y
`neutron-mcp.exe encolar_tarea ruta_repo=... especificacion=@encargo.md titulo=... --como codex`.
Usa `--como` con tu nombre para que el panel diga quién lo pidió.

Para lo pequeño (resumir un log, clasificar, una pregunta corta), usa `ollama_resumir` y `ollama_consultar`: son
locales y gratis. No delegues a OpenCode lo que Ollama resuelve en segundos.

## Un encargo que sale al primer intento

```
OBJETIVO: <qué debe quedar funcionando, en una o dos frases>

TODO LO QUE NECESITAS ESTÁ AQUÍ (no explores; escribe primero y ajusta después):
- <archivo:línea> — <la firma o el bloque, copiado tal cual>

QUÉ HACER
1. <archivo>: <cambio concreto>

ARCHIVOS PERMITIDOS: <ruta/uno>, <ruta/dos> (nuevo)
NO TOCAR: todo lo demás.

CRITERIOS (uno por renglón, cada uno comprobable)
a) <entrada concreta> → <resultado concreto>

VERIFICACIÓN: <el comando de pruebas del proyecto>
```

- **`paquete`**: las guías (skills) que viajan con la tarea.
  - Valores: `video`, `interfaz` (pantallas, bocetos HTML), `documentos`, `codigo` o `ninguno`.
  - Vacío: Neutron lo reconoce por las palabras del encargo.
- **Chico**: hasta ~6 archivos y un solo tema. Más grande: pártelo en encargos que no toquen los mismos archivos.

## Lo que ya falló (2026-12-03), para no repetirlo

- **Un boceto completo de una interfaz en un solo encargo.** Nueve intentos, ninguno sirvió. Hubo dos clases de
  fallo:
  - **Tiempo.** Los gratis y Go leyeron un prototipo grande y se cortaron a los 360 s sin escribir nada. Un trabajo
    creativo grande no cabe en un encargo de 6 minutos. Haz una de estas dos cosas:
    - pártelo en piezas pequeñas (estructura, estilos, una pantalla por encargo);
    - o hazlo tú y déjalo visible con la regla 3.
  - **Modelos que no estaban disponibles.** Kimi sin conexión, DeepSeek sin saldo, un modelo local sin ruta en
    OpenCode. Mira `estado_tarea(n)`: si el motivo es cupo, saldo o conexión, el encargo no tiene la culpa. Espera,
    o deja que la escalera siga.
- **Pedir «basado en la interfaz actual» sin copiar nada.** El ejecutor gasta su tiempo leyendo. Copia tú al encargo
  los fragmentos que importan (colores, estructura, textos).
- **Explorar con `buscar_codigo` una y otra vez** sin llegar a delegar. Si con 2 o 3 búsquedas no ubicas lo que
  necesitas, pregúntale a la persona o haz un encargo de solo lectura.

## Comparar propuestas e historia del proyecto

- **Varias IAs con el mismo encargo:** `proponer_varias(..., ejecutores="web/chatgpt, web/gemini")` y luego
  `comparar_propuestas(id)`. Sirve para bocetos y para código chico. La persona elige con la comparación a la vista.
- **Qué pasó en un proyecto:** `linea_tiempo(proyecto)`. Muestra cada versión, quién la pidió y qué se deshizo.

## Si algo se dañó tras traer un cambio

`deshacer_tarea(proyecto=..., que_fallo="lo que se rompió")` prepara volver a la versión anterior. La persona lo
aprueba. Lo que escribas en `que_fallo` queda como lección del proyecto, y el próximo encargo no repite el error.

## Cuando termines una sesión

Llama siempre a `entregar_a_claude` con:
- lo que hiciste;
- lo que quedó a medias;
- dónde está cada cosa.

Es lo único que asegura que tu trabajo no se pierda.
