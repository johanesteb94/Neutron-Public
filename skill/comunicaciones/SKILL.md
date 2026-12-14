---
name: comunicaciones
description: Comunicaciones y mercadeo con Neutron - textos, campañas, redes sociales, boletines y correos, prensa y crisis, eventos, calendario de contenidos, temporadas (Navidad, Adviento, grados, matrículas), y medir qué funcionó. Usar cuando pidan «escribe un post», «campaña para…», «comunicado», «boletín», «calendario de publicaciones», «qué publicamos esta semana», «responde a esta crisis», «mejora este texto», «que no suene a IA», «plan de comunicaciones», «para Instagram / LinkedIn / TikTok / YouTube». Dice qué skill especializada leer.
---

# Comunicaciones con Neutron: el router

Una sola skill visible para toda la familia. Las especializadas llevan `disable-model-invocation: true`: se **leen**
desde aquí (`<carpeta de esta skill>/../<nombre>/SKILL.md`) o con `/nombre`. Están en inglés (fuentes con
licencia MIT, ver su NOTICE.md): tú respondes en el idioma de la persona y adaptas el contexto a su país, su
organización y sus plataformas.

## Reglas de la casa (mandan sobre las especializadas)

1. **Primero el mensaje, después el formato.** Antes de escribir: quién lo recibe, qué debe sentir o hacer después,
   y una sola idea por pieza. Si es una historia, `contar-historias` (de Neutron) manda.
2. **Que suene a persona.** Todo texto que sale termina pasando por `humanizer` (quita las marcas de texto hecho por
   IA) y por `copy-editing`. La voz de la organización está en su perfil (`product-marketing`: voz de marca).
3. **Nada inventado.** Cifras, fechas, nombres y citas salen de una fuente que la persona aprueba (para cifras de
   encuestas, la skill `analitica`). Si falta un dato, se pregunta.
4. **Datos personales y menores de edad:** ningún nombre, foto ni testimonio sin autorización. Las respuestas de una
   encuesta no se citan textuales sin anonimizar.
5. **Publicar es de la persona.** Neutron redacta, prepara el calendario y los archivos; publicar, enviar o pautar lo
   aprueba y lo hace la persona.
6. **Temas de fe, crisis o sensibles:** el tono lo decide la organización; se propone, no se impone, y se revisa con
   quien responde por el mensaje.

## Qué especializada leer

| Tarea | Lee |
|---|---|
| Voz de marca, a quién le hablamos, propuesta de valor (la base de las demás) | `product-marketing` |
| Plan de comunicaciones o de mercadeo (objetivos, públicos, canales, presupuesto) | `marketing-plan` |
| Ideas de campaña o de contenido | `marketing-ideas` |
| Estrategia de contenido y temas | `content-strategy` |
| Calendario de publicaciones | `content-calendar` |
| Fechas y temporadas (Navidad, Adviento, Semana Santa, grados, matrículas, inicio de clases) | `seasonal-and-moment-marketing` |
| Redes sociales en general (estrategia, formatos, escucha) | `social` |
| Instagram | `instagram-growth` |
| LinkedIn | `linkedin-post-writer` |
| TikTok (guion) | `tiktok-script` |
| YouTube Shorts | `youtube-shorts` |
| Textos cortos de publicación (captions) | `caption-writer` |
| Textos persuasivos (páginas, piezas, convocatorias) | `copywriting` |
| Revisar y pulir un texto | `copy-editing` y luego `humanizer` |
| Boletines y correos | `emails` |
| Prensa, comunicados, vocería, crisis de reputación | `public-relations` |
| Comentarios difíciles, moderación, crisis en redes | `crisis-and-moderation` |
| Eventos (convocatoria, antes, durante, después) | `events` |
| Entender al público (entrevistas, encuestas) | `customer-research` (y `analitica` para los datos) |
| Por qué la gente decide (sesgos, motivación), con ética | `marketing-psychology` |
| Medir qué funcionó (UTM, eventos, tableros) | `analytics` (y `analitica` para Power BI) |

## Con lo que ya tiene Neutron

- **Videos y animaciones:** el router `video` (historia, dirección de arte, estilos, HTML, control visual) y la voz
  local. No uses guías de video de otras fuentes: las nuestras están medidas.
- **Historias:** `contar-historias`. **Guías y manuales:** `documentar-para-usuarios`. **Diseño de piezas:** `diseno`.
- **Imágenes y música con licencia abierta:** herramientas `imagen_libre` y `audio_libre` (con crédito).
- **Presentaciones:** por ahora `presentaciones` de Neutron (HTML a PDF o video). PowerPoint nativo y editable (PPT
  Master) está pendiente de revisión en el tablero.

## Al delegar a OpenCode

Un encargo de comunicaciones (o `paquete="comunicaciones"`) recibe este router, `product-marketing`, `copywriting`,
`copy-editing`, `humanizer` y `content-calendar`; las demás las lee del router si las necesita.
