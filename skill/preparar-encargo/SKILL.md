---
name: preparar-encargo
description: Escribir un encargo de código preciso antes de delegarlo a Neutron (encolar_tarea, opencode_ejecutar) o a cualquier otro ejecutor, para que salga al primer intento y gaste poco cupo. Usar siempre antes de delegar código; cuando una tarea se cortó por «leer sin avanzar», se pasó del tiempo o bajó de modelo; cuando el dueño diga «prepara el encargo», «delégalo» o «pásaselo a Neutron»; y para decidir si algo se delega o se hace directo.
---

# Preparar un encargo

Medido con el registro de Neutron (2026-11-10, 257 intentos): casi ningún fallo fue por código
malo. Fueron tareas cortadas por leer sin escribir, modelos sin cupo y tiempo perdido explorando.
Los encargos que traían **adentro** lo que el ejecutor necesitaba salieron al primer intento, con
el modelo gratis. Cada turno de un ejecutor reenvía todo lo leído (~85 mil tokens en un proyecto
mediano): lo que el encargo no dice, se paga varias veces.

## Antes: ¿se delega?

- **Sí**: un cambio con criterios que una prueba puede comprobar, en pocos archivos (hasta ~6),
  que no depende de decisiones del dueño.
- **No, hazlo directo**: una línea o dos; algo que toca el mismo archivo que otra tarea en curso;
  cambios al motor que está corriendo la tarea; lo que necesita ver la pantalla o decidir diseño.
- **Pártelo**: más de 10 archivos o dos temas → dos encargos que no toquen los mismos archivos.
- **Junta** los cambios chicos del mismo tema en uno solo: cada tarea paga su arranque.
- Mira el cupo antes (`recursos()` o la tarjeta «Tu equipo»): sin ración no vale la pena encolar.

## Los cinco pasos

1. **Ubica** con `buscar_codigo(proyecto, "lo que buscas")` (o grep): archivo y línea de cada
   cosa que el ejecutor va a tocar o a llamar. Si no lo encuentras tú, él tampoco.
2. **Copia al encargo lo que va a necesitar**: la firma de cada función que debe llamar, el
   bloque exacto donde va el cambio (con `archivo:línea`), el formato de los datos. Que no tenga
   que abrir nada para empezar.
3. **Di qué archivos** puede tocar y cuáles no. Nómbralos con su ruta: es lo que deja usar una
   IA web de respaldo cuando se acaban los cupos (solo recibe los archivos que el encargo nombra).
4. **Criterios comprobables**, uno por renglón, cada uno con su prueba.
5. **La línea de verificación**, con el mismo programa del proyecto: corre en un minuto en vez
   de la suite entera (que igual corre al integrar).

## Plantilla

```
OBJETIVO: <una o dos frases: qué debe quedar funcionando y para qué>

TODO LO QUE NECESITAS ESTÁ AQUÍ (no explores el proyecto; escribe primero los archivos y luego ajusta):
- <archivo:línea> — <firma o bloque copiado, tal cual>
- <cómo se llama lo que ya existe y qué devuelve>

QUÉ HACER
1. <archivo>: <cambio concreto>
2. …

ARCHIVOS PERMITIDOS: <ruta/uno.py>, <ruta/dos.py>, <tests/test_x.py> (nuevo)
NO TOCAR: todo lo demás.

CRITERIOS (pruebas en <tests/test_x.py>, sin red ni datos reales)
a) <entrada concreta> → <resultado concreto>
b) …

VERIFICACIÓN: <programa del proyecto> -m pytest -q tests/test_x.py && <mismo programa> -m pyflakes <archivos>
```

## Si quieres un borrador

`armar_encargos(proyecto, "pedido en palabras normales")` hace los pasos 1 a 5 con un modelo local, sin cupo, y deja el plan por aprobar. Es un borrador: el modelo pequeño a veces elige un boceto en vez del archivo real o deja pasos vagos. Corrígelo o reescríbelo con esta plantilla; si sirve tal cual, `lanzar_encargos(id)`.

## Lo que hace fallar un encargo

- **«Mira cómo lo hace X»**: el modelo gratis lee medio proyecto y lo corta el freno de turnos.
  Copia tú el fragmento.
- **Citar ramas o tareas** («como en la tarea 230», `git show rama:archivo`): la rama de una tarea
  no tiene commit. Copia el contenido o da la ruta de su carpeta.
- **Criterios vagos** («que funcione bien», «mejóralo»): no se pueden verificar.
- **Dos encargos sobre el mismo archivo a la vez**: chocan al integrar. Uno después del otro.
- **Pedir el modelo caro a mano**: deja que la escalera empiece por lo gratis; el cupo del plan
  es del mes entero.
- **Barras invertidas en comandos de shell** al escribir archivos de prueba: se pierden. Usa
  cadenas crudas (`r"..."`) o barras normales.

## Después de delegar

- `esperar_tarea(n)` espera también a que terminen sus pruebas.
- Lee el diff real antes de integrar (`estado_tarea`, `explicar_cambios`): lo que devuelve un
  ejecutor es una propuesta.
- Si bajó de modelo, el siguiente ya recibe el relevo (qué cambió y qué abrió el anterior): no
  reescribas el encargo, agrega solo lo que faltó.
- Si falló dos veces por lo mismo, el problema es el encargo: vuelve al paso 2.
