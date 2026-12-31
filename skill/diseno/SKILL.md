---
name: diseno
description: Diseño visual e interfaz en Neutron y en los proyectos que construye, para personas que no programan. Usar al crear o rediseñar una página, un panel, un boceto HTML o un componente; al elegir colores, tipografía o espacios; cuando el dueño diga «que se vea lindo», «no está bonito», «mejora el diseño», «hazlo más cute» o «revisa cómo se ve»; y antes de delegar un encargo que toque interfaz. Combina frontend-design (dirección y criterio) con ui-ux-pro-max (datos de estilos, paletas y accesibilidad) bajo las reglas de Neutron.
---

# Diseño en Neutron

Tres skills trabajan juntas; esta es la que manda dentro de Neutron:

| Skill | Para qué | Cómo se usa |
|---|---|---|
| `frontend-design` | La **dirección**: de qué trata, para quién, una idea fuerte, evitar el aspecto «hecho por IA» | Se lee y se sigue su plan en dos pasadas |
| `ui-ux-pro-max` | Los **datos**: estilos, paletas, tipografías, guías de UX y accesibilidad por tipo de producto | `python "$HOME/.claude/skills/ui-ux-pro-max/scripts/search.py" "<qué es>" --design-system` (y `--domain ux`, `--domain color`…). Sin red |
| `densidad-y-profundidad` | Que **quepa en un portátil y no se vea plano**: letra fluida, escalera de superficies, bordes del acento | Al rediseñar un panel o cuando digan «se ve muy grande» o «se ve plano» |
| `diagramas` | **Diagramas claros** (arquitectura, flujo, estados, dependencias) en HTML con SVG: presupuesto de 9 cajas, flechas en ángulo recto, 1-2 acentos | Al pedir «un diagrama», «un esquema», «dibuja la arquitectura»; ejemplo en `plantillas/diagramas/arquitectura-neutron.html` |
| `diseno` (esta) | Las **reglas de Neutron**: quién lo usa, qué no puede cargar, cómo se comprueba | Siempre, encima de las otras |

**Apps de Android:** el diseño Material 3 y Compose está en el router `android` (`mobile-android-design`,
`android-ux`); estas reglas de Neutron (para quién, contraste, textos sencillos) siguen valiendo.

**Esta es la única de la familia en el listado de skills** (2026-12-02, idea de OmniSkill): `frontend-design`,
`ui-ux-pro-max`, `densidad-y-profundidad` y `diagramas` llevan `disable-model-invocation: true`, así que no se cargan solas: léelas
tú en `<carpeta de esta skill>/../<nombre>/SKILL.md` cuando llegues a su paso (o se llaman a mano con `/nombre`).
`densidad-y-profundidad` (2026-12-04) recoge lo que hizo pulido a otro proyecto del dueño y al boceto de densidad de Neutron.

Lo que diga `ui-ux-pro-max` es una **propuesta**, no una orden: su buscador sugiere patrones de *landing page* aunque
se trate de una app, y fuentes de Google que aquí no se cargan. Se toma lo que sirve y se dice qué se descartó.

## 1. Antes de dibujar: el plan (frontend-design, pasada 1)

Escríbelo en el encargo o en la respuesta antes de tocar código:
- **Qué es y para quién**: una frase («panel para que alguien sin conocimientos técnicos vea qué hacen sus agentes»).
- **La tarea principal** de esa pantalla: una sola acción principal visible.
- **Tokens** (pocos, ver §3) y **tipografía** (ver §4).
- **La idea memorable**: un solo elemento con personalidad; lo demás, tranquilo.
- **Revisión** (pasada 2): ¿se parece a un tablero genérico de SaaS (tarjetas iguales, fondo casi negro con un acento
  neón, mayúsculas espaciadas)? Si sí, cámbialo y di por qué. El modelo de Neutron es `borradores/sistema_neutron.html` (aprobado el 2026-12-01).

## 2. Para personas que no programan (reglas que no se negocian)

- **Palabras de todos los días**: «Tu equipo», «Pedir algo», «Lo que falta», no «worktree», «broker», «MCP». La jerga va
  a un «Ver detalles» plegado. Mayúscula solo al inicio de la frase.
- **Una acción principal por pantalla**, con un verbo que diga el resultado («Traer a mi proyecto», no «Ejecutar»).
- **Estados vacíos y errores que guían**: qué pasó, qué hacer, y el botón para hacerlo. Sin culpar ni disculparse de más.
- **Nada irreversible con un clic**: lo que borra, publica o gasta pide confirmación con el detalle (qué, cuánto).
- **Accesibilidad mínima**: contraste 4.5:1 en texto (3:1 en texto grande e iconos), foco de teclado visible, objetivos
  táctiles de 40 px o más, `prefers-reduced-motion` respetado, nada que dependa solo del color.
- **Se ve bien en 375, 768 y 1440 px de ancho**, sin desplazamiento horizontal.

## 3. Tokens: pocos y con nombre

El panel llegó a tener 146 colores, 22 tamaños de letra y 17 radios: por eso se veía desordenado. Una pantalla usa **solo**:

```
--fondo --superficie --superficie-2 --texto --texto-suave --borde
--acento --sobre-acento --ok --aviso --error --foco
```

más una escala de espacios (`4 8 12 16 24 32 48`), **dos** radios (pequeño para controles, grande para paneles) y
**una** sombra. Día y noche con los mismos nombres: `:root[data-tema="claro"|"oscuro"]` y
`@media (prefers-color-scheme: …)` para `data-tema="auto"`, como el panel. Comprueba el contraste de cada par
texto/fondo en los dos temas antes de entregar.

Valores aprobados (2026-12-01). Noche: fondo `#13151a`, superficie `#1c2028`, acento `#f08a4b`. Día: fondo `#f6f4ef`,
superficie `#ffffff`, acento brasa `#b4471b`. Letra en seis tamaños (13 etiqueta · 14 apoyo · 16 texto · 20 sección ·
28 título · 36 cifra), botones en tres (principal, normal, peligro), una sola etiqueta de estado con su palabra,
iconos SVG de un trazo y el **riel** de cuatro paradas para decir dónde va un trabajo. `tests/test_sistema_visual.py`
falla si una página trae colores fuera de estos, un título o botón empieza con emoji o un botón queda sin nombre.

## 4. Lo que una página de Neutron no carga

- **Sin CDN ni Google Fonts**: Neutron funciona sin internet y el panel tiene CSP. Fuentes del sistema:
  `font-family: "Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif` (y una monoespaciada del sistema para
  código: `"Cascadia Mono", Consolas, monospace`). Si hace falta una fuente propia, va en el proyecto, con su licencia.
- **Sin dependencias nuevas** (frameworks, librerías de animación) sin aprobación del dueño: HTML, CSS y JS propios.
  Animación con CSS o canvas 2D, como el personaje de un proyecto.
- **Iconos de controles en SVG en línea** (un trazo, mismo grosor). Los emojis valen como personalidad en textos y
  personajes (el directorio de agentes, la oficinita), no como el único rótulo de un botón.
- **Nada de datos reales en bocetos**: textos y números de ejemplo verosímiles, rotulados como ejemplo. Y nada
  inventado que parezca real en lo que se entrega: ni testimonios, ni logos de clientes, ni «300 % más rápido».

## 5. Cómo se comprueba (no basta con que compile)

1. Abrir la página y **mirarla**: herramienta MCP `revisar_pagina` (día, noche y celular), o el navegador.
2. Revisar contra §2 y §3: contraste en los dos temas, foco, 375 px, una acción principal, textos sin jerga.
3. Si es un cambio grande de aspecto, una crítica de un asesor web (`asesor_web`, Gemini o ChatGPT) con la descripción
   y lo que se quiere lograr: es una opinión, se valida.
4. Antes/después: decir qué cambió y por qué, en una frase por cambio.

## 6. Dónde se toca en Neutron

- **Panel**: estructura en `puente/panel/plantilla.html`, colores en `puente/panel/estilos.html` y la capa del sistema en `scripts/armar_panel.py`; `index.html` se genera con
  `scripts/armar_panel.py` (no editarlo a mano).
- **Bocetos**: `borradores/<nombre>.html`, autocontenidos, para que el dueño los apruebe antes de integrarlos.
- **Al delegar** (skill `preparar-encargo`): el encargo nombra esta skill, copia los tokens que se usan y pone como
  criterio verificable al menos el contraste y el ancho de 375 px.

## 7. Criterio visual medible

**Antes de diseñar**, lee [criterio-visual.md](criterio-visual.md) y aplica sus reglas concretas de composición, tipografía, espaciado, movimiento y formato. **Al revisar**, puntúa sus 10 criterios de 0 a 4 con evidencia renderizada y recorre su lista de 14 comprobaciones; corrige y vuelve a puntuar lo que no alcance el umbral de entrega. La atribución de las fuentes está en [NOTICE.md](NOTICE.md).
