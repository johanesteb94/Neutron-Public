# Usar Neutron día a día

Neutron se usa desde el **panel**: en tu navegador o en la ventana de la app. Si quieres, también desde
una IA conectada por MCP, como Claude Code u OpenCode. Aquí va el recorrido habitual, explicado sin imágenes.

## Tu primer proyecto, en modo simple

Necesitas una llave de DeepSeek o de OpenCode Go ([INSTALAR.md](INSTALAR.md)).

1. En el panel, toca **Modo simple**.
2. Crea un proyecto y elige una plantilla: juego web o programa de archivos.
3. Describe lo que quieres en una frase, por ejemplo: «un juego de naves que esquive asteroides».
4. Revisa el plan que propone y dale a construir.
5. Cuando termine, pruébalo. Si te sirve, acéptalo; si no, vuelve a la versión anterior.

Lo que sigue es el modo experto, para proyectos tuyos que ya existan.

## 1. Registrar un proyecto

Un «proyecto» es una carpeta con código (un repositorio git) en la que quieres
trabajar. Para registrarlo:

- Desde Claude Code, con una sesión abierta en esa carpeta, pide:
  «registra este proyecto en Neutron con su comando de tests».
- O desde el panel, en la pestaña **Proyectos → Nuevo**.

Al registrarlo eliges su **privacidad**: `permite_nube` (lo normal) o
`solo_local` (nada de su contenido sale a internet; ante la duda, `solo_local`).
También le pones el **comando de verificación** (el que corre sus tests), para
que el Laboratorio pueda comprobar solo si algo funciona.

## 2. Pedirle algo a Neutron

Tienes dos formas:

- **Desde Claude Code**: dile a Claude qué quieres (por ejemplo, «delégale a
  Neutron que agregue tal función, con sus tests»). Claude arma el pedido y
  Neutron se encarga.
- **Desde el panel**, en «Pedir a Neutron»: escribe lo que necesitas. Puedes
  pedir **información** (solo lee y responde, sin tocar nada) o **desarrollo**
  (trabaja en una copia aparte).

En ambos casos, Neutron trabaja en una **copia aparte** de tu proyecto: tu
proyecto no cambia hasta que tú lo apruebes.

## 3. El Laboratorio

El **Laboratorio** es donde ves el resultado de cada tarea:

- **Ver**: el resumen de lo que hizo la IA, los archivos que cambió, el diff
  (qué líneas cambian) y los tests en verde o en rojo.
- **Ejecutar**: corre la verificación (o cualquier comando) dentro de una
  «jaula» y ves la salida en vivo.
- **Reintentar**: si no sirve, se repite con otro modelo (partiendo de lo ya
  hecho). Lo gratis primero; lo de pago solo si hace falta.
- **Integrar**: si sirve, se fusiona en la rama de integración. El proyecto
  real sigue sin cambiar hasta un paso más.
- **Descartar**: si no sirve, se borra la copia y el proyecto queda como estaba.

## 4. Por aprobar

Hay decisiones que son tuyas: pasar algo a producción, gastar más de lo
presupuestado, borrar, subir cambios. Esas aparecen en la pestaña **Por
aprobar** del panel, con botones para decidir. Ninguna página web puede
aprobarlas por ti: solo desde tu propio equipo.

## 5. Asesores

En **Asesores** quedan las consultas a otras IAs: preguntas y críticas a varias a la vez. Sirve para
contrastar ideas sin gastar. El Navegador de asesores, que usa tu propia sesión en sitios como ChatGPT, viene
apagado: mira cómo encenderlo y qué implica en [ALCANCE.md](ALCANCE.md).

## Tablero

En **Tablero** quedan los pendientes y sus notas. Lo comparten tú y las IAs conectadas, para que cualquiera
pueda seguir donde otra se quedó.

## 6. Memoria

En **Memoria** está el contexto de cada proyecto: documentos y notas que Neutron
junta para que la próxima sesión empiece sin releerlo todo. Puedes subir tus
propias notas desde el panel; Claude también puede guardar y cargar contexto.

## 7. Trabajar desde OpenCode (sin Claude) y «entregar a Claude»

También puedes usar Neutron desde **OpenCode**: pides tareas, las ves en el
Laboratorio y las pruebas igual. Al terminar una sesión de trabajo, di
**«entregar a Claude»** con lo que hiciste y lo que falta: queda anotado como
«relevo» y, cuando Claude vuelva, lo revisa antes de integrar nada. Nada llega
a tu proyecto ni a producción sin esa revisión.
