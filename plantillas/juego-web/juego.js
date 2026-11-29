/* Juego de esquivar: una nave abajo, objetos que caen, puntos que suben.
 *
 * El archivo tiene dos partes separadas:
 *   1. CONFIG y la LÓGICA (funciones puras, sin navegador): se pueden probar sin abrir la página.
 *   2. DIBUJO Y BUCLE (al final): leen el canvas y llaman a la lógica.
 */

/* ============================ CONFIG ============================
 * Aquí se ajusta todo el juego: tamaños, velocidades y colores.
 * Cada comentario dice qué cambia ese valor. Tócalos y recarga la página.
 */
var CONFIG = {
  /* ----- Nave ----- */
  naveAncho: 40,        // ancho de la nave, en píxeles
  naveAlto: 12,         // alto de la nave, en píxeles
  naveVelocidad: 320,   // cuántos píxeles por segundo se mueve la nave
  naveMargenAbajo: 20,  // espacio entre la nave y el borde de abajo

  /* ----- Objetos que caen ----- */
  objetoAncho: 20,      // ancho de cada objeto que cae
  objetoAlto: 20,       // alto de cada objeto que cae
  objetoVelocidadInicial: 140, // velocidad de caída al empezar (píxeles por segundo)
  aceleracion: 25,      // cuánto más rápido caen por cada segundo que pasa
  objetoIntervalo: 1.1, // segundos de espera entre un objeto y el siguiente

  /* ----- Puntos ----- */
  puntosPorSegundo: 10, // puntos ganados por cada segundo sin chocar

  /* ----- Colores ----- */
  colorFondo: "#111",   // color del fondo
  colorNave: "#4af",    // color de la nave
  colorObjeto: "#e44",  // color de los objetos que caen
  colorTexto: "#fff"    // color del texto (puntos y mensaje final)
};

/* ============================ LÓGICA ============================
 * Funciones puras: no tocan document, window ni canvas.
 * Reciben datos y devuelven datos nuevos. Así se pueden probar sin navegador.
 */

/* Crea el estado inicial del juego con un canvas de ese ancho y ese alto. */
function crearEstado(ancho, alto) {
  return {
    ancho: ancho,
    alto: alto,
    nave: {
      x: (ancho - CONFIG.naveAncho) / 2,          // empieza centrada
      y: alto - CONFIG.naveMargenAbajo - CONFIG.naveAlto,
      ancho: CONFIG.naveAncho,
      alto: CONFIG.naveAlto
    },
    objetos: [],              // lista de objetos que caen
    puntos: 0,
    tiempo: 0,                // segundos jugados
    velocidad: CONFIG.objetoVelocidadInicial,
    proximoObjeto: CONFIG.objetoIntervalo, // tiempo hasta el próximo objeto
    fin: false                // true cuando chocas
  };
}

/* Devuelve true si el rectángulo a toca al rectángulo b. */
function hayChoque(a, b) {
  return a.x < b.x + b.ancho &&
         a.x + a.ancho > b.x &&
         a.y < b.y + b.alto &&
         a.y + a.alto > b.y;
}

/* Avanza el juego un paso de dt segundos, según las teclas pulsadas.
 * teclas = { izquierda: true/false, derecha: true/false }.
 * Devuelve un estado NUEVO (no modifica el que recibe). */
function avanzar(estado, dt, teclas) {
  teclas = teclas || {};

  // Copia el estado para no tocar el original.
  var nuevo = {
    ancho: estado.ancho,
    alto: estado.alto,
    nave: { x: estado.nave.x, y: estado.nave.y, ancho: estado.nave.ancho, alto: estado.nave.alto },
    objetos: estado.objetos.map(function (o) {
      return { x: o.x, y: o.y, ancho: o.ancho, alto: o.alto };
    }),
    puntos: estado.puntos,
    tiempo: estado.tiempo,
    velocidad: estado.velocidad,
    proximoObjeto: estado.proximoObjeto,
    fin: estado.fin
  };

  if (nuevo.fin) {
    return nuevo; // la partida ya terminó: nada cambia
  }

  // El tiempo y la velocidad de caída suben; los puntos suben con el tiempo.
  nuevo.tiempo += dt;
  nuevo.velocidad = CONFIG.objetoVelocidadInicial + CONFIG.aceleracion * nuevo.tiempo;
  nuevo.puntos += CONFIG.puntosPorSegundo * dt;

  // Mueve la nave con las teclas, sin salirse del canvas.
  if (teclas.izquierda) { nuevo.nave.x -= CONFIG.naveVelocidad * dt; }
  if (teclas.derecha) { nuevo.nave.x += CONFIG.naveVelocidad * dt; }
  if (nuevo.nave.x < 0) { nuevo.nave.x = 0; }
  if (nuevo.nave.x + nuevo.nave.ancho > nuevo.ancho) {
    nuevo.nave.x = nuevo.ancho - nuevo.nave.ancho;
  }

  // Crea un objeto nuevo cuando toca.
  nuevo.proximoObjeto -= dt;
  if (nuevo.proximoObjeto <= 0) {
    var xObjeto = Math.random() * (nuevo.ancho - CONFIG.objetoAncho);
    nuevo.objetos.push({
      x: xObjeto,
      y: -CONFIG.objetoAlto, // empieza justo arriba, fuera de la vista
      ancho: CONFIG.objetoAncho,
      alto: CONFIG.objetoAlto
    });
    nuevo.proximoObjeto = CONFIG.objetoIntervalo;
  }

  // Baja los objetos y comprueba si alguno toca la nave.
  var restantes = [];
  for (var i = 0; i < nuevo.objetos.length; i++) {
    var o = nuevo.objetos[i];
    o.y += nuevo.velocidad * dt;
    if (hayChoque(nuevo.nave, o)) {
      nuevo.fin = true;
      break;
    }
    if (o.y < nuevo.alto) {
      restantes.push(o); // solo se conserva si sigue dentro de la pantalla
    }
  }
  nuevo.objetos = restantes;

  return nuevo;
}

/* Lo que se expone para las pruebas y para quien amplíe el juego. */
window.Juego = {
  crearEstado: crearEstado,
  avanzar: avanzar,
  hayChoque: hayChoque
};

/* ============================ DIBUJO Y BUCLE ============================
 * De aquí para abajo no hay lógica del juego: solo se dibuja el estado y se
 * repite con requestAnimationFrame.
 */
(function () {
  var canvas = document.getElementById("juego");
  var ctx = canvas.getContext("2d");
  var estado = crearEstado(canvas.width, canvas.height);
  var teclas = { izquierda: false, derecha: false };
  var ultimoTiempo = 0;

  function dibujar(estado) {
    ctx.fillStyle = CONFIG.colorFondo;
    ctx.fillRect(0, 0, estado.ancho, estado.alto);

    ctx.fillStyle = CONFIG.colorNave;
    ctx.fillRect(estado.nave.x, estado.nave.y, estado.nave.ancho, estado.nave.alto);

    ctx.fillStyle = CONFIG.colorObjeto;
    for (var i = 0; i < estado.objetos.length; i++) {
      var o = estado.objetos[i];
      ctx.fillRect(o.x, o.y, o.ancho, o.alto);
    }

    ctx.fillStyle = CONFIG.colorTexto;
    ctx.font = "16px sans-serif";
    ctx.fillText("Puntos: " + Math.floor(estado.puntos), 8, 20);

    if (estado.fin) {
      ctx.font = "20px sans-serif";
      var mensaje = "Fin del juego · Pulsa espacio para empezar otra vez";
      var anchoTexto = ctx.measureText(mensaje).width;
      ctx.fillText(mensaje, (estado.ancho - anchoTexto) / 2, estado.alto / 2);
    }
  }

  function bucle(tiempoActual) {
    var dt = (tiempoActual - ultimoTiempo) / 1000;
    ultimoTiempo = tiempoActual;
    if (dt > 0.1) { dt = 0.1; } // evita saltos grandes al volver a la pestaña
    if (!estado.fin) {
      estado = avanzar(estado, dt, teclas);
    }
    dibujar(estado);
    requestAnimationFrame(bucle);
  }

  window.addEventListener("keydown", function (e) {
    if (e.key === "ArrowLeft" || e.key === "a" || e.key === "A") { teclas.izquierda = true; }
    if (e.key === "ArrowRight" || e.key === "d" || e.key === "D") { teclas.derecha = true; }
    if (e.key === " " || e.code === "Space") {
      if (estado.fin) {
        estado = crearEstado(canvas.width, canvas.height);
      }
    }
    // Evita que las flechas o el espacio muevan la página.
    if (["ArrowLeft", "ArrowRight", " "].indexOf(e.key) !== -1 || e.code === "Space") {
      e.preventDefault();
    }
  });

  window.addEventListener("keyup", function (e) {
    if (e.key === "ArrowLeft" || e.key === "a" || e.key === "A") { teclas.izquierda = false; }
    if (e.key === "ArrowRight" || e.key === "d" || e.key === "D") { teclas.derecha = false; }
  });

  requestAnimationFrame(bucle);
})();
