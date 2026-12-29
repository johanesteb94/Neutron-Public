# Revisar la calidad de lo que devolvió un ejecutor

Para quien revisa una tarea antes de integrarla (Claude, Codex u otra IA fuerte). Que pase las pruebas no basta:
**no se aprueba un cambio solo porque funciona** si deja el código más enredado. Adaptado de la revisión
«thermo-nuclear» de Thermos (Cursor, MIT); atribución en [NOTICE.md](NOTICE.md).

**Lo que ya mide el veredicto, sin modelo** (pieza `calidad`): un archivo que este cambio lleva de menos de 1000
líneas a más, y una función que copia el cuerpo de otra que ya existía (las dos, «Revisa esto antes»). Como nota:
funciones de 150 líneas o más y comentarios con adornos de IA. Lo de abajo no se puede medir con código: lo mira
quien revisa.

## Lo que se pregunta

1. **¿Hay una forma mucho más simple?** Busca la reorganización que hace desaparecer ramas, banderas o capas
   enteras, no la que solo las mueve de sitio. Mover la complejidad no es reducirla.
2. **¿Agregó `if` sueltos en un flujo que no era suyo?** Un caso especial metido en medio de otra función es un
   problema de diseño, no de estilo: va en su propia función o módulo.
3. **¿Está en la capa correcta?** Lógica de una función nueva metida en un módulo compartido, o un detalle interno
   que se filtra por la interfaz. ¿Ya había una función del proyecto para eso? Se reutiliza.
4. **¿La abstracción se gana su lugar?** Un envoltorio que solo pasa los argumentos, o un mecanismo genérico que
   esconde algo simple, se quita.
5. **¿Los límites son claros?** Parámetros opcionales sin necesidad, conversiones de tipo forzadas o un valor por
   omisión silencioso que tapa un caso que debería fallar con un mensaje claro.
6. **¿Deja el estado a medias si falla a la mitad?** Actualizaciones relacionadas que deberían pasar juntas. Y
   trabajo independiente hecho en fila sin razón, cuando hacerlo a la vez además lo simplifica.

## Cómo se dice

- Primero lo estructural; luego lo que se puede simplificar mucho; al final, nombres y forma. **Pocos hallazgos
  con convicción** valen más que una lista larga de detalles: marcar de más hace que se deje de leer.
- Directo, sin ofender: «esto funciona, pero enreda el flujo de X; ¿lo movemos a su propia función?».
- Cada hallazgo con archivo y línea. No reportes una duda sin investigarla: si puedes leer el otro archivo, léelo.
- Solo lo que **este cambio** agrega o modifica; lo viejo que ya estaba mal es otra tarea.

## Cuándo no se integra todavía

Salvo que haya una razón clara y escrita: el archivo cruza las 1000 líneas por este cambio; hay una forma mucho más
simple a la vista; agrega casos especiales que enredan un flujo existente; copia una función que ya existía o pone
la lógica en la capa equivocada; o agrega un envoltorio, una conversión forzada o un parámetro opcional que vuelven
el diseño más indirecto. Entonces se pide el arreglo con `reintentar_tarea` y una nota concreta, no se integra «y
luego se limpia».

En Claude, para una revisión a fondo de un cambio grande, existe además `/code-review`; esta guía es la vara para
todas las tareas.
