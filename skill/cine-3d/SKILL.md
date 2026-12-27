---
name: cine-3d
description: Videos cortos con calidad de cine hechos en 3D por código y en local (figuras y objetos con volumen, luz calculada, desenfoque real, rayos, polvo y acabado de película) con el kit plantillas/cine3d de Neutron y el motor HVE. Usar cuando pidan «alta calidad», «que se vea profesional / de cine», «3D», «realista», «épico», «como el de Navidad», una historia con ambiente, o mostrar una app en un celular con luz de película; y cuando un video 2D «se ve plano». No es para explicadores con mucho texto o datos (ahí va video-por-codigo en HTML).
disable-model-invocation: true
---

# Cine 3D

La calidad no sale de más resolución ni de menos compresión: sale de **volumen, luz y textura**. Medido el 2026-12-22 con
un video de 40 s: dos versiones en 2D (1080×1920, casi sin pérdida) «no gustaban»; la misma historia, voz y música con
este método, sí.

## ¿2D o 3D? (decidir antes de empezar)

| Pide | Método | Tiempo de máquina (RTX 3050) |
|---|---|---|
| Emoción, ambiente, una historia, un producto «de lujo» | **cine-3d** | 30 s de video ≈ 1 h |
| Explicar pasos, datos, interfaz, texto que cambia | `video-por-codigo` (HTML) | 30 s ≈ minutos |
| Las dos cosas | 3D para abrir y cerrar; la app, en la `pantalla()` del celular 3D | — |

Pide tarjeta NVIDIA o parecida, Chrome, Node 22+, FFmpeg y uv. Sin tarjeta: HTML. **Decir el tiempo al dueño antes.**

## Flujo por ficha (lo normal; lo hace cualquier IA, sin escribir código)

Herramienta MCP `cine_3d` de Neutron. La película es una ficha JSON; Neutron la revisa y la renderiza.

1. **Historia y tiempos**: `contar-historias` y `direccion-de-arte`. 2 a 5 planos de 5 a 16 s; una idea por plano. Si lleva
   voz (`voz_local`) o música, se hacen primero: los planos se cuadran con las frases.
2. `cine_3d("planear", nombre, idea, proyecto)`: un modelo por API o local llena la ficha y Neutron le corrige las cuentas.
   O la escribes tú: `"guia"` da el formato y `"guardar"` la recibe y dice qué está mal. Capturas y audio: `"medio"`.
3. `"probar"` y **mirar la lámina**. Es lo que decide el video; el render completo no arregla nada. **Mostrarla al dueño.**
4. `"hacer"` (en segundo plano; si se corta, sigue donde iba), `"estado"` y al final `"entregar"` (queda en el Estudio).
5. Cambiar un plano solo rehace ese plano; cambiar textos solo rehace el acabado. Al aprobar, `"limpiar"` libera el disco.

Un modelo pequeño arma algo correcto y sencillo. Para algo memorable, la ficha la escribe o la retoca un modelo fuerte.

## Flujo con código (solo Claude, para lo que la ficha no alcanza)

`uv run plantillas/cine3d/cine.py nuevo <carpeta> codigo`, editar `escenas.mjs` (y `piezas.py` para figuras nuevas),
`cine.py probar` y `cine.py todo`. Firmas en `plantillas/cine3d/LEEME.md`. En este modo, si cambian figuras, cámara o
luces hay que borrar `crudo/<plano>`; con `cine.py acabar` se rehacen solo textos, color y brillo.

## Las reglas de luz (lo que hace que se vea caro)

- **Una sola luz protagonista**, cálida y pequeña (`VELA`), y un borde frío y débil detrás (`LUNA`) para separar la figura
  del fondo. Casi todo lo demás en penumbra. Si todo está iluminado, se ve a videojuego.
- **La luz cuenta la historia**: se enciende, viaja, se apaga. Es el personaje.
- **Contraluz** para lo épico: el sol exactamente detrás del objeto, los rayos los pone el acabado.
- **Cámara lenta, siempre en movimiento** (acercarse 10-30 % en todo el plano, con `suave`). Nunca giros rápidos.
- **Foco real** en el protagonista (`camara(…, foco, ap)`): `ap` .02 para una figura, .004-.009 para objetos de mesa.
- **Sin rostros**: cara lisa, capucha o de espaldas. Una cara a medias arruina el plano.
- Exposición: el brillo del protagonista cerca del blanco sin perder la textura; el fondo oscuro, no negro.

## Fallas ya vistas (y su arreglo)

| Se ve | Es | Arreglo |
|---|---|---|
| Puntitos en el borde de las figuras | el limpiador de ruido no actúa en los bordes | ya lo hace `bordes()`; mirar con vecinos (`probar` los renderiza) |
| Contorno doble en lo desenfocado | la bruma toma el borde como lejanía | ya resuelto con la distancia mínima; no usar `Z` crudo |
| El sol se vuelve gris al fundir | fundido sobre la imagen | el fundido baja la luz (`w0`), no la imagen |
| El destello de una luz atraviesa el cuerpo | `fuga` alta | `fuga: .015` si la figura está de espaldas |
| El título choca con el objeto | composición | mover la cámara, no achicar el texto |
| Todo quemado | luz de cerca + `exposicion` | bajar primero la intensidad de la luz |

## Seguridad

La **ficha** es segura con cualquier IA: solo datos, revisados, sin rutas y con topes. `escenas.mjs` y `piezas.py` son **código
que corre fuera de la jaula**: `cine_3d` no los acepta (`CINE_SEGURO`). Si los escribió otra IA, Claude los lee completos
antes de correrlos: solo deben importar `CINE_LIB` y `tallar`, sin red, sin procesos ni archivos de fuera.
Nada de personas reales reconocibles, logos ni personajes ajenos sin permiso.
