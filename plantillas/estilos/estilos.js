/*!
 * Estilos — ayudantes de dibujo deterministas para Neutron.
 *
 * Texturas, trazos a mano, flechas, cotas e isométrico. Todo es función pura
 * de sus argumentos: la misma entrada produce exactamente la misma cadena SVG.
 * No hay azar ni reloj: el "temblor" sale de una semilla entera.
 *
 * Complementa a movimiento.js (window.Mov), que resuelve easings, cámara y
 * transiciones. Aquí no se repite nada de eso.
 *
 * Uso: <script src="estilos.js"></script>  →  window.Estilos
 */
(function (global) {
  "use strict";

  var PI = Math.PI;
  var TAU = PI * 2;
  var COS30 = Math.cos(PI / 6);
  var SIN30 = Math.sin(PI / 6);

  /* ------------------------------------------------------------------ */
  /* Utilidades                                                          */
  /* ------------------------------------------------------------------ */

  /** Número redondeado a 2 decimales, sin ceros de relleno, para SVG. */
  function n(v) {
    var r = Math.round(v * 100) / 100;
    if (r === 0) return "0";
    return String(r);
  }

  function opcion(opciones, clave, defecto) {
    if (!opciones || opciones[clave] === undefined || opciones[clave] === null) {
      return defecto;
    }
    return opciones[clave];
  }

  function limitar(v, a, b) {
    return v < a ? a : v > b ? b : v;
  }

  function escapar(texto) {
    return String(texto)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  /* ------------------------------------------------------------------ */
  /* Azar determinista                                                   */
  /* ------------------------------------------------------------------ */

  /** Generador mulberry32: misma semilla, misma secuencia en [0,1). */
  function semilla(nro) {
    var a = (nro | 0) >>> 0;
    return function () {
      a = (a + 0x6d2b79f5) >>> 0;
      var t = a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  /* ------------------------------------------------------------------ */
  /* Trazos a mano                                                       */
  /* ------------------------------------------------------------------ */

  /** Atributo `d` de un path que pasa cerca de los puntos, con temblor leve. */
  function trazoMano(puntos, opciones) {
    if (!puntos || puntos.length === 0) return "";
    var azar = semilla(opcion(opciones, "semilla", 1));
    var temblor = opcion(opciones, "temblor", 2.5);
    var pasos = Math.max(1, Math.round(opcion(opciones, "pasos", 6)));

    var d = "M" + n(puntos[0][0]) + "," + n(puntos[0][1]);

    for (var i = 1; i < puntos.length; i++) {
      var x0 = puntos[i - 1][0];
      var y0 = puntos[i - 1][1];
      var x1 = puntos[i][0];
      var y1 = puntos[i][1];

      for (var j = 1; j <= pasos; j++) {
        var t = j / pasos;
        var x = x0 + (x1 - x0) * t;
        var y = y0 + (y1 - y0) * t;

        // Los extremos de cada tramo quedan exactos; solo tiembla lo de en medio.
        if (j < pasos) {
          x += (azar() * 2 - 1) * temblor;
          y += (azar() * 2 - 1) * temblor;
        }

        d += "L" + n(x) + "," + n(y);
      }
    }

    return d;
  }

  /** Atributo `d` de un círculo dibujado a mano, con algo más de una vuelta. */
  function circuloMano(cx, cy, r, opciones) {
    var azar = semilla(opcion(opciones, "semilla", 1));
    var temblor = opcion(opciones, "temblor", 2);
    var vueltas = opcion(opciones, "vueltas", 1.08);
    var pasos = Math.max(2, Math.round(opcion(opciones, "pasos", 48)));
    var total = Math.max(2, Math.round(pasos * vueltas));

    var d = "";
    for (var i = 0; i <= total; i++) {
      var ang = (i / pasos) * TAU;
      var radio = r + (azar() * 2 - 1) * temblor;
      var x = cx + Math.cos(ang) * radio;
      var y = cy + Math.sin(ang) * radio;
      d += (i === 0 ? "M" : "L") + n(x) + "," + n(y);
    }

    return d;
  }

  /* ------------------------------------------------------------------ */
  /* Flechas                                                             */
  /* ------------------------------------------------------------------ */

  /** Cuerpo (cuadrática) y punta (dos segmentos abiertos) de una flecha. */
  function flechaCurva(x1, y1, x2, y2, opciones) {
    var curva = opcion(opciones, "curva", 0.25);
    var punta = opcion(opciones, "punta", 18);

    var dx = x2 - x1;
    var dy = y2 - y1;
    var largo = Math.sqrt(dx * dx + dy * dy);
    var ux, uy;
    if (largo < 1e-9) {
      ux = 1;
      uy = 0;
      largo = 1;
    } else {
      ux = dx / largo;
      uy = dy / largo;
    }

    // Control en el punto medio, desplazado en perpendicular curva×longitud.
    var mx = (x1 + x2) / 2;
    var my = (y1 + y2) / 2;
    var cx = mx + -uy * curva * largo;
    var cy = my + ux * curva * largo;

    var cuerpo =
      "M" + n(x1) + "," + n(y1) +
      "Q" + n(cx) + "," + n(cy) + " " + n(x2) + "," + n(y2);

    // Tangente al final de la curva: del control al extremo.
    var tx = x2 - cx;
    var ty = y2 - cy;
    var tl = Math.sqrt(tx * tx + ty * ty);
    if (tl < 1e-9) {
      tx = ux;
      ty = uy;
    } else {
      tx /= tl;
      ty /= tl;
    }

    var ang = Math.atan2(ty, tx);
    var abierto = 0.5;

    var ax1 = x2 - Math.cos(ang - abierto) * punta;
    var ay1 = y2 - Math.sin(ang - abierto) * punta;
    var ax2 = x2 - Math.cos(ang + abierto) * punta;
    var ay2 = y2 - Math.sin(ang + abierto) * punta;

    var flecha =
      "M" + n(x2) + "," + n(y2) + "L" + n(ax1) + "," + n(ay1) +
      "M" + n(x2) + "," + n(y2) + "L" + n(ax2) + "," + n(ay2);

    return { cuerpo: cuerpo, punta: flecha };
  }

  /* ------------------------------------------------------------------ */
  /* Progreso de un trazo                                                */
  /* ------------------------------------------------------------------ */

  /** Estilo para revelar un trazo: k=0 oculto, k=1 completo. */
  function progresoTrazo(longitud, k) {
    var avance = limitar(k, 0, 1);
    var resto = longitud * (1 - avance);
    return "stroke-dasharray:" + n(longitud) + ";stroke-dashoffset:" + n(resto);
  }

  /* ------------------------------------------------------------------ */
  /* Isométrico                                                          */
  /* ------------------------------------------------------------------ */

  /** Proyección isométrica de 30°: (x,y,z) → [px, py]. */
  function isoPunto(x, y, z, opciones) {
    var escala = opcion(opciones, "escala", 1);
    return [
      (x - y) * COS30 * escala,
      ((x + y) * SIN30 - z) * escala
    ];
  }

  function puntosCara(cara, opciones) {
    var partes = [];
    for (var i = 0; i < cara.length; i++) {
      var p = isoPunto(cara[i][0], cara[i][1], cara[i][2], opciones);
      partes.push(n(p[0]) + "," + n(p[1]));
    }
    return partes.join(" ");
  }

  /** Las tres caras visibles de un cubo como atributos `points` de polygon. */
  function isoCubo(x, y, z, ancho, fondo, alto, opciones) {
    var x2 = x + ancho;
    var y2 = y + fondo;
    var z2 = z + alto;

    return {
      arriba: puntosCara(
        [[x, y, z2], [x2, y, z2], [x2, y2, z2], [x, y2, z2]],
        opciones
      ),
      izquierda: puntosCara(
        [[x, y2, z], [x2, y2, z], [x2, y2, z2], [x, y2, z2]],
        opciones
      ),
      derecha: puntosCara(
        [[x2, y, z], [x2, y2, z], [x2, y2, z2], [x2, y, z2]],
        opciones
      )
    };
  }

  /* ------------------------------------------------------------------ */
  /* Cotas                                                               */
  /* ------------------------------------------------------------------ */

  /** Markup de una cota: línea desplazada, dos marcas y el texto en medio. */
  function cota(x1, y1, x2, y2, texto, opciones) {
    var desfase = opcion(opciones, "desfase", 24);

    var dx = x2 - x1;
    var dy = y2 - y1;
    var largo = Math.sqrt(dx * dx + dy * dy);
    var nx, ny;
    if (largo < 1e-9) {
      nx = 0;
      ny = 1;
    } else {
      nx = -dy / largo;
      ny = dx / largo;
    }

    var ax = x1 + nx * desfase;
    var ay = y1 + ny * desfase;
    var bx = x2 + nx * desfase;
    var by = y2 + ny * desfase;

    var marca = 5;
    var t1x = ax - nx * marca;
    var t1y = ay - ny * marca;
    var t2x = ax + nx * marca;
    var t2y = ay + ny * marca;
    var t3x = bx - nx * marca;
    var t3y = by - ny * marca;
    var t4x = bx + nx * marca;
    var t4y = by + ny * marca;

    var mx = (ax + bx) / 2;
    var my = (ay + by) / 2;

    return "<g class=\"cota\">" +
      "<line x1=\"" + n(ax) + "\" y1=\"" + n(ay) + "\" x2=\"" + n(bx) + "\" y2=\"" + n(by) + "\"/>" +
      "<line x1=\"" + n(t1x) + "\" y1=\"" + n(t1y) + "\" x2=\"" + n(t2x) + "\" y2=\"" + n(t2y) + "\"/>" +
      "<line x1=\"" + n(t3x) + "\" y1=\"" + n(t3y) + "\" x2=\"" + n(t4x) + "\" y2=\"" + n(t4y) + "\"/>" +
      "<text x=\"" + n(mx) + "\" y=\"" + n(my) + "\" text-anchor=\"middle\" dominant-baseline=\"middle\">" +
      escapar(texto) +
      "</text>" +
      "</g>";
  }

  /* ------------------------------------------------------------------ */
  /* Textura de ruido                                                    */
  /* ------------------------------------------------------------------ */

  /** `background-image` con un SVG de feTurbulence, codificado en la URL. */
  function ruido(semillaN, opciones) {
    var frecuencia = opcion(opciones, "frecuencia", 0.9);
    var opacidad = opcion(opciones, "opacidad", 0.06);

    var svg = "<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"200\" height=\"200\">" +
      "<filter id=\"ruido\">" +
      "<feTurbulence type=\"fractalNoise\" baseFrequency=\"" + n(frecuencia) +
      "\" numOctaves=\"4\" seed=\"" + n(semillaN) + "\"/>" +
      "</filter>" +
      "<rect width=\"200\" height=\"200\" filter=\"url(#ruido)\" opacity=\"" + n(opacidad) + "\"/>" +
      "</svg>";

    return "url(\"data:image/svg+xml," + encodeURIComponent(svg) + "\")";
  }

  global.Estilos = {
    semilla: semilla,
    trazoMano: trazoMano,
    circuloMano: circuloMano,
    flechaCurva: flechaCurva,
    progresoTrazo: progresoTrazo,
    isoPunto: isoPunto,
    isoCubo: isoCubo,
    cota: cota,
    ruido: ruido
  };
})(typeof window !== "undefined" ? window : this);
