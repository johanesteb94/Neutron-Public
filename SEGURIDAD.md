# Seguridad y privacidad

Neutron está pensado para que tú mandes. Esto es lo que hace (y lo que no hace)
para cuidar tu información.

## `solo_local`: nada sale de tu equipo

Cada proyecto tiene una privacidad:

- **`permite_nube`**: se pueden usar APIs e IAs por internet.
- **`solo_local`**: **nada** de su contenido sale a internet — ni a las APIs de
  pago ni a IAs web. Los resúmenes y auditorías de esos proyectos usan solo
  modelos locales (Ollama).

Es una promesa que cumple el programa, no solo una sugerencia: cualquier envío
a la nube de un proyecto `solo_local` se bloquea automáticamente.

## Tus llaves, solo en `.env` (y el broker)

- Las llaves (DeepSeek, OpenAI, NVIDIA) viven únicamente en el archivo `.env`,
  que **nunca** se sube a git ni se comparte.
- OpenCode (el que escribe el código) no recibe tus llaves: usa las APIs de pago a través de un
  intermediario local (el «broker») que pone la llave en cada petición.
- En cada sesión, Neutron le prohíbe al agente leer archivos `.env` y otros de credenciales, y salir de su carpeta
  con las herramientas de archivos. Se comprobó con archivos falsos y un modelo real.
- **Límite conocido: es un freno, no un muro.** La consola corre con tu usuario: un agente todavía puede leer por
  consola otros archivos fuera de su carpeta, y un comando disfrazado podría saltarse los patrones que protegen las
  llaves. Usa llaves con límite de gasto en el sitio de cada proveedor y revisa lo que hace cada tarea.

## La «jaula» del Laboratorio (y sus límites)

Lo que corre en el Laboratorio —código escrito por una IA— se ejecuta dentro de
una **jaula**:

- Tope de memoria y de procesos.
- Sin llaves en su entorno.
- Red cortada (un «freno»: frena a los programas normales, no es infranqueable).
- Carpetas temporales desviadas a un sitio desechable, no a tu perfil.

**Importante:** la jaula **no es una máquina virtual**. No impide por completo
que un programa escriba fuera de su carpeta. Para código realmente peligroso o
desconocido, la recomendación es una máquina virtual o un usuario aparte. Usa
el sentido común y revisa el diff antes de integrar.

## Tope de gasto

Los modelos de pago tienen un **tope diario y mensual** (por defecto, bajo; en
`0` significa «nada de pago»). Se cambia desde el panel y se aplica en cada
petición: nunca te gastará de más por sorpresa.

## Las acciones del panel son solo tuyas

Aprobar, abortar, gastar o borrar solo se puede hacer **desde tu propio equipo**
(el panel exige una marca que ninguna página web puede enviar). Una web abierta
en tu navegador no puede aprobar ni cancelar nada.

## Los modelos gratis pueden usar lo que les mandas

Algunos modelos gratuitos (de OpenCode y de la web) pueden guardar o usar los
datos que les envías: es el precio de lo gratis. Los que se sabe que lo hacen no están en la escalera por
defecto; si los eliges, llevan un aviso. **Nunca** se usan con proyectos `solo_local`. No envíes a esos modelos nada
que no quieras compartir.

## La prueba de seguridad de tu app (BETA)

> ⚠ **En beta y en pruebas: úsala bajo tu propio riesgo.** Es una ayuda, no un certificado: puede dejar pasar fallas
> o marcar de más, y no reemplaza una revisión profesional ni juzga la lógica de tu negocio.

`prueba_seguridad` (o «🛡 Prueba de seguridad» en la ventana de una tarea) busca fallas comunes en **tu propia app**
antes de que la use la gente: inyección SQL, XSS, ejecución de comandos, lectura de archivos, archivos expuestos
(`.env`), cabeceras y cookies. **Antes de la primera vez**, en **Proyectos → tu proyecto → Perfil**, escribe
`probar` (el comando que enciende tu app) y `salud` (la dirección que responde cuando ya encendió): lo escribes tú,
porque una IA no debe poder cambiar qué comando se ejecuta en tu equipo. Cómo se cuida:

- **Trabaja sobre una copia desechable**, dentro de la jaula y sin internet. Tu proyecto no cambia y la copia se borra
  al terminar.
- **Solo habla con tu propio equipo** (`127.0.0.1`). Cualquier otra dirección se rechaza: no sirve para probar
  sistemas de otras personas, y no debe usarse para eso.
- **Si el puerto de la app ya está ocupado, no hace nada**: lo que responde ahí podría ser tu app de verdad, con tus
  datos.
- **Datos de prueba inofensivos.** No borra, no envía correos ni cobra: las direcciones con nombres como «borrar»,
  «enviar» o «pago» no se tocan. Los formularios (que podrían escribir en una base fuera de la copia) solo se prueban
  si lo pides.
- **Sin modelo de IA**: cada hallazgo se demuestra con su resultado y dice cómo repetirlo. Lo que no se pudo
  demostrar queda «por revisar», nunca como certeza.
