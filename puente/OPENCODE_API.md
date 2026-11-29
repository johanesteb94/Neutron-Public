# API real de `opencode serve` (OpenCode 1.19.3)

> **OpenCode 2 (2.1.4, la app de escritorio) cambió la API** y es la única con la que responden los
> modelos gratis. Neutron habla las dos (`opencode.api_v2()`). Lo de la 2, comprobado el 2026-10-24
> (spec completa en `OPENCODE2_openapi.json`; misma autenticación Basic):
> - `POST /api/session` `{title, model:{id, providerID}, location:{directory}, permissions:[{action,
>   resource, effect: allow|deny|ask}]}` → `{data:{id}}`. Solo lectura: `deny` a `write, edit, patch,
>   bash, shell` (la consola se llama `shell`).
> - `POST /api/session/{id}/prompt` `{text}`; `POST /api/session/{id}/interrupt` para abortar.
> - `GET /api/session/active` → `{data:{<id>:{type:"running"}}}`: ocupada mientras esté ahí.
> - `GET /api/session/{id}/message` → `{data:[...]}` **del más nuevo al más viejo**; tipos `user {text}`,
>   `assistant {content:[reasoning|text|tool], tokens:{input, output, cache:{read}}, cost, error, finish}`
>   e `idle {outcome}`. Herramienta: `{type:"tool", id, name, state:{status, input:{path|command}}}`.
> - `GET /api/session/{id}/permission` y `POST .../permission/{requestID}/reply` `{decision: once|always|reject}`.

Comprobado ejecutando contra el servidor el 2026-10-21, no copiado de la
documentación. La especificación completa sale de `GET /doc` (OpenAPI 3.1, ~480 KB).

## Arranque y autenticación

- `.\scripts\opencode-serve.ps1` → `opencode serve --port 4096 --hostname 127.0.0.1`
  con `OPENCODE_SERVER_PASSWORD` y `OPENCODE_CONFIG` cargados del `.env` del repo.
- **HTTP Basic** con usuario `opencode` y la contraseña del `.env`.
  Sin credenciales responde 401; con usuario vacío, también 401.

## Directorio de trabajo por sesión

**Todos los endpoints aceptan `?directory=<ruta>`**. La sesión queda atada a ese
directorio (`POST /session` devuelve `directory`). Esto responde la pregunta
abierta de la Fase 2: **basta un solo servidor para todos los worktrees**; no
hace falta una instancia por puerto. Hay que pasar el mismo `directory` en
todas las llamadas de esa sesión.

## Flujo que usará `opencode_ejecutar`

| Paso | Llamada | Notas |
|---|---|---|
| Crear sesión | `POST /session?directory=…` body `{"title": "…"}` | Devuelve `id` (`ses_…`) |
| Enviar especificación (síncrono) | `POST /session/{id}/message?directory=…` | Bloquea hasta terminar. Devuelve `{info, parts}` |
| Enviar (asíncrono) | `POST /session/{id}/prompt_async?directory=…` | Mismo body; seguir con `/event` |
| Estado | `GET /session/status?directory=…` | `{}` cuando no hay nada corriendo |
| Eventos | `GET /event?directory=…` (SSE) | Para esperar el fin sin bloquear |
| Abortar | `POST /session/{id}/abort?directory=…` | Para el tiempo máximo |
| Mensajes | `GET /session/{id}/message?directory=…` | Historial completo |
| Borrar | `DELETE /session/{id}?directory=…` | Limpieza al terminar |

Body del mensaje:

```json
{
  "model": {"providerID": "nvidia", "modelID": "z-ai/glm-5.3"},
  "parts": [{"type": "text", "text": "<especificación>"}]
}
```

Otros campos aceptados: `agent`, `system`, `tools` (mapa nombre → bool),
`format`, `noReply`, `variant`, `messageID`.

## Lo que devuelve y lo que no

- `info.tokens` y `info.cost` vienen **solo del último paso**, no de toda la
  tarea (en la prueba: 36 tokens de salida para una tarea que escribió dos
  archivos). Para medir el costo real hay que sumar los mensajes de la sesión.
- `info.finish` = `"stop"` al terminar bien.
- **`GET /session/{id}/diff` devolvió `[]` aunque la sesión cambió archivos.**
  El puente obtiene los cambios con `git diff` en el worktree, como ya preveía
  el plan; no depende de este endpoint.

## Existe pero aún no se usa

- `/api/session/...` (API v2): `prompt`, `wait`, `interrupt`, `event` por
  sesión, solicitudes de permiso y preguntas. Es una alternativa más nueva; se
  evalúa en la Fase 2 si el flujo v1 se queda corto.
- `POST /session/{id}/permissions/{permissionID}`: responder pedidos de
  permiso, útil cuando en la Fase 2 se configuren permisos en `"ask"`.
