"""La pantalla de carga de la app de escritorio: aparece apenas se abre Neutron, mientras arranca por detrás.

Antes la ventana salía solo al final (después de OneDrive, las skills, las memorias y OpenCode, que puede tardar un
minuto) y no se veía nada. Ahora la ventana nace con esta página: el átomo de Neutron girando, una barra que avanza
con cada paso del arranque y quién lo creó. El autor sale de la licencia (LICENSE), no del código: así la copia
pública lo muestra igual y no lleva el nombre escrito a mano.
"""

from __future__ import annotations

import html
import json
import re

from .config import RAIZ

# Cuánto avanza la barra al EMPEZAR cada paso de arranque.preparar (el último, OpenCode, es el que más tarda).
PASOS = {
    "version": ("Revisando la versión", 4),
    "onedrive": ("Trayendo tus memorias de OneDrive", 10),
    "proyectos": ("Buscando tus proyectos", 24),
    "git": ("Revisando git", 32),
    "conectar": ("Conectando con Claude Code, OpenCode y Codex", 42),
    "memorias": ("Sincronizando las memorias", 58),
    "opencode": ("Encendiendo OpenCode (la primera vez puede tardar un minuto)", 66),
    "panel": ("Abriendo tu panel", 94),
}


def autor() -> str:
    """El titular del copyright de la licencia («Copyright (c) 2026 Nombre»), o vacío si no está."""
    try:
        texto = (RAIZ / "LICENSE").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    m = re.search(r"Copyright\s*\(c\)\s*\d{4}\s+(.+)", texto, re.I)
    return m.group(1).strip() if m else ""


def version() -> str:
    """La versión instalada (VERSION.txt: «2026.12.28 bfcce95»); en la copia de desarrollo, vacío."""
    try:
        return (RAIZ / "VERSION.txt").read_text(encoding="utf-8").split()[0]
    except (OSError, IndexError):
        return ""


def js_avance(texto: str, porcentaje: int) -> str:
    """El JavaScript que mueve la barra (se llama con window.evaluate_js)."""
    return f"window.avance && window.avance({json.dumps(texto)}, {max(0, min(100, int(porcentaje)))})"


def js_error(texto: str) -> str:
    return f"window.fallo && window.fallo({json.dumps(texto)})"


def pagina() -> str:
    """La página completa, autocontenida (sin red ni archivos aparte): se carga con create_window(html=…)."""
    quien, cual = autor(), version()
    pie = " · ".join(x for x in (f"Creado por {html.escape(quien)}" if quien else "",
                                 f"Versión {html.escape(cual)}" if cual else "") if x)
    return PLANTILLA.replace("{{pie}}", pie or "Tus ayudantes de IA")


PLANTILLA = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>Neutron</title>
<style>
  :root { --fondo:#13151a; --superficie:#1c2028; --borde:#363d4d; --texto:#f2efe9; --suave:#a9a49b; --acento:#f08a4b; }
  * { box-sizing:border-box; margin:0; }
  html, body { height:100%; background:var(--fondo); color:var(--texto);
    font-family:"Segoe UI Variable Text","Segoe UI",system-ui,sans-serif; overflow:hidden; user-select:none; }
  main { height:100%; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:24px; }
  .atomo { width:168px; height:168px; }
  .orbitas { transform-origin:128px 128px; animation:girar 9s linear infinite; }
  .electron { animation:latir 1.6s ease-in-out infinite; transform-box:fill-box; transform-origin:center; }
  .electron.b { animation-delay:-.5s } .electron.c { animation-delay:-1s }
  h1 { font-size:36px; font-weight:600; letter-spacing:-.01em; }
  .lema { color:var(--suave); font-size:16px; margin-top:-16px; }
  .barra { width:min(420px, 80vw); height:6px; border-radius:3px; background:var(--superficie);
    border:1px solid var(--borde); overflow:hidden; }
  .lleno { height:100%; width:2%; border-radius:3px; background:var(--acento); transition:width .5s cubic-bezier(.2,.8,.2,1); }
  .paso { min-height:20px; font-size:14px; color:var(--suave); text-align:center; max-width:80vw; }
  .paso.error { color:#ff8a80; }
  footer { position:fixed; bottom:24px; width:100%; text-align:center; font-size:13px; color:var(--suave); }
  @keyframes girar { to { transform:rotate(360deg); } }
  @keyframes latir { 50% { transform:scale(1.35); } }
  @media (prefers-reduced-motion: reduce) { .orbitas, .electron { animation:none; } .lleno { transition:none; } }
</style></head>
<body><main role="status" aria-live="polite">
  <svg class="atomo" viewBox="0 0 256 256" aria-hidden="true">
    <rect x="10" y="10" width="236" height="236" rx="58" fill="#1c2028" stroke="#f2efe9" stroke-opacity=".1" stroke-width="2"/>
    <g class="orbitas">
      <g transform="translate(128,128)" fill="none" stroke="#f2efe9" stroke-opacity=".62" stroke-width="2.6">
        <ellipse rx="92" ry="36"/><ellipse rx="92" ry="36" transform="rotate(60)"/>
        <ellipse rx="92" ry="36" transform="rotate(120)"/>
      </g>
      <g transform="translate(128,128)">
        <circle class="electron" cx="92" cy="0" r="5.5" fill="#f08a4b"/>
        <circle class="electron b" cx="-46" cy="-79.7" r="4.8" fill="#f2efe9"/>
        <circle class="electron c" cx="-46" cy="79.7" r="4.8" fill="#f2efe9"/>
      </g>
    </g>
    <g transform="translate(128,128)" fill="none" stroke="#f2efe9" stroke-opacity=".62" stroke-width="2.4">
      <circle r="17"/></g>
    <circle cx="128" cy="128" r="10" fill="#f08a4b"/>
  </svg>
  <h1>Neutron</h1>
  <p class="lema">Tus ayudantes de IA</p>
  <div class="barra" role="progressbar" aria-label="Arranque de Neutron" aria-valuemin="0" aria-valuemax="100"
       aria-valuenow="2"><div class="lleno" id="lleno"></div></div>
  <p class="paso" id="paso">Arrancando…</p>
</main>
<footer>{{pie}}</footer>
<script>
  window.avance = function (texto, pct) {
    document.getElementById("lleno").style.width = Math.max(2, pct) + "%";
    document.querySelector(".barra").setAttribute("aria-valuenow", pct);
    var p = document.getElementById("paso"); p.textContent = texto; p.className = "paso";
  };
  window.fallo = function (texto) {
    var p = document.getElementById("paso"); p.textContent = texto; p.className = "paso error";
  };
</script></body></html>
"""
