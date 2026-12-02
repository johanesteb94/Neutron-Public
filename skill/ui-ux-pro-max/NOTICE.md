# Origen de esta skill

Copia de **ui-ux-pro-max** (https://github.com/nextlevelbuilder/ui-ux-pro-max-skill, commit 902bf61, licencia MIT: ver LICENSE).
Se trae para que Claude Code, OpenCode y las tareas de Neutron la usen desde `~/.claude/skills/ui-ux-pro-max`.

Cambios de Neutron (2026-11-15):
- En SKILL.md, la ruta de plugin `${CLAUDE_PLUGIN_ROOT}/.claude/skills/ui-ux-pro-max` pasa a `$HOME/.claude/skills/ui-ux-pro-max`
  (funciona en bash y en PowerShell; OpenCode lee la misma carpeta).
- Solo la skill central: sin las otras seis del repositorio ni sus pruebas.

Revisado antes de traerla: los scripts usan solo la biblioteca estándar, no abren red ni procesos y solo escriben con
`--persist` o `--preview` (en `design-system/` o en `--output-dir`). Las vistas previas que genera cargan Google
Fonts: en Neutron se usan fuentes del sistema (ver skill diseno).

- 2026-12-02: `disable-model-invocation: true` en la cabecera de SKILL.md (se lee desde la skill `diseno`, no se carga sola).
