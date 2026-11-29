# Contrato — obra «[NOMBRE DE LA OBRA]»

<!-- Resume el resultado que se busca y enlaza los diseños o antecedentes necesarios. -->

**Objetivo:** [Qué se quiere lograr, en una o dos frases].

**Proyecto:** [Nombre del proyecto]. **Privacidad:** [normal / `solo_local`].

## Segmentos

<!-- Reparte el trabajo sin repetir archivos; agrega o quita filas según haga falta. -->

| Segmento | Archivos propios | Su prueba (`VERIFICACIÓN:`) |
|---|---|---|
| **A · [nombre de la parte]** | `[archivos que solo A puede editar]` | `VERIFICACIÓN: [comando que prueba solo A]` |
| **B · [nombre de la parte]** | `[archivos que solo B puede editar]` | `VERIFICACIÓN: [comando que prueba solo B]` |
| Contrato e integración | `[contrato, pruebas comunes y archivos del integrador]` | — |

**Archivos que nadie debe tocar:** [Rutas prohibidas o archivos generados].

**Orden de integración:** [A] → [B], según las dependencias.

Cada pedido de segmento debe incluir su línea `VERIFICACIÓN: [comando]`, igual a la de esta tabla.

## Interfaz común

<!-- Fija primero lo compartido: firmas, formatos, nombres, rutas y dependencias. -->

- **Archivos o datos compartidos:** [Qué se comparte y dónde se define].
- **Firmas y formatos:** [Qué recibe y qué entrega cada segmento].
- **Nombres y rutas acordados:** [Identificadores, pantallas, comandos o ubicaciones comunes].
- **Dependencias:** [Qué segmento necesita el resultado de otro].

## Reglas de trabajo

<!-- Estas reglas evitan conflictos mientras los segmentos trabajan a la vez. -->

1. **Un dueño por archivo.** Cada segmento edita solo sus archivos propios. Si necesita un cambio en otro, lo
   pregunta o lo anota en su entrega; no lo hace por su cuenta.
2. **Las interfaces primero.** Antes de ejecutar los segmentos se definen las interfaces compartidas y sus pruebas.
   Nadie cambia una interfaz acordada sin consultar.
3. **Cada segmento verifica solo lo suyo.** Usa únicamente el comando de su línea `VERIFICACIÓN:`; no corre la
   suite entera mientras los demás segmentos siguen trabajando.
4. **Integración en orden y de a uno.** Se integran los segmentos en el orden acordado, esperando la revisión y
   verificación de cada uno antes de seguir. Las verificaciones generales se hacen al integrar, no en paralelo.
5. **Privacidad.** En una obra `solo_local`, nada sale de la máquina: no se usan IAs web ni API de nube, solo
   ejecutores y modelos locales.

## Criterios

<!-- Escribe condiciones observables para aceptar la obra completa. -->

- [ ] [Resultado visible o comportamiento esperado].
- [ ] [Pruebas comunes y revisión que deben pasar al integrar].
- [ ] [Requisito adicional de calidad, privacidad o documentación].

## Resumen de la obra

<!-- Completa al terminar: qué se hizo, quién participó, cuánto costó y qué quedó pendiente. -->

| Segmento | Quién | Tiempo o costo | Resultado |
|---|---|---|---|
| A · [parte] | [Ejecutor] | [Dato] | [Hecho / pendiente y detalles] |
| B · [parte] | [Ejecutor] | [Dato] | [Hecho / pendiente y detalles] |

**Integración:** [Orden realizado y resultado de las verificaciones].

**Qué falta:** [Pendientes, si los hay].

**Qué enseñó la obra:** [Problemas encontrados y mejoras para la próxima].
