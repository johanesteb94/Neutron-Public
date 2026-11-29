# Skill `ias-web` para Claude

Le enseña a Claude a consultar otras IAs por su versión web (ChatGPT, DeepSeek,
cualquier Open WebUI, y a aprender otras) como segunda opinión gratuita: ideas,
críticas, borradores y prototipos, sin gastar tokens y sin mandar datos sensibles.

## Requisitos

- Claude con navegador: la app de escritorio de Claude (navegador integrado) o
  Claude in Chrome.
- Haber iniciado sesión tú mismo en cada IA web que quieras usar, en ese navegador.
  Claude no escribe contraseñas ni resuelve CAPTCHAs.

## Instalar

1. Copia esta carpeta `ias-web` en `%USERPROFILE%\.claude\skills\` (Windows) o
   `~/.claude/skills/` (Mac/Linux).
2. Opcional: copia `mis-plataformas.ejemplo.md` como `mis-plataformas.md` y
   complétalo con tus plataformas y preferencias.
3. Abre una sesión nueva de Claude Code y pídele, por ejemplo:
   «pregúntale a DeepSeek y a ChatGPT qué opinan de este plan».

## Archivos

- `SKILL.md` — cuándo y cómo consultar, cómo validar lo que devuelven, cuidados.
- `plataformas.md` — detalles probados de cada interfaz (se actualiza con fecha).
- `mis-plataformas.ejemplo.md` — plantilla de tu archivo personal.

Hecha con Claude, octubre de 2026. Compártela libremente.
