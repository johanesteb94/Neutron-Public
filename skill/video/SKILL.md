---
name: video
description: Videos, animaciones, GIF y presentaciones hechas POR CÓDIGO, en local (sobre todo para presentar los programas y apps que construye Neutron). Usar cuando pidan «un video de mi programa», «cuenta la historia de…», «haz una animación», «un GIF», «un loop», «presenta el logo», «dale un estilo», «que se vea como…», «se ve genérico», «parece PowerPoint», «se sale de la pantalla» o «revisa el video». Dice qué skill especializada leer y en qué orden (historia, dirección de arte, estilo, HTML, control visual).
---

# Video por código: el router

Seis skills especializadas hacen el trabajo; esta solo dice cuál leer. Para no ocupar el listado de skills en cada
conversación, las especializadas llevan `disable-model-invocation: true`: no se cargan solas, se **leen** desde aquí
(o se llaman a mano con `/nombre`).

Están en carpetas hermanas de esta: `<carpeta de esta skill>/../<nombre>/SKILL.md`. Si una especializada cita rutas
relativas a su carpeta, resuélvelas desde la suya, no desde esta.

## El orden (cada paso, solo cuando se llega a él)

| Paso | Skill | Para qué | Cuándo se salta |
|---|---|---|---|
| 1 | `contar-historias` | La historia del programa: quién, dolor, giro, después, lema; guion por momentos | Si no presenta un programa (un logo, un loop decorativo) |
| 2 | `direccion-de-arte` | Concepto, plan plano por plano, composición | Nunca en un video nuevo |
| 3 | `estilos-visuales` | UN estilo con sus tokens del kit `plantillas/estilos` | Si el proyecto ya tiene estilo propio (igual se lee la parte «estilo propio») |
| 4 | `video-por-codigo` | El HTML con el contrato (`neutronSeek`), HVE, voz, música y cómo sacarlo (video, GIF, foto) | Nunca |
| 4b | `cine-3d` | En vez del HTML: calidad de cine en 3D, con volumen, luz real y acabado de película | Si es un explicador, trae muchos datos o texto, o el equipo no tiene tarjeta de video |
| 5 | `control-visual` | Revisar antes de renderizar y después: límites, cortes, contraste, aspecto de diapositiva | Nunca |

## Atajos

- «Se ve genérico / parece PowerPoint / dale estilo» → `direccion-de-arte` y luego `estilos-visuales`.
- «Se sale de la pantalla / se ve cortado / revisa el video» → solo `control-visual`.
- «Hazlo en estilo X» o «que se vea como…» → `estilos-visuales` (y su ficha en `estilos/<estilo>.md`).
- «Cuenta la historia de mi app / que no parezca un tutorial» → empieza por `contar-historias`.
- «Alta calidad / de cine / 3D / que no se vea plano / como el de Navidad» → `cine-3d` (y la ficha `talla-madera`).

## Al delegar a OpenCode

No hace falta copiar nada: un encargo de video (o `paquete="video"` en encolar_tarea / opencode_ejecutar) recibe el
**paquete video** completo en `.neutron/skills/`: este router, sus seis especializadas y `diseno`, nada más.
