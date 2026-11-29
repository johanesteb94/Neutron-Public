# Qué es Neutron y hasta dónde llega

Neutron te ayuda a pasar de una idea a algo que funciona usando IAs gratis o baratas. Cada cambio
se hace en una copia aparte, y tú decides si se queda.

**Estado: versión preliminar.** Funciona a diario en el equipo de su autor, pero todavía no se ha
probado con personas no técnicas ni en un Windows recién instalado. Espera tropiezos, y cuéntalos.

**Ejemplo:** escribes «un juego de naves que esquive asteroides». Neutron propone un plan, lo construye y
te deja probarlo en una ventana. Si no te gusta, vuelves a la versión anterior. Hoy parte de dos plantillas:
un juego web o un programa que trabaja con archivos.

**¿Es gratis?** Neutron sí. Las IAs, según cuál uses: hay modelos gratis con límite diario, pero **el modo
simple pide hoy una llave de pago**, y lo que gastes lo cobra ese proveedor, no Neutron.

## Palabras que vas a ver

- **Llave:** una clave que te da un proveedor de IA para usar su servicio. Se guarda solo en tu equipo.
- **Modelo:** cada IA que puede hacer el trabajo.
- **OpenCode:** el programa que escribe el código; Neutron lo dirige.
- **Tope de gasto:** el máximo diario y mensual que permites gastar en modelos de pago.
- **`solo_local`:** marca de un proyecto cuyo contenido no sale de tu equipo.
- **Jaula:** el espacio limitado donde se prueba el código que escribe la IA.

## Para quién es

- **Sirve hoy** a quien se maneja instalando programas y siguiendo una guía, aunque no programe.
- **Tiene instalador** de un solo paso; aun así, la primera vez hay que instalar Claude Code y OpenCode
  (el Doctor dice cómo).
- **No es** para equipos de desarrollo con su propio flujo ni para software con garantías.

## Qué hace

| Función | Para qué sirve |
|---|---|
| Modo simple | Describes lo que quieres, partiendo de una plantilla (juego web o programa de archivos), y lo pruebas |
| Modo experto | Ves cada tarea, sus cambios y sus pruebas, y decides qué se integra |
| Copia aparte | Tu proyecto no cambia hasta que lo apruebes |
| Escalera de modelos | Empieza por lo gratis y sube a lo de pago solo con un tope de gasto que tú fijas |
| Tablero | Pendientes y notas compartidos, para que otra IA siga sin que le expliques todo de nuevo |
| Consejo de IAs | Varias IAs critican una idea por API |
| Navegador de asesores | Consulta IAs web con tu propia sesión. Viene apagado |
| `solo_local` | Un proyecto marcado así no envía su contenido a la nube |

## Qué necesitas

**Siempre:** Windows 10 u 11, Python 3.12, Git y la app de escritorio de OpenCode 2.

**Según lo que uses:**

| Quieres usar | Necesitas | Costo |
|---|---|---|
| Tareas de código con modelos gratis | Solo OpenCode 2 | Gratis, con límite diario |
| **Modo simple** | **Hoy, una llave de DeepSeek o de OpenCode Go** | Pago por uso o plan mensual |
| Consejo de IAs | Llave de NVIDIA | Gratis, con registro |
| Coordinar con una IA principal | Claude Code u otra que hable MCP | Según esa IA |
| Resúmenes y auditorías sin salir del equipo | Ollama | Gratis |

Los precios y límites los fija cada proveedor y pueden cambiar: revísalos antes de pagar.

## Qué no hace

- No inicia sesión por ti ni resuelve CAPTCHAs.
- No publica nada ni gasta más allá del tope que fijaste.
- No promete software sin errores: que pase las pruebas no significa que funcione en todos los casos.
- No sincroniza tus cosas entre equipos ni guarda nada en servidores propios: no tiene servidores.

## Límites que debes conocer

- **Los modelos gratis pueden usar lo que les mandas.** Los que se sabe que lo hacen llevan un aviso.
  No les envíes datos sensibles.
- **La «jaula» del Laboratorio no es una máquina virtual.** Frena errores comunes, pero no detiene a un
  programa hecho para escapar. Lee [SEGURIDAD.md](SEGURIDAD.md).
- **El Navegador de asesores automatiza sitios ajenos con tu cuenta.** Revisa antes sus términos de uso;
  la decisión es tuya. Para encenderlo, crea un archivo `equipo.yaml` junto a `Neutron.bat`:

  ```yaml
  asesores_web:
    activo: true
  ```
- **Los modelos gratis pueden no terminar tareas difíciles.** En el uso del autor, las tareas de código
  grandes necesitaron un modelo de pago.
- **Solo Windows.**

## Lo que falta

- Instalador de un solo paso y actualizaciones sin tocar tus datos.
- Asistente de primer arranque para cargar llaves en el modo simple. Por ahora, en el modo experto:
  Doctor → Tus llaves.
- Modo simple sin llaves, con modelos gratis.
- Pruebas con personas no técnicas.
