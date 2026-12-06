"""Arma puente/panel/index.html: los estilos del boceto aprobado + la plantilla con datos reales.
Así el diseño vive en un solo sitio (puente/panel/estilos.html) y el panel no se desvía de él.

  .venv\\Scripts\\python.exe scripts\\armar_panel.py
"""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
EXTRA = """
.buscar{background:var(--superficie);border:1px solid var(--line);color:var(--text);border-radius:9px;padding:9px 11px;flex:1;min-width:120px;font:inherit}
.mem{cursor:pointer}.mem:hover{border-color:var(--acento-borde)}.mem.sel{border-color:var(--purple);background:var(--acento-fondo-suave)}
.mem small+small{margin-top:4px;color:var(--texto-tenue)}
#memSubirCard.soltar{border-color:var(--purple);background:var(--acento-fondo-suave)}
.tag.ds{background:var(--info-fondo);color:var(--info)}.tag.oa{background:var(--ok-fondo-suave);color:var(--ok-claro)}
.diff span{display:block;white-space:pre-wrap}.diff .a{color:var(--ok-claro);background:var(--ok-fondo-suave)}.diff .d{color:var(--error-claro);background:var(--error-fondo-suave)}
.diff .h{color:var(--acento-claro)}.diff .m{color:var(--texto-tenue)}
#labCorridas .detail .card-head code{overflow-wrap:anywhere}
.logo{font-size:22px}
.pasos{display:flex;gap:6px;list-style:none;margin:12px 0 0;padding:0;flex-wrap:wrap;counter-reset:paso}
.pasos li{flex:1;min-width:90px;font-size:11px;color:var(--muted);background:var(--superficie);border:1px solid var(--line);border-radius:9px;padding:7px 10px;counter-increment:paso}
.pasos li::before{content:counter(paso) " · "}
.pasos li.hecho{color:var(--text);border-color:var(--acento-borde)}.pasos li.ahora{border-color:var(--yellow);color:var(--yellow)}
.pasos li.bien{border-color:var(--ok-borde);color:var(--ok-claro)}.pasos li.mal{border-color:var(--error-borde);color:var(--error-claro)}
.segmentado{display:inline-flex}.segmentado .btn{border-radius:0;margin-left:-1px}.segmentado .btn:first-child{border-radius:10px 0 0 10px}
.segmentado .btn:last-child{border-radius:0 10px 10px 0}.btn.activo{background:var(--superficie-hover);border-color:var(--purple)}
.casilla{display:inline-flex;align-items:center;gap:5px;cursor:pointer}
.marco-vista{background:var(--log-fondo);border:1px solid var(--line);border-radius:12px;padding:10px;margin-top:10px;display:flex;justify-content:center;overflow:auto}
#labVista{width:100%;height:600px;border:0;border-radius:8px;background:var(--lienzo);transition:width .2s}
@media (max-width:700px){#labVista{height:420px}}
.agent-info small.arreglo{color:var(--yellow);margin-top:4px}
.agent-info small a{color:var(--blue)}
input.llave{margin-top:8px;width:100%;font-family:Consolas,monospace}
/* Dónde está el trabajo (boceto_dev_productivo.html, aprobado 2026-10-26) */
.riel{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:12px 0 10px}
.estacion{border:1px solid var(--line);border-radius:12px;padding:9px 10px;position:relative;background:var(--superficie-profunda)}
.estacion b{display:block;font-size:12.5px}.estacion span{font-size:11px;color:var(--muted)}
.estacion.hecha{border-color:var(--ok-borde)}.estacion.hecha b{color:var(--green)}
.estacion.aqui{border-color:var(--purple);box-shadow:0 0 0 2px color-mix(in srgb, var(--acento) 20%, transparent) inset;background:var(--acento-fondo-suave)}
.estacion.aqui::after{content:"está aquí";position:absolute;top:-9px;right:10px;font-size:10px;background:var(--purple);color:var(--texto-etiqueta-acento);border-radius:6px;padding:1px 6px;font-weight:700}
.donde{display:flex;gap:10px;align-items:center;flex-wrap:wrap;background:var(--fondo);border:1px dashed var(--acento-borde);border-radius:10px;padding:9px 12px;font-size:12.5px}
.donde code{overflow-wrap:anywhere}
.banda{display:flex;gap:12px;align-items:center;justify-content:space-between;flex-wrap:wrap;background:var(--ok-fondo-suave);border:1px solid var(--ok-borde);border-radius:12px;padding:12px 14px;margin-bottom:10px}
.funcionando{display:flex;gap:10px;align-items:center;flex-wrap:wrap;background:var(--info-fondo);border:1px solid var(--info-borde);border-radius:12px;padding:10px 14px;margin-top:10px}
@media(max-width:760px){.riel{grid-template-columns:1fr 1fr}}
/* La oficinita (tablero #109): la página /oficina incrustada; en grande ocupa toda la ventana de la app */
.oficina-card{margin-bottom:14px}
.oficina-marco{display:block;width:100%;aspect-ratio:16/9;max-height:58vh;border:0;border-radius:12px;background:var(--fondo)}
.oficina-card.grande{position:fixed;inset:10px;z-index:60;display:flex;flex-direction:column;margin:0;box-shadow:var(--sombra-toast)}
.oficina-card.grande .oficina-marco{flex:1;max-height:none;aspect-ratio:auto}
/* Capa 2026-11-17 (skill diseno): jerarquía y profundidad; antes todo era la misma tarjeta plana */
.card{border-radius:16px;box-shadow:0 1px 0 color-mix(in srgb,var(--texto) 6%,transparent),0 10px 24px -18px color-mix(in srgb,var(--texto) 45%,transparent)}
.card-head h3{font-size:16px;letter-spacing:-.01em}
.stats .stat{position:relative;overflow:hidden;padding-top:18px;text-decoration:none;color:inherit;display:block}
.stats .stat::before{content:"";position:absolute;inset:0 0 auto 0;height:4px;background:var(--acento)}
.stats .stat .value{font-size:34px;font-weight:800;letter-spacing:-.02em}
.stats .stat .foot{min-height:2.4em}
.stats .s-curso::before{background:var(--ok)}.stats .s-hoy::before{background:var(--info)}
.stats .s-revisar::before{background:var(--texto-tenue)}.stats .s-quien::before{background:var(--acento-violeta)}
.stats .s-revisar.alerta::before{background:var(--aviso)}.stats .s-revisar.alerta .value{color:var(--aviso)}
.stats .s-revisar:hover{border-color:var(--acento-borde)}
.stats .s-revisar:focus-visible{outline:3px solid var(--acento);outline-offset:2px}
.titulo-bloque{font-size:15px;margin:22px 0 10px}
.approve.sugerencia{border-left:4px solid var(--info)}
.oficina-card .oficina-marco{background:transparent;box-shadow:inset 0 0 0 1px var(--borde)}

/* Estilo «8 bits» (Gemini, 2026-11-19): se elige en la cabecera; el clásico no cambia. data-estilo + data-tema. */
:root[data-estilo="8bit"]{--fondo:#13151a;--fondo-luz:#1a1d24;--superficie:#1c2028;--superficie-2:#262b36;--superficie-3:#2c3240;--superficie-hover:#313847;--superficie-profunda:#171a21;--borde:#363d4d;--borde-fuerte:#4a5366;--texto:#f2efe9;--texto-suave:#a6adbb;--texto-secundario:#c3c8d2;--texto-tenue:#8c93a3;--texto-activo:#ffffff;--acento:#f08a4b;--acento-fuerte:#e2733a;--sobre-acento:#13151a;--acento-fondo:#3a2a20;--acento-fondo-suave:#2a221d;--acento-borde:#8a5233;--acento-violeta:#f5b942;--acento-claro:#f6a774;--texto-etiqueta-acento:#13151a;--ok:#4cd48b;--aviso:#f5b942;--error:#ff7b72;--info:#79b8ff;--log-fondo:#0f1115;--sombra:3px 3px 0 #0a0b0e}
:root[data-estilo="8bit"][data-tema="dia"]{--fondo:#f4efe6;--fondo-luz:#ece5d8;--superficie:#fffcf7;--superficie-2:#e9e2d5;--superficie-3:#efe8dc;--superficie-hover:#e6dece;--superficie-profunda:#f1ebe0;--borde:#c9bfae;--borde-fuerte:#a99d88;--texto:#1c1a17;--texto-suave:#575148;--texto-secundario:#4a443c;--texto-tenue:#6d665b;--texto-activo:#1c1a17;--acento:#b83b24;--acento-fuerte:#9e3019;--sobre-acento:#ffffff;--acento-fondo:#f6dfd6;--acento-fondo-suave:#faece6;--acento-borde:#d99a86;--acento-violeta:#9c5a00;--acento-claro:#8f2e1b;--texto-etiqueta-acento:#ffffff;--ok:#1f7a4c;--aviso:#9c5a00;--error:#b3261e;--info:#1f5fbf;--log-fondo:#f1ebe0;--sombra:3px 3px 0 #c9bfae}
@media (prefers-color-scheme: light){:root[data-estilo="8bit"][data-tema="auto"]{--fondo:#f4efe6;--fondo-luz:#ece5d8;--superficie:#fffcf7;--superficie-2:#e9e2d5;--superficie-3:#efe8dc;--superficie-hover:#e6dece;--superficie-profunda:#f1ebe0;--borde:#c9bfae;--borde-fuerte:#a99d88;--texto:#1c1a17;--texto-suave:#575148;--texto-secundario:#4a443c;--texto-tenue:#6d665b;--texto-activo:#1c1a17;--acento:#b83b24;--acento-fuerte:#9e3019;--sobre-acento:#ffffff;--acento-fondo:#f6dfd6;--acento-fondo-suave:#faece6;--acento-borde:#d99a86;--acento-violeta:#9c5a00;--acento-claro:#8f2e1b;--texto-etiqueta-acento:#ffffff;--ok:#1f7a4c;--aviso:#9c5a00;--error:#b3261e;--info:#1f5fbf;--log-fondo:#f1ebe0;--sombra:3px 3px 0 #c9bfae}}
[data-estilo="8bit"] .card{border:2px solid var(--borde);border-radius:8px;box-shadow:3px 3px 0 var(--borde)}
[data-estilo="8bit"] .card-head h3,[data-estilo="8bit"] #pageTitle{letter-spacing:.02em}
[data-estilo="8bit"] nav button{border:2px solid transparent;border-radius:6px}
[data-estilo="8bit"] nav button.active{background:var(--acento);color:var(--sobre-acento);border-color:var(--texto);box-shadow:2px 2px 0 var(--texto)}
[data-estilo="8bit"] .btn{border-width:2px;border-radius:6px;box-shadow:2px 2px 0 var(--borde)}
[data-estilo="8bit"] .btn:active{transform:translate(2px,2px);box-shadow:none}
[data-estilo="8bit"] .stats .stat::before{height:6px}
[data-estilo="8bit"] .tag,[data-estilo="8bit"] .badge{border-radius:3px}
/* La idea memorable: la oficina dentro de un marco de cartucho con esquinas escalonadas */
[data-estilo="8bit"] .oficina-card .oficina-marco{border:6px solid var(--borde);border-radius:0;box-shadow:none;
  clip-path:polygon(0 8px,8px 8px,8px 0,calc(100% - 8px) 0,calc(100% - 8px) 8px,100% 8px,100% calc(100% - 8px),calc(100% - 8px) calc(100% - 8px),calc(100% - 8px) 100%,8px 100%,8px calc(100% - 8px),0 calc(100% - 8px))}
#elegirEstilo{font:inherit;font-size:13px;color:var(--texto);background:var(--superficie);border:1px solid var(--borde);border-radius:8px;padding:6px 8px}
/* Visor a toda la ventana (el mapa de un proyecto) */
.visor{position:fixed;inset:10px;z-index:70;display:flex;flex-direction:column;margin:0;box-shadow:var(--sombra-toast)}
.visor[hidden]{display:none}
.visor iframe{flex:1;width:100%;border:0;border-radius:10px;background:var(--fondo)}

/* Capa 2026-11-30 (skills diseno + criterio visual; bocetos de Gemini y ChatGPT juntados con el panel de siempre):
   papel cálido y cobalto, superficies planas con UNA sombra, dos radios, letra legible (nada esencial bajo 13 px),
   una acción principal («Pedir algo») y la oficinita como la idea memorable. Solo estilos y clases: los id y el JS
   del panel no cambian. El estilo «8 bits» manda encima con sus propios selectores. */
:root{--r-chico:10px;--r-grande:14px}
[hidden]{display:none!important}  /* .btn{display:inline-flex} le ganaba a hidden y aparecían botones ocultos */
body{font-size:15px;line-height:1.55}
code{font:13px "Cascadia Mono",Consolas,monospace}
.sub,.state,.footnote,.stat .label,.stat .foot,.side-bottom p,.page-head p,.brand p,.pill,.notice{font-size:13px}
.badge{font-size:12px;font-weight:600;padding:2px 8px}
.sidebar,.card{background:var(--superficie);border:1px solid var(--borde);border-radius:var(--r-grande);box-shadow:var(--sombra)}
.card{padding:24px}
.card-head{margin-bottom:16px}
.card h3,.card-head h3{font-size:17px;font-weight:600;letter-spacing:-.01em}
.logo{background:var(--acento);color:var(--sobre-acento);box-shadow:none;border-radius:12px;width:40px;height:40px}
.logo svg{width:24px;height:24px}
.brand h1{font-size:20px;font-weight:600;letter-spacing:-.01em}
.btn{min-height:40px;padding:8px 14px;border-radius:var(--r-chico);font-size:14px;font-weight:500;background:var(--superficie);border-color:var(--borde);color:var(--texto);
  display:inline-flex;align-items:center;justify-content:center;gap:8px;transition:background-color .15s cubic-bezier(.2,.8,.2,1),border-color .15s}
.btn:hover{background:var(--superficie-2)}
.btn.primary{background:var(--acento);border-color:var(--acento);color:var(--sobre-acento)}
.btn.primary:hover{background:color-mix(in srgb,var(--acento) 88%,var(--texto))}
.btn svg{width:18px;height:18px;flex-shrink:0}
.btn.activo{background:var(--superficie-2);border-color:var(--borde);font-weight:600}
.segmentado .btn{min-height:40px}
#pedirAlgo{font-weight:600;padding:8px 18px}
/* Barra lateral: grupos con nombre, iconos de un trazo, el activo con una barra de acento */
.sidebar{padding:12px}
.side-label{font-size:13px;font-weight:600;color:var(--texto-suave);padding:16px 12px 4px}
.side-label:first-child{padding-top:4px}
.nav{gap:2px}
.nav button{min-height:40px;padding:8px 12px;font-size:14px;color:var(--texto);border-radius:var(--r-chico);gap:12px}
.nav button:hover{background:var(--superficie-2)}
.nav button.active{background:var(--superficie-2);font-weight:600;box-shadow:inset 3px 0 var(--acento)}
.nav .ico{width:18px;height:18px;display:inline-grid;place-items:center;color:var(--texto-suave);font-size:0}
.nav .ico svg,.ico svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.nav button.active .ico{color:var(--acento)}
.side-bottom{background:var(--superficie-2);border:0;border-radius:var(--r-chico);padding:12px}
.side-bottom strong{font-size:13px}
/* Cabecera de la página */
.page-head{margin:0 0 24px;align-items:flex-end}
.eyebrow{font-size:13px;font-weight:500}
.page-head h2{font-size:30px;font-weight:600;letter-spacing:-.02em;line-height:1.2;text-wrap:balance}
/* Las cuatro cifras: planas; la que espera a la persona es la que se destaca */
.stats{gap:16px;margin-bottom:24px}
.stats .stat{padding:20px 24px}
.stats .stat::before{display:none}
.stats .stat .value{font-size:32px;font-weight:600;letter-spacing:-.02em;margin:8px 0 4px}
.stats .s-revisar .ir{display:none}
.stats .s-revisar.alerta{border:2px solid var(--acento);padding:19px 23px}
.stats .s-revisar.alerta::before{display:none}
.stats .s-revisar.alerta .value{color:var(--acento)}
.stats .s-revisar.alerta .ir{display:inline-flex;margin-top:8px;font-size:14px;font-weight:600;color:var(--acento)}
.grid2{gap:16px}
.section .card{margin-bottom:16px}
.oficina-card .oficina-marco{border-radius:var(--r-chico);max-height:52vh}
/* Recorrido de una tarea: cuatro pasos en palabras; lo técnico, plegado */
.recorrido{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;list-style:none;margin:4px 0 12px;padding:0}
.recorrido li{border-top:4px solid var(--borde);padding-top:8px;font-size:14px;color:var(--texto-suave)}
.recorrido li.hecho{border-color:var(--ok);color:var(--texto)}
.recorrido li.ahora{border-color:var(--acento);color:var(--texto);font-weight:600}
.tecnico{margin-top:16px}.tecnico summary{cursor:pointer;color:var(--texto-suave);font-size:13px}
.tecnico h4{margin:12px 0 6px;font-size:13px}.tecnico .logbox{max-height:220px}
#actividad .btn{margin-left:auto}
.fila{list-style:none;margin:0;padding:0;display:flex;flex-direction:column}
.fila li{display:flex;justify-content:space-between;gap:16px;padding:8px 0;border-bottom:1px solid var(--borde);font-size:14px}
.fila li:last-child{border-bottom:0}
.fila li>span:first-child{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.service,.agent{border-radius:var(--r-chico);padding:12px}
.empty{font-size:14px}
th,td{font-size:13px}
.notice{border-radius:var(--r-chico)}
@media(max-width:980px){
  .nav button{min-height:56px;font-size:12px;padding:8px 4px;gap:4px}
  .nav button.active{box-shadow:inset 0 -3px var(--acento)}
}
@media(max-width:580px){
  .card{padding:16px}.stats{gap:12px}.stats .stat{padding:16px}.stats .stat .value{font-size:26px}
  .page-head h2{font-size:24px}
  .stats .s-quien .value{font-size:17px!important;overflow-wrap:anywhere}
  .topmeta{width:100%}#pedirAlgo{flex:1}
}
@media(prefers-reduced-motion:reduce){*{transition:none!important;animation:none!important}}

/* Capa 2026-12-01 (boceto borradores/sistema_neutron.html, aprobado por el dueño): mismos nombres y secciones, un
   solo sistema. Letra: 13 etiqueta · 14 apoyo · 16 texto · 20 sección · 28 título · 36 cifra; nada esencial bajo 13.
   Botones: principal, normal y peligro (ok y danger son el normal con su color de texto). Una sola etiqueta de estado.
   El riel de cuatro paradas es la idea memorable. tests/test_sistema_visual.py vigila que no se desordene. */
.page-head h2{font-size:28px}
.card h3,.card-head h3{font-size:20px}
.approve h4{font-size:16px;font-weight:600}
.approve .why,.approve p{font-size:14px}
.service-info strong,.agent-info strong{font-size:15px;font-weight:600}
.service-info small,.agent-info small{font-size:13px;line-height:1.45}
.tag,.state,.badge{font-size:13px;font-weight:500;border-radius:6px;padding:3px 8px;line-height:1.3}
.badge{border-radius:11px;min-width:22px;text-align:center;background:var(--acento);color:var(--sobre-acento)}
td{font-size:14px}th{font-size:13px;font-weight:500}
.stats .stat .value{font-size:36px}
.btn.ok{background:var(--superficie);border-color:var(--borde);color:var(--ok);font-weight:600}
.btn.ok:hover{border-color:var(--ok);background:var(--superficie)}
.btn.danger{background:var(--superficie);border-color:var(--borde);color:var(--error)}
.btn.danger:hover{border-color:var(--error);background:var(--superficie)}
a.btn{text-decoration:none}
.approve{border-left-width:1px;border-radius:var(--r-grande);padding:20px 24px}
.notice{font-size:14px;color:var(--texto);border-color:var(--aviso-borde);background:var(--aviso-fondo-suave)}
/* Cabecera: un solo indicador de salud en vez de cuatro píldoras; el detalle, al pulsarlo */
.salud{display:inline-flex;align-items:center;gap:8px;min-height:40px;padding:0 14px;border-radius:var(--r-chico);border:1px solid var(--borde);
  background:var(--superficie);color:var(--texto);font:500 14px/1 inherit;cursor:pointer;position:relative}
.salud .punto{width:9px;height:9px;border-radius:50%;background:var(--ok)}
.salud.mal .punto{background:var(--error)}
.salud-lista{position:absolute;top:calc(100% + 6px);right:0;z-index:40;min-width:240px;background:var(--superficie);border:1px solid var(--borde);
  border-radius:var(--r-grande);box-shadow:var(--sombra);padding:8px;display:grid;gap:2px;text-align:left}
.salud-lista .pill{display:flex;align-items:center;gap:8px;border:0;background:none;padding:8px 10px;font-size:14px;border-radius:var(--r-chico)}
.salud-lista .pill .sub{margin-left:auto;font-size:12px}
.salud-titulo{display:block;padding:10px 10px 2px;border-top:1px solid var(--borde);margin-top:4px;font-size:12px}
#pills{position:relative}
.brand p{font-size:13px}
/* El aviso de servicios y la franja «En reposo» solo donde sirven: no se repiten en cada página */
body:not([data-pestana="resumen"]):not([data-pestana="doctor"]) #aviso{display:none}
body:not([data-pestana="resumen"]):not([data-pestana="ahora"]) #actividad[data-reposo="1"]{display:none}
#actividad{font-size:14px}
/* El riel: cuatro paradas unidas por una línea; hecha = punto lleno con visto, aquí = anillo */
.riel{display:grid;grid-template-columns:repeat(4,1fr);gap:0;margin:20px 0 16px}
.estacion,.estacion.hecha,.estacion.aqui{border:0;background:none;box-shadow:none;padding:34px 8px 0;text-align:center;border-radius:0;position:relative}
.estacion::before{content:"";position:absolute;top:0;left:50%;margin-left:-12px;width:24px;height:24px;border-radius:50%;
  border:2px solid var(--borde);background:var(--superficie);z-index:1;box-sizing:border-box}
.estacion::after,.estacion.aqui::after{content:"";position:absolute;top:11px;left:50%;right:auto;width:100%;height:2px;background:var(--borde);
  padding:0;border-radius:0;font-size:0;color:transparent}
.estacion:last-child::after{display:none}
.estacion.hecha::before{background:var(--acento);border-color:var(--acento)}
.estacion.hecha::after{background:var(--acento)}
.estacion.hecha b::before{content:"";position:absolute;top:7px;left:50%;margin-left:-5px;width:9px;height:5px;border-left:2px solid var(--sobre-acento);
  border-bottom:2px solid var(--sobre-acento);transform:rotate(-45deg);z-index:2}
.estacion.aqui::before{border-color:var(--acento);background:var(--acento);box-shadow:inset 0 0 0 5px var(--superficie)}
.estacion b{font-size:14px;font-weight:500;color:var(--texto-suave)}
.estacion.hecha b{color:var(--texto)}
.estacion.aqui b{color:var(--texto);font-weight:600}
.estacion span{font-size:13px}
.donde{font-size:14px;border-style:solid;border-color:var(--borde);background:var(--superficie-2);border-radius:var(--r-chico)}
/* El recorrido de una tarea con el mismo riel */
.recorrido{gap:0;margin:16px 0}
.recorrido li,.recorrido li.hecho,.recorrido li.ahora{border:0;padding:34px 6px 0;text-align:center;position:relative;font-size:14px}
.recorrido li::before{content:"";position:absolute;top:0;left:50%;margin-left:-12px;width:24px;height:24px;border-radius:50%;border:2px solid var(--borde);
  background:var(--superficie);z-index:1;box-sizing:border-box}
.recorrido li::after{content:"";position:absolute;top:11px;left:50%;width:100%;height:2px;background:var(--borde)}
.recorrido li:last-child::after{display:none}
.recorrido li.hecho::before{background:var(--acento);border-color:var(--acento)}
.recorrido li.hecho::after{background:var(--acento)}
.recorrido li.ahora::before{border-color:var(--acento);background:var(--acento);box-shadow:inset 0 0 0 5px var(--superficie)}
/* Un error explicado en palabras; lo técnico, plegado */
.explica{display:flex;gap:14px;padding:16px;border-radius:var(--r-chico);background:var(--superficie-2);margin:14px 0}
.explica>svg{width:20px;height:20px;flex:none;margin-top:2px;fill:none;stroke:var(--error);stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
.explica h4{margin:0 0 4px;font-size:16px;font-weight:600}
.explica p{margin:0;font-size:14px;color:var(--texto-suave)}
.explica pre{margin:10px 0 0;padding:10px;border-radius:var(--r-chico);background:var(--superficie);font:13px/1.5 "Cascadia Mono",Consolas,monospace;
  white-space:pre-wrap;overflow-wrap:anywhere;color:var(--texto-suave);max-height:200px;overflow:auto}
.explica .head-actions{margin-top:12px}
/* Primeros pasos (para quien no programa) */
#primeros .puede{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:24px 32px}
#primeros .puede>div{display:flex;gap:12px}
#primeros .puede svg,#primeros .nota svg{width:20px;height:20px;flex:none;margin-top:3px;fill:none;stroke:var(--acento);stroke-width:1.75;stroke-linecap:round;stroke-linejoin:round}
#primeros .puede h4,#primeros .paso h4{margin:0;font-size:16px;font-weight:600}
#primeros .puede p,#primeros .paso p{margin:2px 0 0;font-size:14px;color:var(--texto-suave)}
#primeros .pasos-lista{list-style:none;margin:0;padding:0;counter-reset:paso}
#primeros .paso{display:grid;grid-template-columns:32px minmax(0,1fr);gap:16px;padding:16px 0;border-top:1px solid var(--borde);counter-increment:paso;position:relative}
#primeros .paso:first-child{border-top:0}
#primeros .paso::before{content:counter(paso);width:32px;height:32px;border-radius:50%;border:1.5px solid var(--borde);display:grid;place-items:center;
  font-weight:600;font-size:14px;color:var(--texto-suave);box-sizing:border-box}
#primeros .paso.listo::before{content:"";background:var(--ok);border-color:var(--ok)}
#primeros .paso.listo::after{content:"";position:absolute;left:11px;top:27px;width:10px;height:6px;border-left:2px solid var(--superficie);
  border-bottom:2px solid var(--superficie);transform:rotate(-45deg)}
#primeros .paso .btn{margin-top:12px}
#primeros .paso.listo .btn{display:none}
#primeros .intro{max-width:68ch;color:var(--texto-suave);font-size:16px;margin:0}
#primeros .intro b{color:var(--texto);font-weight:500}
#primeros .pestanas{display:flex;gap:4px;border-bottom:1px solid var(--borde);margin:20px 0 8px}
#primeros .pestanas button{min-height:40px;padding:0 16px;border:0;background:none;color:var(--texto-suave);font-size:14px;font-weight:500;
  border-bottom:2px solid transparent;margin-bottom:-1px}
#primeros .pestanas button[aria-selected="true"]{color:var(--texto);border-bottom-color:var(--acento)}
#primeros table{min-width:0;margin-top:12px}
#primeros td .btn{min-height:36px;white-space:nowrap}
#primeros th{white-space:nowrap}
#primeros .nota{display:flex;gap:12px;font-size:14px;color:var(--texto-suave);margin-top:16px}
#primeros .nota svg{stroke:var(--ok)}
#primeros .campos{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 24px;margin:12px 0 0;padding:0;list-style:none}
#primeros .campos b{display:block;font-size:14px;font-weight:600}
#primeros .campos span{font-size:14px;color:var(--texto-suave)}
/* El logo (2026-12-06, variante A de Gemini elegida por el dueño): el átomo de línea fina del video de presentación.
   Las órbitas se dibujan al abrir, los electrones las recorren despacio (7,5-9,2 s), un destello naranja pasa de vez
   en cuando por la órbita horizontal y el núcleo late suave. Quieto si el sistema pide menos movimiento. El ícono de
   la app es la variante C (puente/panel/neutron-logo*.svg). Trazo de 15 unidades = ~1,4 px a 44 px. */
.logo{background:transparent;color:var(--texto);box-shadow:none;border:0;width:44px;height:44px}
.logo .atomo{width:44px;height:44px;overflow:visible}
.logo .orbita-trazo{fill:none;stroke:currentColor;stroke-opacity:.55;stroke-width:15;stroke-dasharray:920;stroke-dashoffset:920;
  animation:orbita-dibujo 1.15s cubic-bezier(.22,1,.36,1) forwards}
.logo .orbita-trazo.d2{animation-delay:.14s}.logo .orbita-trazo.d3{animation-delay:.28s}
@keyframes orbita-dibujo{to{stroke-dashoffset:0}}
.logo .orbita-brillo{fill:none;stroke:var(--acento);stroke-width:17;stroke-linecap:round;stroke-dasharray:46 874;stroke-dashoffset:920;
  opacity:0;animation:orbita-brillo 9s ease-in-out infinite}
@keyframes orbita-brillo{0%,62%{stroke-dashoffset:920;opacity:0}70%{opacity:1}92%{stroke-dashoffset:0;opacity:0}100%{stroke-dashoffset:0;opacity:0}}
.logo .electron{fill:currentColor}.logo .electron.acento{fill:var(--acento)}
.logo .anillo{fill:none;stroke:currentColor;stroke-opacity:.7;stroke-width:13}
.logo .nucleo{fill:var(--acento);transform-box:fill-box;transform-origin:center;animation:nucleo-late 4.6s ease-in-out infinite}
@keyframes nucleo-late{0%,100%{transform:scale(1)}50%{transform:scale(1.09)}}
@media (prefers-reduced-motion: reduce){.logo .orbita-trazo{stroke-dashoffset:0;animation:none}
  .logo .nucleo{animation:none}.logo .orbita-brillo{display:none}}
/* Estilo «Compacto» (2026-12-04, boceto borradores/boceto_densidad_gemini.html aprobado por el dueño; skill
   densidad-y-profundidad): cabe en un portátil de 1366 px y no se ve plano. Los mismos 12 colores: la escalera de
   superficies sale de ellos con color-mix. De día, la mitad del teñido (en el boceto el papel salía rosado). */
:root[data-estilo="denso"]{
  --d-hondo:color-mix(in srgb,var(--fondo) 95%,var(--acento));--d-fondo:color-mix(in srgb,var(--fondo) 97%,var(--acento));
  --d-s1:color-mix(in srgb,var(--superficie) 96%,var(--acento));--d-s2:color-mix(in srgb,var(--superficie) 91%,var(--acento));
  --d-elevada:color-mix(in srgb,var(--superficie) 86%,var(--acento));
  --d-borde:color-mix(in srgb,var(--acento) 14%,transparent);--d-borde-fuerte:color-mix(in srgb,var(--acento) 28%,transparent);
  --d-sombra:0 12px 28px -12px rgba(0,0,0,.55);
  --d-luz:radial-gradient(900px 420px at 82% -8%,color-mix(in srgb,var(--acento) 9%,transparent),transparent 70%)}
:root[data-estilo="denso"][data-tema="dia"]{
  --d-hondo:color-mix(in srgb,var(--fondo) 96%,var(--acento));--d-fondo:color-mix(in srgb,var(--fondo) 98%,var(--acento));
  --d-s1:color-mix(in srgb,var(--superficie) 99%,var(--acento));--d-s2:color-mix(in srgb,var(--superficie) 96%,var(--acento));
  --d-elevada:var(--superficie);
  --d-sombra:0 10px 26px -10px color-mix(in srgb,var(--acento) 16%,rgba(28,22,16,.14));
  --d-luz:radial-gradient(960px 440px at 84% -6%,color-mix(in srgb,var(--acento) 6%,transparent),transparent 72%)}
@media (prefers-color-scheme: light){:root[data-estilo="denso"][data-tema="auto"]{
  --d-hondo:color-mix(in srgb,var(--fondo) 96%,var(--acento));--d-fondo:color-mix(in srgb,var(--fondo) 98%,var(--acento));
  --d-s1:color-mix(in srgb,var(--superficie) 99%,var(--acento));--d-s2:color-mix(in srgb,var(--superficie) 96%,var(--acento));
  --d-elevada:var(--superficie);
  --d-sombra:0 10px 26px -10px color-mix(in srgb,var(--acento) 16%,rgba(28,22,16,.14));
  --d-luz:radial-gradient(960px 440px at 84% -6%,color-mix(in srgb,var(--acento) 6%,transparent),transparent 72%)}}
/* Densidad: letra y espacios fluidos (~13,5 px en 1366, ~15 px en 1920); los botones siguen en 40 px de alto. */
[data-estilo="denso"] body{font-size:clamp(13px,10.1px + .255vw,15px);background:var(--d-luz),var(--d-fondo);background-attachment:fixed}
[data-estilo="denso"] .sub,[data-estilo="denso"] .state,[data-estilo="denso"] .footnote,[data-estilo="denso"] .stat .label,
[data-estilo="denso"] .stat .foot,[data-estilo="denso"] .page-head p,[data-estilo="denso"] .pill{font-size:clamp(12px,11px + .1vw,13px)}
[data-estilo="denso"] .card{padding:clamp(14px,1.25vw,22px)}
[data-estilo="denso"] .section .card{margin-bottom:clamp(10px,.9vw,15px)}
[data-estilo="denso"] .stats{gap:clamp(10px,.9vw,15px);margin-bottom:clamp(14px,1.25vw,22px)}
[data-estilo="denso"] .stats .stat{padding:clamp(12px,1vw,18px) clamp(14px,1.25vw,22px)}
[data-estilo="denso"] .page-head h2{font-size:clamp(22px,1.32rem + .45vw,27px)}
[data-estilo="denso"] .card-head h3{font-size:clamp(14px,13px + .25vw,17px)}
[data-estilo="denso"] .nav button{padding:6px 10px;font-size:clamp(13px,12px + .12vw,14px)}
[data-estilo="denso"] .grid2{gap:clamp(10px,.9vw,15px)}
/* Profundidad: escalera de superficies, bordes del acento y una sola sombra en lo que está arriba. */
[data-estilo="denso"] .sidebar,[data-estilo="denso"] .card{background:var(--d-s1);border-color:var(--d-borde);box-shadow:none}
[data-estilo="denso"] .card .card,[data-estilo="denso"] .service,[data-estilo="denso"] .agent,[data-estilo="denso"] .side-bottom,
[data-estilo="denso"] .estacion,[data-estilo="denso"] .approve{background:var(--d-s2);border-color:var(--d-borde)}
[data-estilo="denso"] .logbox,[data-estilo="denso"] textarea,[data-estilo="denso"] input:not([type=checkbox]):not([type=radio]),
[data-estilo="denso"] select,[data-estilo="denso"] .buscar{background:var(--d-hondo);border-color:var(--d-borde)}
[data-estilo="denso"] .nav button.active{background:var(--d-elevada);border:1px solid var(--d-borde-fuerte);box-shadow:none}
[data-estilo="denso"] .stats .stat{background:var(--d-s1);box-shadow:none}
[data-estilo="denso"] .stats .stat::before{height:2px;opacity:.85}
[data-estilo="denso"] .stats .stat .value{font-size:clamp(28px,1.65rem + .7vw,36px);font-weight:300;font-variant-numeric:tabular-nums;letter-spacing:-.01em}
[data-estilo="denso"] .stats .stat .label{font-weight:600}
[data-estilo="denso"] #actividad{background:var(--d-s2)}
/* Lo memorable: el riel. La parada actual sube un nivel, con la sombra y un pulso sereno. */
[data-estilo="denso"] .estacion.aqui{background:var(--d-elevada);border-color:var(--acento);box-shadow:var(--d-sombra)}
[data-estilo="denso"] .estacion.aqui b::before{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--acento);
  margin-right:6px;vertical-align:middle;animation:denso-pulso 2.4s ease-in-out infinite}
@keyframes denso-pulso{0%,100%{box-shadow:0 0 0 0 color-mix(in srgb,var(--acento) 45%,transparent)}50%{box-shadow:0 0 0 5px transparent}}
@media (prefers-reduced-motion: reduce){[data-estilo="denso"] .estacion.aqui b::before{animation:none}}
"""

boceto = (RAIZ / "puente" / "panel" / "estilos.html").read_text(encoding="utf-8")
estilo = re.search(r"<style>.*?</style>", boceto, re.S).group(0).replace("</style>", EXTRA + "</style>")
plantilla = (RAIZ / "puente" / "panel" / "plantilla.html").read_text(encoding="utf-8")
(RAIZ / "puente" / "panel" / "index.html").write_text(plantilla.replace("/*ESTILO*/", estilo), encoding="utf-8")
print("puente/panel/index.html listo")
