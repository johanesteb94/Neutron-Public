# Quién puede ver y cambiar qué: autorización y lógica del negocio

Para apps con **inicio de sesión, varios usuarios, roles, dinero o cupos**. Es lo que la prueba de seguridad de
Neutron (`prueba_seguridad`) **no alcanza**: no entra con sesión ni conoce las reglas de tu negocio. Aquí se cubre
al construir y al revisar, con pruebas del propio proyecto. Adaptado de dos skills de briiirussell/cybersecurity-skills
(MIT; atribución en [NOTICE.md](NOTICE.md)). Solo para tu propio software.

## 1. Antes de construir: la tabla de quién hace qué

Escríbela en el encargo y deja que mande. Filas: quién (anónimo, usuario, dueño del dato, otro usuario, administrador,
otra empresa si hay varias). Columnas: qué (ver, crear, cambiar, borrar, aprobar, cancelar, devolver, transferir) sobre
cada cosa con dueño o con saldo (pedido, factura, cupón, documento, solicitud). En cada celda: **permitido o negado**.
Las celdas «negado» son las que se prueban (§4): ahí viven las fallas.

## 2. Al construir y al revisar (lo que más se rompe)

1. **El dueño va en la consulta.** Cada ruta que recibe un id busca con el dueño: `WHERE id = ? AND usuario_id = ?`,
   no «buscar por id y después mirar». Un id largo o al azar (UUID) no protege: solo lo hace más difícil de adivinar.
   Ojo con lo que trae una relación (`pedido.usuario.tarjeta`): también necesita su control.
2. **Se devuelve solo lo que se muestra.** Nunca la fila entera (`return usuario`): se van la contraseña cifrada, ids
   internos y banderas. Una lista de campos elegidos.
3. **El cliente no decide su rol ni su dueño.** Al guardar, se copian solo los campos permitidos; nunca
   `objeto.update(**pedido.json)`. Rol, empresa, «verificado» o dueño que llegan del navegador se ignoran.
4. **Cada ruta revisa su permiso**, no «algún filtro de arriba». La ruta hermana también: si `PUT /pedido/7` está
   protegida, `POST /pedido/7/enviar` también tiene que estarlo.
5. **Sesión y contraseñas:** el token se verifica (no solo se decodifica); la llave del token no puede estar vacía;
   el cambio de contraseña llega por correo, no en la respuesta; las llaves nunca van en la dirección (`?key=`).
6. **Límites:** intentos de inicio de sesión, tamaño de página (`?limite=10000000`), operaciones caras por usuario.

## 3. La lógica del negocio: lo que tu app promete

Escribe las promesas y dónde se cumplen. Cuatro cubren casi todo:

| Promesa | Ejemplo | Dónde debe cumplirse |
|---|---|---|
| El valor se conserva | una devolución de 10 quita exactamente 10 de saldo | en la base de datos, en una sola operación |
| Una sola vez | un cupón se usa una vez; un pedido se entrega una vez | restricción `UNIQUE`, no un `if` |
| Solo avanza | un pedido entregado no vuelve a pendiente | el estado se valida al cambiarlo |
| De uno solo | un puesto o una reserva tiene un dueño a la vez | bloqueo o restricción en la base |

Una promesa que solo cuida la pantalla **no está cumplida**. Revisa también:
- **Los pasos:** ¿se puede llamar al paso 4 sin pasar por el 2? ¿repetir «confirmar»? ¿aprobar tu propia solicitud?
- **Los números:** dinero en `Decimal` o en centavos enteros, nunca `float`; ni cantidades negativas ni cero; un
  descuento no deja el total bajo cero.
- **Dos a la vez:** «leer el saldo y luego escribirlo» falla si llegan dos pedidos juntos. Se hace en una sola
  operación (`UPDATE cuentas SET saldo = saldo - ? WHERE id = ? AND saldo >= ?`), con `UNIQUE` o
  `INSERT … ON CONFLICT`, nunca «buscar y si no existe, insertar».
- **Permisos viejos:** después de quitar un rol o cancelar un plan, ¿la sesión anterior todavía puede?

## 4. Cómo se demuestra: la prueba en pareja

Una falla de autorización vale solo con **dos pedidos idénticos que difieren en una sola cosa**:

- Dueño A pide su pedido → debe dar 200.
- Usuario B pide **el mismo** pedido de A; solo cambia la sesión → debe dar 403 o 404.

Se escribe como **prueba automática del proyecto** (pytest con el cliente de prueba de FastAPI o Flask): la prueba
crea sus propios usuarios A y B en una base de prueba. **Nunca** credenciales reales, nunca en el encargo ni en un
archivo que lea la IA. Lo mismo para las promesas del §3: una prueba que intenta usar el cupón dos veces y espera que
la segunda falle.

Cada hallazgo de una revisión queda en uno de tres estados:
- **confirmado**: lo demuestra una prueba en pareja que falla, o el camino completo en el código;
- **por validar**: el código lo sugiere, pero lo decisivo está fuera (un proxy, la configuración del servidor);
- **descartado**: se nombra el control (`archivo:línea`) que corre en **todos** los caminos antes del dato.

Lo que no tiene impacto demostrado (una cabecera que falta) es una mejora, no una falla. No se infla.

## 5. Límites

Solo tu propio software, en tu equipo o en un entorno de prueba, con datos de prueba. Nada que borre, cobre o envíe
de verdad; nada de muchas peticiones seguidas contra un servidor. No reemplaza una auditoría profesional.
