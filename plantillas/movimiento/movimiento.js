/*!
 * Mov — movimiento determinista para Neutron.
 *
 * Todo aquí es función pura de t (segundos): el mismo t dibuja el mismo cuadro.
 * No hay timers, ni CSS animation, ni requestAnimationFrame: quien dibuja llama
 * Mov.* en cada cuadro y listo. Sirve para el contrato de animación de
 * puente/html_a_video.py (neutronDuracion + neutronSeek).
 *
 * Uso: <script src="movimiento.js"></script>  →  window.Mov
 */
(function (global) {
  "use strict";

  var PI = Math.PI;

  /* ------------------------------------------------------------------ */
  /* Utilidades                                                          */
  /* ------------------------------------------------------------------ */

  function limitar(v, a, b) {
    return v < a ? a : v > b ? b : v;
  }

  function mezclar(a, b, k) {
    return a + (b - a) * k;
  }

  function redondear(v, decimales) {
    var f = Math.pow(10, decimales == null ? 2 : decimales);
    return Math.round(v * f) / f;
  }

  /** Número corto y estable para meter en un style="...". */
  function n(v, decimales) {
    var r = redondear(v, decimales == null ? 2 : decimales);
    return String(r === 0 ? 0 : r);
  }

  function escapar(texto) {
    return String(texto)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  /** Convierte {clipPath: '...', opacity: 0.4} en "clip-path:...;opacity:0.4". */
  function css(estilo) {
    if (!estilo) return "";
    var partes = [];
    for (var clave in estilo) {
      if (!Object.prototype.hasOwnProperty.call(estilo, clave)) continue;
      var valor = estilo[clave];
      if (valor == null || valor === false) continue;
      var propiedad = clave.replace(/[A-Z]/g, function (letra) {
        return "-" + letra.toLowerCase();
      });
      partes.push(propiedad + ":" + valor);
    }
    return partes.join(";");
  }

  /* ------------------------------------------------------------------ */
  /* Easings: x en 0..1 → y (puede pasarse de 1 en back/elastic/spring)  */
  /* ------------------------------------------------------------------ */

  function lineal(x) {
    return x;
  }

  function suave(x) {
    return x * x * (3 - 2 * x);
  }

  function cubicIn(x) {
    return x * x * x;
  }

  function cubicOut(x) {
    var u = 1 - x;
    return 1 - u * u * u;
  }

  function cubicInOut(x) {
    return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
  }

  function quartIn(x) {
    return x * x * x * x;
  }

  function quartOut(x) {
    var u = 1 - x;
    return 1 - u * u * u * u;
  }

  function quartInOut(x) {
    return x < 0.5 ? 8 * x * x * x * x : 1 - Math.pow(-2 * x + 2, 4) / 2;
  }

  function expoIn(x) {
    return x <= 0 ? 0 : Math.pow(2, 10 * x - 10);
  }

  function expoOut(x) {
    return x >= 1 ? 1 : 1 - Math.pow(2, -10 * x);
  }

  function expoInOut(x) {
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    return x < 0.5
      ? Math.pow(2, 20 * x - 10) / 2
      : (2 - Math.pow(2, -20 * x + 10)) / 2;
  }

  var C1 = 1.70158;

  function backIn(x) {
    return (C1 + 1) * x * x * x - C1 * x * x;
  }

  function backOut(x) {
    var u = x - 1;
    return 1 + (C1 + 1) * u * u * u + C1 * u * u;
  }

  function backInOut(x) {
    var c2 = C1 * 1.525;
    return x < 0.5
      ? (Math.pow(2 * x, 2) * ((c2 + 1) * 2 * x - c2)) / 2
      : (Math.pow(2 * x - 2, 2) * ((c2 + 1) * (x * 2 - 2) + c2) + 2) / 2;
  }

  /** Elástico suave: amortiguado y con un sobrepaso pequeño, no nervioso. */
  function elasticSuave(x) {
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    var fin = 1 - Math.exp(-6) * Math.cos(9);
    return (1 - Math.exp(-6 * x) * Math.cos(9 * x)) / fin;
  }

  /**
   * Resorte amortiguado calculado analíticamente (no simulado):
   *   y = 1 - e^(-ζωx)·(cos(ωd·x) + (ζω/ωd)·sin(ωd·x))
   * con ωd = ω·√(1-ζ²), normalizada para terminar exactamente en 1.
   */
  function spring(x, opciones) {
    if (x <= 0) return 0;
    if (x >= 1) return 1;
    var o = opciones || {};
    var zeta = o.amortiguacion == null ? 0.38 : o.amortiguacion;
    var w = o.frecuencia == null ? 8 : o.frecuencia;
    var wd = w * Math.sqrt(1 - zeta * zeta);
    function valor(k) {
      return 1 - Math.exp(-zeta * w * k) *
        (Math.cos(wd * k) + (zeta * w / wd) * Math.sin(wd * k));
    }
    return valor(x) / valor(1);
  }

  var easings = {
    lineal: lineal,
    suave: suave,
    cubicIn: cubicIn,
    cubicOut: cubicOut,
    cubicInOut: cubicInOut,
    quartIn: quartIn,
    quartOut: quartOut,
    quartInOut: quartInOut,
    expoIn: expoIn,
    expoOut: expoOut,
    expoInOut: expoInOut,
    backIn: backIn,
    backOut: backOut,
    backInOut: backInOut,
    elasticSuave: elasticSuave,
    spring: spring
  };

  // Alias cortos y cómodos de leer.
  easings.cubic = cubicInOut;
  easings.quart = quartInOut;
  easings.expo = expoInOut;
  easings.back = backOut;
  easings.entrada = cubicOut;
  easings.salida = cubicIn;

  /** Acepta una función, un nombre de easing o nada; siempre devuelve función. */
  function easing(nombreOFuncion) {
    if (typeof nombreOFuncion === "function") return nombreOFuncion;
    if (typeof nombreOFuncion === "string" && easings[nombreOFuncion]) {
      return easings[nombreOFuncion];
    }
    return lineal;
  }

  /** Muestrea un easing en n+1 puntos (para dibujar su curva). */
  function muestrear(nombreOFuncion, n) {
    var f = easing(nombreOFuncion);
    var total = n == null ? 32 : n;
    var puntos = [];
    for (var i = 0; i <= total; i++) puntos.push(f(i / total));
    return puntos;
  }

  /* ------------------------------------------------------------------ */
  /* Tiempo                                                              */
  /* ------------------------------------------------------------------ */

  /** Progreso 0..1 del intervalo [inicio, inicio+duracion] en el instante t. */
  function avance(t, inicio, duracion) {
    var ini = inicio || 0;
    var dur = duracion == null ? 1 : duracion;
    if (dur <= 0) return t >= ini ? 1 : 0;
    return limitar((t - ini) / dur, 0, 1);
  }

  /**
   * interpolar(t, t0, t1, a, b, easing) → número entre a y b.
   * Antes de t0 vale a; después de t1 vale b; en medio, a→b con el easing.
   */
  function interpolar(t, t0, t1, a, b, nombreEasing) {
    var p = easing(nombreEasing)(avance(t, t0, t1 - t0));
    return mezclar(a, b, p);
  }

  /**
   * escalonar(indice, paso, base) → segundo en que arranca ese elemento.
   * Cada índice entra `paso` segundos después del anterior.
   */
  function escalonar(indice, paso, base) {
    var p = paso == null ? 0.08 : paso;
    var b = base || 0;
    return b + indice * p;
  }

  /**
   * timeline(pistas, t) → {propiedad: valor}.
   * pista = {inicio, fin, propiedad, desde, hasta, easing}
   * Evaluado de forma determinista para t. Si hay varias pistas para una
   * misma propiedad, las agrupa y calcula el valor correcto en t.
   */
  function timeline(pistas, t) {
    var salida = {};
    if (!pistas || !pistas.length) return salida;

    // Agrupar por propiedad
    var porPropiedad = {};
    for (var i = 0; i < pistas.length; i++) {
      var p = pistas[i];
      if (!p || !p.propiedad) continue;
      if (!porPropiedad[p.propiedad]) porPropiedad[p.propiedad] = [];
      porPropiedad[p.propiedad].push(p);
    }

    // Calcular cada propiedad independientemente
    for (var prop in porPropiedad) {
      if (!Object.prototype.hasOwnProperty.call(porPropiedad, prop)) continue;
      var lista = porPropiedad[prop];
      lista.sort(function (a, b) { return a.inicio - b.inicio; });

      var primer = lista[0];
      var ultimo = lista[lista.length - 1];

      if (t <= primer.inicio) {
        salida[prop] = primer.desde == null ? 0 : primer.desde;
        continue;
      }
      if (t >= ultimo.fin) {
        salida[prop] = ultimo.hasta == null ? (ultimo.desde == null ? 0 : ultimo.desde) : ultimo.hasta;
        continue;
      }

      var asignado = false;
      for (var k = 0; k < lista.length; k++) {
        var pista = lista[k];
        var desde = pista.desde == null ? 0 : pista.desde;
        var hasta = pista.hasta == null ? desde : pista.hasta;

        if (t >= pista.inicio && t <= pista.fin) {
          salida[prop] = interpolar(t, pista.inicio, pista.fin, desde, hasta, pista.easing);
          asignado = true;
          break;
        }
        if (k < lista.length - 1) {
          var siguiente = lista[k + 1];
          if (t > pista.fin && t < siguiente.inicio) {
            salida[prop] = hasta;
            asignado = true;
            break;
          }
        }
      }
      if (!asignado) {
        salida[prop] = ultimo.hasta != null ? ultimo.hasta : ultimo.desde;
      }
    }

    return salida;
  }

  /* ------------------------------------------------------------------ */
  /* Tipografía cinética                                                 */
  /* ------------------------------------------------------------------ */

  /**
   * partir(texto, modo) → tokens.
   * modo "palabras" (por defecto): palabras, sin los espacios.
   * modo "letras": cada carácter (respeta emojis y acentos); los espacios son " ".
   */
  function partir(texto, modo) {
    var t = String(texto);
    if (modo === "letras") return Array.from(t);
    return t.split(/\s+/).filter(function (p) { return p.length > 0; });
  }

  function pintarTokens(tokens, modo, porToken) {
    var salida = [];
    var indice = 0;
    for (var i = 0; i < tokens.length; i++) {
      var token = tokens[i];
      if (/^\s+$/.test(token)) {
        salida.push(" ");
        continue;
      }
      if (modo !== "letras" && i > 0) salida.push(" ");
      salida.push(porToken(token, indice));
      indice++;
    }
    return salida.join("");
  }

  var BASE_TOKEN = "display:inline-block;will-change:transform,opacity;";

  /**
   * texto.subirFondo: cada palabra (o letra) sube y se funde, escalonada.
   * Devuelve HTML (spans con style en línea).
   */
  function subirFondo(texto, t, opciones) {
    var o = opciones || {};
    var modo = o.modo || "palabras";
    var inicio = o.inicio || 0;
    var paso = o.paso == null ? 0.07 : o.paso;
    var dur = o.duracion == null ? 0.7 : o.duracion;
    var distancia = o.distancia == null ? 40 : o.distancia;
    var f = easing(o.easing || "cubicOut");
    var tokens = partir(texto, modo);
    return pintarTokens(tokens, modo, function (token, indice) {
      var p = f(avance(t, inicio + indice * paso, dur));
      return '<span style="' + BASE_TOKEN +
        "opacity:" + n(p) +
        ";transform:translateY(" + n((1 - p) * distancia) + "px)" +
        ';">' + escapar(token) + "</span>";
    });
  }

  /**
   * texto.desenfocar: entra desenfocado y se afina hasta nítido (funde también).
   */
  function desenfocar(texto, t, opciones) {
    var o = opciones || {};
    var modo = o.modo || "palabras";
    var inicio = o.inicio || 0;
    var paso = o.paso == null ? 0.05 : o.paso;
    var dur = o.duracion == null ? 0.85 : o.duracion;
    var desenfoque = o.desenfoque == null ? 14 : o.desenfoque;
    var f = easing(o.easing || "cubicOut");
    var tokens = partir(texto, modo);
    return pintarTokens(tokens, modo, function (token, indice) {
      var p = f(avance(t, inicio + indice * paso, dur));
      return '<span style="' + BASE_TOKEN +
        "opacity:" + n(p) +
        ";filter:blur(" + n((1 - p) * desenfoque) + "px)" +
        ";transform:translateY(" + n((1 - p) * (o.distancia == null ? 14 : o.distancia)) + "px)" +
        ";transform-origin:50% 50%" +
        ';">' + escapar(token) + "</span>";
    });
  }

  /**
   * texto.mascara: revela el texto dentro de una ventana (overflow hidden).
   * direccion: "arriba" (por defecto) o "izquierda".
   */
  function mascara(texto, t, opciones) {
    var o = opciones || {};
    var modo = o.modo || "palabras";
    var inicio = o.inicio || 0;
    var paso = o.paso == null ? 0.08 : o.paso;
    var dur = o.duracion == null ? 0.75 : o.duracion;
    var f = easing(o.easing || "quartOut");
    var direccion = o.direccion || "arriba";
    var tokens = partir(texto, modo);
    return pintarTokens(tokens, modo, function (token, indice) {
      var p = f(avance(t, inicio + indice * paso, dur));
      var desplazamiento = direccion === "izquierda"
        ? "translateX(" + n(-(1 - p) * 105) + "%)"
        : "translateY(" + n((1 - p) * 108) + "%)";
      return '<span style="display:inline-block;overflow:hidden;vertical-align:bottom;' +
        'padding-bottom:0.08em;margin-bottom:-0.08em;">' +
        '<span style="' + BASE_TOKEN + "transform:" + desplazamiento +
        ';">' + escapar(token) + "</span></span>";
    });
  }

  /**
   * texto.maquina: escribe carácter a carácter desde t, con cursor que parpadea
   * calculado desde t (no con CSS). cursor:false lo apaga.
   */
  function maquina(texto, t, opciones) {
    var o = opciones || {};
    var inicio = o.inicio || 0;
    var cps = o.cps == null ? 18 : o.cps;
    var caracteres = Array.from(String(texto));
    var visibles = Math.floor(limitar((t - inicio) * cps, 0, caracteres.length));
    var cuerpo = caracteres.slice(0, visibles).join("");
    var cursor = "";
    if (o.cursor !== false) {
      var encendido = t >= inicio && Math.floor((t - inicio) * (o.parpadeo || 2)) % 2 === 0;
      var color = o.colorCursor || "#f08a4b";
      cursor = '<span style="display:inline-block;width:0.5em;height:1.05em;vertical-align:-0.12em;' +
        "margin-left:0.06em;background:" + color + ";opacity:" + (encendido ? 1 : 0) +
        ';"></span>';
    }
    return escapar(cuerpo).replace(/\n/g, "<br>") + cursor;
  }

  var texto = {
    partir: partir,
    subirFondo: subirFondo,
    desenfocar: desenfocar,
    mascara: mascara,
    maquina: maquina
  };

  /* ------------------------------------------------------------------ */
  /* Cámara y parallax                                                   */
  /* ------------------------------------------------------------------ */

  /**
   * camara.aplicar({zoom, x, y, rotacion, origen}) → {transform, transformOrigin}.
   * Se pone en el contenedor de la escena.
   */
  function aplicarCamara(estado) {
    var e = estado || {};
    var zoom = e.zoom == null ? 1 : e.zoom;
    var x = e.x || 0;
    var y = e.y || 0;
    var giro = e.rotacion || 0;
    return {
      transform: "translate3d(" + n(x) + "px," + n(y) + "px,0) rotate(" + n(giro) +
        "deg) scale(" + n(zoom) + ")",
      transformOrigin: e.origen || "50% 50%"
    };
  }

  /** Igual que aplicarCamara pero devuelve el style="..." listo. */
  function estiloCamara(estado) {
    return css(aplicarCamara(estado));
  }

  /**
   * camara.capa(profundidad, estado, opciones) → {transform, zIndex}.
   * profundidad 0 = fondo lejano (se mueve poco), 1 = primer plano (se mueve más).
   * opciones: {t, deriva, velocidad}
   */
  function capaCamara(profundidad, estado, opciones) {
    var o = opciones || {};
    var e = estado || {};
    var d = limitar(profundidad == null ? 0.5 : profundidad, 0, 1);
    var t = o.t || 0;
    var velocidad = o.velocidad == null ? 0.55 : o.velocidad;
    var deriva = o.deriva == null ? 0 : o.deriva;
    var zoom = e.zoom == null ? 1 : e.zoom;
    var x = -(e.x || 0) * (1 - d) + Math.sin(t * velocidad + d * 4.1) * deriva;
    var y = -(e.y || 0) * (1 - d) + Math.cos(t * velocidad * 0.8 + d * 2.3) * deriva * 0.7;
    var escala = 1 + (zoom - 1) * d;
    return {
      transform: "translate3d(" + n(x) + "px," + n(y) + "px,0) scale(" + n(escala) + ")",
      zIndex: Math.round(d * 100)
    };
  }

  var camara = {
    aplicar: aplicarCamara,
    estilo: estiloCamara,
    capa: capaCamara
  };

  /* ------------------------------------------------------------------ */
  /* Transiciones entre escenas                                          */
  /* ------------------------------------------------------------------ */

  function _progreso(t, opciones) {
    var o = opciones || {};
    var dur = o.duracion == null ? 0.8 : o.duracion;
    return easing(o.easing || "cubicInOut")(avance(t, o.inicio || 0, dur));
  }

  /** Barrido: la entrante se revela con clip-path (izquierda/derecha/arriba/abajo). */
  function barrer(t, opciones) {
    var o = opciones || {};
    var p = _progreso(t, o);
    var direccion = o.direccion || "izquierda";
    var resto = n((1 - p) * 100);
    var entrante = {};
    if (direccion === "derecha") entrante.clipPath = "inset(0 0 0 " + resto + "%)";
    else if (direccion === "arriba") entrante.clipPath = "inset(" + resto + "% 0 0 0)";
    else if (direccion === "abajo") entrante.clipPath = "inset(0 0 " + resto + "% 0)";
    else entrante.clipPath = "inset(0 " + resto + "% 0 0)";
    entrante.opacity = 1;
    return {
      progreso: p,
      saliente: { opacity: n(1 - 0.35 * p), transform: "scale(" + n(1 + 0.04 * p) + ")" },
      entrante: entrante
    };
  }

  /** Zoom a través: la saliente se acerca y se desenfoca; la entrante llega desde lejos. */
  function zoomATraves(t, opciones) {
    var p = _progreso(t, opciones);
    return {
      progreso: p,
      saliente: {
        opacity: n(1 - p),
        transform: "scale(" + n(1 + 1.1 * p) + ")",
        filter: "blur(" + n(10 * p) + "px)"
      },
      entrante: {
        opacity: n(p),
        transform: "scale(" + n(0.72 + 0.28 * p) + ")",
        filter: "blur(" + n(16 * (1 - p)) + "px)"
      }
    };
  }

  /** Deslizamiento apilado: la saliente sube y se encoge; la entrante empuja desde abajo. */
  function deslizarApilado(t, opciones) {
    var p = _progreso(t, opciones);
    return {
      progreso: p,
      saliente: {
        opacity: n(1 - 0.45 * p),
        transform: "translate3d(0," + n(-8 * p) + "%,0) scale(" + n(1 - 0.06 * p) + ")"
      },
      entrante: {
        opacity: 1,
        transform: "translate3d(0," + n((1 - p) * 100) + "%,0) scale(1)",
        boxShadow: "0 -24px 60px rgba(0,0,0," + n(0.55 * p) + ")"
      }
    };
  }

  /**
   * Rejilla de bloques: cubos que entran en cascada, tapan y se van revelando.
   * Devuelve también `bloques`: [{fila, columna, x, y, ancho, alto, opacidad}] en %.
   */
  function rejilla(t, opciones) {
    var o = opciones || {};
    var p = _progreso(t, o);
    var filas = o.filas || 6;
    var columnas = o.columnas || 4;
    function rampa(v, a, b) {
      return limitar((v - a) / (b - a), 0, 1);
    }
    var bloques = [];
    var total = filas + columnas - 2 || 1;
    for (var f = 0; f < filas; f++) {
      for (var c = 0; c < columnas; c++) {
        var d = limitar((f + c) / total, 0, 1);
        var aparece = d * 0.32;
        var desaparece = 0.58 + d * 0.24;
        var opacidad = Math.min(rampa(p, aparece, aparece + 0.14), 1 - rampa(p, desaparece, desaparece + 0.18));
        bloques.push({
          fila: f,
          columna: c,
          x: n((c * 100) / columnas),
          y: n((f * 100) / filas),
          ancho: n(100 / columnas),
          alto: n(100 / filas),
          opacidad: n(opacidad)
        });
      }
    }
    return {
      progreso: p,
      saliente: { opacity: p < 0.5 ? 1 : 0 },
      entrante: { opacity: 1 },
      bloques: bloques
    };
  }

  /** Fundido con desenfoque cruzado. */
  function fundidoDesenfoque(t, opciones) {
    var p = _progreso(t, opciones);
    return {
      progreso: p,
      saliente: {
        opacity: n(1 - p),
        filter: "blur(" + n(18 * p) + "px)",
        transform: "scale(" + n(1 + 0.03 * p) + ")"
      },
      entrante: {
        opacity: n(p),
        filter: "blur(" + n(18 * (1 - p)) + "px)",
        transform: "scale(" + n(1.02 - 0.02 * p) + ")"
      }
    };
  }

  var transiciones = {
    barrer: barrer,
    zoomATraves: zoomATraves,
    deslizarApilado: deslizarApilado,
    rejilla: rejilla,
    fundidoDesenfoque: fundidoDesenfoque
  };

  /* ------------------------------------------------------------------ */
  /* API pública                                                         */
  /* ------------------------------------------------------------------ */

  global.Mov = {
    version: "1.0.0",
    easings: easings,
    easing: easing,
    muestrear: muestrear,
    limitar: limitar,
    mezclar: mezclar,
    redondear: redondear,
    css: css,
    avance: avance,
    interpolar: interpolar,
    escalonar: escalonar,
    timeline: timeline,
    texto: texto,
    camara: camara,
    transiciones: transiciones,
    // Alias directos para conveniencia
    subirFondo: texto.subirFondo,
    desenfocar: texto.desenfocar,
    mascara: texto.mascara,
    maquina: texto.maquina,
    barrer: transiciones.barrer,
    zoomATraves: transiciones.zoomATraves,
    deslizarApilado: transiciones.deslizarApilado,
    rejilla: transiciones.rejilla,
    fundidoDesenfoque: transiciones.fundidoDesenfoque,
    aplicarCamara: camara.aplicar,
    estiloCamara: camara.estilo,
    capaCamara: camara.capa
  };
})(typeof window !== "undefined" ? window : this);
