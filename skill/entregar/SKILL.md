---
name: entregar
description: Cerrar un trabajo con algo que la persona pueda abrir y usar, y llevarlo a producción sin sustos. Usar al terminar una tarea, un proyecto, un video o un documento; cuando digan «ya está?», «entrégamelo», «pásalo a producción», «publícalo», «sácale el instalador», «llévalo a mi proyecto» o «quiero usarlo ya»; y antes de decir que algo quedó listo. Dice qué se entrega (dónde quedó, cómo abrirlo, cómo volver atrás), cómo se comprueba y qué pasos son de la persona (traer, publicar). Usa las herramientas MCP de Neutron veredicto, llevar_dev_al_proyecto, produccion_estado, preparar_migracion, artefactos_listar y listo_para_viajar.
---

# Entregar: que termine en algo que se pueda abrir

Un trabajo no está terminado cuando el código compila: está terminado cuando la persona **sabe dónde quedó, lo abre,
le sirve y sabe cómo volver atrás**. Quien no programa no va a buscar en `worktrees\` ni en una rama.

## 1. Antes de decir «listo»

- **Funciona donde lo va a usar**: lo abriste tú como lo abriría ella (la página, la app, el video, el documento).
  Las pruebas en verde no bastan (skill recuperar-proyecto, paso 5).
- **Una sola voz**: `veredicto(tarea=n)` o `veredicto(proyecto=p)` junta impacto, contrato, dependencias, secretos,
  la prueba de seguridad y las pruebas. «No lo traigas» se explica en palabras sencillas y **no** se trae; «Revisa esto
  antes» se le cuenta.
- **Que funcione el flujo principal**: `probar_flujo(tarea=n, objetivo, criterios)` antes de decir que quedó listo (y `probar_flujo(tarea=n, archivo=…)` para un boceto o un video). «Pasó» lo decide el código con los criterios; guarda la receta para repetirla en el próximo cambio.
- **Seguridad, si es una app para otras personas**: `prueba_seguridad(tarea=n)` ANTES de entregar una web o un
  servicio. Levanta una copia, le manda datos de prueba y DEMUESTRA fallas de software (inyección, XSS, archivos que se
  filtran). Lo demostrado grave bloquea el veredicto; se arregla con un encargo que lo tenga como criterio (reusa la
  skill `recuperar-proyecto`). No reemplaza una revisión profesional; díselo así a la persona.
- **Lo que se puede abrir**: `artefactos_listar(n)` dice qué dejó la tarea (HTML, app con ventana, documento,
  informe) con su hash y cómo probarlo.

## 2. Los tres pasos, y de quién es cada uno

| Paso | Qué hace | Quién |
|---|---|---|
| **Sirve** (integrar) | la tarea pasa a la zona de pruebas `neutron/dev` | Claude, tras revisar el diff |
| **Traer a mi proyecto** | `llevar_dev_al_proyecto(p)`: copia a la carpeta real con commit; se niega con «No lo traigas» | se le propone; con `aun_asi=True` solo si ella lo decidió tras leer el veredicto |
| **Publicar** | a producción o el instalador | **siempre la persona**: `preparar_migracion(p)` deja en *Por aprobar* la vista previa y su clic publica |

`produccion_estado(p)` dice qué hay en dev sin traer, qué cambió desde la última versión y qué versiones hay.
Publicar en carpeta hace respaldo, reinicia, comprueba la salud y **vuelve atrás solo si falla**; «Deshacer la última»
(Proyectos) restaura el respaldo. Un proyecto instalable se compila con su botón y deja el `.exe` o `.zip`.

## 3. El mensaje de entrega (siempre con estas cuatro cosas)

1. **Qué quedó**, en una frase de lo que ahora puede hacer («Ya puedes subir el Excel y ver el resumen por sede»).
2. **Dónde está y cómo abrirlo**: la ruta completa o el botón exacto, no «en la carpeta del proyecto».
3. **Cómo lo comprobé**: qué abrí, con qué datos, en qué pantallas (día, noche, celular si aplica).
4. **Qué falta o qué le toca**: «Para que lo vean los demás, aprieta *Publicar ahora* en Por aprobar» o «nada».
   Y cómo volver atrás si no le gusta.

Ejemplo: «Quedó el video de 30 s en `D:\Proyectos\Promo\salida\promo.mp4` (lo vi completo, con voz y música con su
crédito en CREDITOS.md). Si quieres otra música, dime cuál y lo cambio; el anterior queda como `promo-v1.mp4`.»

## 4. Según lo que se entrega

- **App o página**: que abra desde cero (sin la caché del desarrollo), que los errores digan qué hacer, y cómo se
  arranca (un `.bat` o un acceso directo, no un comando).
- **Instalador**: probarlo en una carpeta limpia; que conserve los datos al actualizar y diga dónde se instaló.
- **Video, audio, imagen**: el archivo final más los créditos de lo que no es propio (licencias abiertas, sin NC
  ni ND si se va a publicar); skill control-visual antes de dar un video por bueno.
- **Documento o informe**: el archivo en el formato que va a usar (Word, PDF, Excel), con las fuentes de cada cifra.
- **Para otro equipo**: `listo_para_viajar()` dice qué falta (commits, cambios sin guardar) antes de llevárselo.

## Lo que no se hace

- Publicar, subir a internet o mandar algo a otras personas sin su clic o su «sí» en el chat.
- Entregar una ruta de `worktrees\` o una rama: eso no es una entrega.
- Decir «quedó» sin haberlo abierto, ni esconder lo que no se pudo comprobar.
