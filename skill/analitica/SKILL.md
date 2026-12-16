---
name: analitica
description: Centro de analítica con Neutron - volver encuestas, formularios, actas e informes dispersos en datos confiables para decidir (y para Power BI), en local y sin mandar datos personales a la nube. Usar cuando pidan «analiza esta encuesta», «clasifica las respuestas abiertas», «qué dicen los comentarios», «arma los datos para Power BI», «anonimiza», «pondera», «cuánto pesa cada sede», «es confiable esta cifra», «informe para el comité o la directiva»; y antes de sacar cualquier cifra de una encuesta o de documentos.
---

# Centro de analítica con Neutron

Objetivo: información que se pueda **defender ante un comité**. Cada cifra con su fórmula y su fuente, cada
clasificación con evidencia y una muestra revisada por personas, y cada conclusión con sus límites. Sirve para
cualquier organización. Diseño y por qué: `DISENO_ANALITICA.md` (tablero #175).

## Reglas que no se negocian

1. **Las cifras las calcula código** (DuckDB, Python). Tú no sumas, no promedias y no completas números de cabeza; un
   modelo nunca escribe una cifra.
2. **Las cifras salen del archivo de origen** (CSV o Excel exportado de la encuesta). Nunca de un PDF ni de un OCR:
   medido, las tablas se aplanan y el OCR separa los números de su fila. El PDF y el OCR (`leer_documento`) sirven
   para el TEXTO de actas e informes.
3. **El modelo local solo codifica texto**, con un libro de códigos definido ANTES (con «otro» y «ambiguo») y una
   cita. La cita ayuda a auditar pero no valida la etiqueta: eso lo hace la **muestra revisada por dos personas**
   (kappa ≥ 0,75 y F1 ≥ 0,80 en las categorías críticas). Sin esa muestra, las categorías son una propuesta.
4. **Privacidad:** el proyecto de analítica se registra `solo_local`. Anonimizar antes de codificar; los seudónimos
   viven en la bóveda de Neutron, fuera del proyecto. Seudonimizar no es anonimizar (en Colombia, Ley 1581): los datos
   no salen de la máquina ni se publican. La herramienta responde con cifras y rutas, nunca con respuestas de personas.
5. **«No aplica» ≠ «no responde»**, y ninguno se promedia: se cuentan aparte.
6. **Ponderar** contra la población real (sede, programa, jornada…): quien responde no es igual a quien existe.
7. **Deriva:** cada periodo se vuelve a medir con su muestra; si cambia el libro, sube la versión.

## El flujo (herramienta MCP `analitica`, o `neutron-mcp.exe analitica accion=…`)

| Paso | Acción | Qué entra | Qué sale |
|---|---|---|---|
| 1 | `cargar` | CSV/Excel de origen, `fuente`, `periodo` | Filas con procedencia (archivo, fila, sha256) y diccionario: tipo y rol de cada columna. Revisa los roles |
| 2 | `anonimizar` | `fuente`, `nombres` (.txt opcional) | Correos, celulares, cédulas, códigos y nombres → seudónimos; una muestra de posibles escapes para revisar |
| 3 | `codificar` | `fuente`, `columna` abierta, `libro` (.yaml), `modelo`, `tope` | Cada respuesta con su categoría y cita (modelo LOCAL, sin «pensar»; bonsai-2:4b por omisión, ~1 s por respuesta) |
| 4 | `muestra` | `fuente`, `columna`, `n` | CSV a ciegas para dos personas |
| 5 | `revision` | `muestra`, `archivo` (el CSV llenado), `libro` | Kappa entre personas, F1 del modelo por categoría, informe en palabras |
| 6 | `ponderar` | `fuente`, `estratos`, `archivo` (población con columna `total`) | Peso de cada fila (cuántas personas representa) |
| 7 | `validar` | `fuente`; `archivo` (población, opcional), `estratos` | Versión e informe con los hallazgos por revisión; la fuente queda «validada» |
| 8 | `revisar` | `fuente`, `nota` (la revisión escrita de la IA) | Fuente «revisada», con quién revisó y su nota |
| 9 | `aprobar` | `fuente`, `excluir` (filas separadas por coma); lo decide la persona en el panel, pestaña «Por aprobar» | Fuente «verificada» con quién aprobó; las filas excluidas quedan marcadas |
| 10 | `relacionar` | `fuente`, `pregunta` = depende\|juntas\|grupos\|cuanto\|tema, `x`, `y`, `tema` | Prueba, efecto en palabras, avisos y conteo de n; `aun_asi=True` solo si la persona acepta usar datos sin verificar |
| 11 | `resumen` | `fuente`, `columna` | Media simple y ponderada, no aplica y no responde aparte, distribución |
| 12 | `exportar` | `fuente` | Modelo estrella (hechos y dimensiones) en Parquet, CSV y **SQLite**, con `diccionario.md` y `calidad.md` |

Validar antes de analizar: la fuente pasa cargada → validada → revisada → verificada. Revisa una IA (por escrito), aprueba la persona en el panel o en SU terminal; nunca la misma. `relacionar` responde 5 preguntas (depende, juntas, grupos, cuanto, tema) con la prueba, el efecto en palabras y los avisos; las cifras salen de código, nunca de un modelo.

Para Power BI: abrir la carpeta `.analitica/powerbi/<fuente>/` (Parquet o `analitica.sqlite`). Las páginas las arman
las herramientas de Power BI de Neutron cuando estén integradas (#174). Antes de mostrar un tablero, **lee
`calidad.md` con quien decide**: allí están los límites.

## Desde la terminal: `neutron analitica` (para analistas)

Las mismas acciones, con las mismas reglas (llaman a la misma función que el MCP), más cómodas: la carpeta actual es
el proyecto, la fuente se deduce si hay una sola y `--json` sale en `estado` y `resumen`.

```
neutron-mcp.exe analitica cargar encuesta.csv --periodo 2026-1
neutron-mcp.exe analitica anonimizar
neutron-mcp.exe analitica validar --poblacion poblacion.csv --estratos sede,jornada
neutron-mcp.exe analitica revisar --nota @revision.md        # la escribe una IA
neutron-mcp.exe analitica aprobar                            # la decide la persona, en su consola
neutron-mcp.exe analitica relacionar grupos --x sede --y p3
neutron-mcp.exe analitica resumen p1_claridad --json
neutron-mcp.exe analitica exportar
neutron-mcp.exe analitica estado --json
```

**Tú (una IA) nunca corres `aprobar`.** Solo funciona en una terminal interactiva con una persona en el teclado, se
niega si quien llama se declaró una IA (`--como codex`) o corre dentro de una tarea, y pide escribir el nombre de la
fuente. Cuando la fuente esté «revisada», dile a la persona que corra `neutron-mcp.exe analitica aprobar` en su
terminal o que apruebe en el panel. La forma de siempre (`analitica accion=… clave=valor`) sigue funcionando.

## El libro de códigos

YAML versionado con git (ejemplo: `plantillas/analitica/ejemplo/libro_que_mejorar.yaml`): `nombre`, `version`,
`pregunta`, y por categoría `id`, `nombre`, `definicion`, `incluye`, `excluye` y `ejemplos` (los casos borde). Si no
existe todavía, propón categorías leyendo una muestra pequeña con la persona y que ELLA las apruebe; no las inventes
en silencio.

## Probar sin datos reales

`plantillas/analitica/ejemplo/` trae una encuesta sintética de 603 respuestas con datos personales falsos, sesgo de no
respuesta y su población. `scripts\analitica_demo.py` corre todo el flujo con el modelo local y mide el acierto
(medido 2026-12-13: 200 respuestas en 201 s, kappa 0,88, modelo 200/200). Los datos sintéticos son fáciles: con
respuestas reales el acierto será menor, y por eso existe la revisión.

## Hojas de cálculo e informes financieros

Especializadas (de anthropics/financial-services, Apache 2.0; se leen desde aquí, no se cargan solas):
`clean-data-xls` (limpiar una hoja antes de analizarla), `audit-xls` (revisar fórmulas, referencias rotas y
cifras que no cuadran en un Excel) y `variance-commentary` (explicar en palabras por qué una cifra cambió contra el
presupuesto o el periodo anterior, p. ej. un EBITDA). La regla 1 sigue: las cifras las calcula código o el propio
Excel; la IA explica y revisa.

## Documentos dispersos (actas, informes)

`leer_documento` / `clasificar_documentos` sacan el TEXTO y el tipo de documento. Un informe trae conclusiones con
sesgo: regístralas como «lo que dice el documento X», no como dato observado.
