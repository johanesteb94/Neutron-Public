# Mov — Librería de Movimiento Determinista para Neutron

`Mov` es una librería de movimiento determinista en JavaScript puro, expuesta globalmente como `window.Mov`. 
Todas las funciones son puras respecto al tiempo `t` (en segundos): el mismo instante `t` produce exactas propiedades y HTML sin depender de timers (`setTimeout`, `setInterval`), ni de transiciones/animaciones CSS.

Está diseñada para cumplir el **Contrato de Animación de Neutron** (`window.neutronDuracion` y `window.neutronSeek(t)`).

---

## 1. Easings

Funciones puras que transforman un progreso $x \in [0, 1]$ en una aceleración o desaceleración.

### Ejemplos Cortos:
```js
// Curvas estándar
const v1 = Mov.easings.lineal(0.5);       // 0.5
const v2 = Mov.easings.cubicInOut(0.5);   // 0.5
const v3 = Mov.easings.quartInOut(0.3);   // 0.0648
const v4 = Mov.easings.expoOut(0.5);      // 0.96875
const v5 = Mov.easings.backOut(0.5);      // 1.087

// Elastic suave
const v6 = Mov.easings.elasticSuave(0.4); // ~1.04

// Resorte amortiguado (calculado analíticamente)
const v7 = Mov.easings.spring(0.5, { amortiguacion: 0.38, frecuencia: 8 });
```

---

## 2. Interpolación y Escalonamiento

### `Mov.interpolar(t, t0, t1, a, b, easing)`
Interpolador determinista que mapea `t` entre `t0` y `t1` hacia el rango `[a, b]`.
```js
// En t=1.5s, anima de x=0px a x=300px entre t=1s y t=2s con easing cubicOut
const x = Mov.interpolar(1.5, 1.0, 2.0, 0, 300, "cubicOut"); // 262.5
```

### `Mov.escalonar(indice, paso, base)`
Calcula el tiempo de inicio de animación en cascada según el índice del elemento.
```js
// Elemento index 3 entra 0.1s después que el anterior a partir del segundo 0.5
const tInicio = Mov.escalonar(3, 0.1, 0.5); // 0.8s
```

---

## 3. Timeline Declarativa

### `Mov.timeline(pistas, t)`
Evalúa una lista declarativa de pistas para cualquier instante `t`.

```js
const pistas = [
  { inicio: 0.0, fin: 1.0, propiedad: "opacidad", desde: 0, hasta: 1, easing: "lineal" },
  { inicio: 1.0, fin: 2.5, propiedad: "y", desde: 100, hasta: 0, easing: "cubicOut" }
];

const estado = Mov.timeline(pistas, 1.5);
// { opacidad: 1, y: 35.18 }
```

---

## 4. Tipografía Cinética

Generan cadenas de HTML (`<span>`) con estilos en línea listos para insertar en el DOM.

### `Mov.texto.subirFondo(texto, t, opciones)`
```js
const html = Mov.texto.subirFondo("Neutron Orquestador", t, { inicio: 0.5, paso: 0.08, duracion: 0.7 });
```

### `Mov.texto.desenfocar(texto, t, opciones)`
```js
const html = Mov.texto.desenfocar("Desenfoque Nítido", t, { inicio: 1.0, desenfoque: 14 });
```

### `Mov.texto.mascara(texto, t, opciones)`
```js
const html = Mov.texto.mascara("Texto Revelado", t, { inicio: 0.2, direccion: "arriba" });
```

### `Mov.texto.maquina(texto, t, opciones)`
```js
const html = Mov.texto.maquina("Escribiendo texto...", t, { inicio: 0.0, cps: 20, colorCursor: "#f08a4b" });
```

---

## 5. Cámara y Parallax

### `Mov.camara.estilo(estado)`
Devuelve la propiedad `style` formateada para el contenedor principal.
```js
const estilo = Mov.camara.estilo({ zoom: 1.2, x: -30, y: 15, rotacion: 2 });
// "transform:translate3d(-30px,15px,0) rotate(2deg) scale(1.2);transform-origin:50% 50%"
```

### `Mov.camara.capa(profundidad, estado, opciones)`
Calcula transformaciones parallax por capa (`profundidad` entre 0 y 1).
```js
const estiloCapa = Mov.camara.capa(0.3, { zoom: 1.2, x: -50, y: 20 }, { t: 1.5, deriva: 20 });
```

---

## 6. Transiciones entre Escenas

Devuelven estilos CSS inline para la escena saliente, la escena entrante y el progreso general.

### `Mov.transiciones.barrer(t, opciones)`
```js
const res = Mov.transiciones.barrer(t, { inicio: 0, duracion: 1.0, direccion: "izquierda" });
// res.saliente, res.entrante, res.progreso
```

### `Mov.transiciones.zoomATraves(t, opciones)`
```js
const res = Mov.transiciones.zoomATraves(t, { inicio: 0, duracion: 0.8 });
```

### `Mov.transiciones.deslizarApilado(t, opciones)`
```js
const res = Mov.transiciones.deslizarApilado(t, { inicio: 0, duracion: 0.8 });
```

### `Mov.transiciones.rejilla(t, opciones)`
```js
const res = Mov.transiciones.rejilla(t, { inicio: 0, duracion: 1.0, filas: 6, columnas: 4 });
// res.bloques => lista de celdas para la máscara en rejilla
```

### `Mov.transiciones.fundidoDesenfoque(t, opciones)`
```js
const res = Mov.transiciones.fundidoDesenfoque(t, { inicio: 0, duracion: 0.8 });
```
