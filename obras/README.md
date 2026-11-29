# Obras colaborativas

Una **obra** es una tarea grande dividida en partes llamadas **segmentos**. Varias IAs pueden trabajar **a la
vez, cada una en su parte**, sin editar los archivos de las demás. Cada segmento tiene sus archivos propios y una
prueba propia; al final, sus resultados se revisan e integran en orden.

Cualquiera puede proponer una obra: una persona, Claude u OpenCode. El contrato deja el reparto claro antes de
empezar.

## Cómo pedir una obra

1. **Copia la plantilla.** Crea una carpeta para la obra dentro de `obras/` y copia
   [`PLANTILLA_CONTRATO.md`](PLANTILLA_CONTRATO.md) como `CONTRATO.md`.
2. **Llena el contrato.** Escribe el objetivo, reparte los segmentos sin dar un mismo archivo a dos y define primero
   las interfaces comunes. Pon en cada segmento su prueba, con la línea `VERIFICACIÓN:`, y el orden de integración.
3. **Encola cada segmento con la misma obra.** Haz un pedido por segmento y usa en todos **el mismo nombre de
   obra**. En cada pedido señala el contrato, el segmento que le toca, sus archivos permitidos y su comando de
   `VERIFICACIÓN:`. Pide que no toque otros archivos ni corra la suite entera.

Cuando todos terminen, la integración se hace **en orden y de a un segmento**, no todos a la vez. Si el proyecto es
`solo_local`, todo el trabajo usa ejecutores y modelos locales: nada se manda a la nube.

## Obras hechas

- [Modo día y ¿Cómo usarlo?](modo-dia/CONTRATO.md): reparto de estilos, modo simple, selector y ayuda.
- [Ayuda y revisor](ayuda-y-revisor/CONTRATO.md): ayuda del modo simple, revisor para celular y esta guía.

Las reglas completas están en [`DISENO_COLABORATIVO.md`](../DISENO_COLABORATIVO.md).
