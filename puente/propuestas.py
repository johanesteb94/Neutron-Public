"""Varias IAs, el mismo encargo, una comparación local (2026-12-03, tablero #161).

El dueño: «si GPT puede delegar en Neutron, tú también puedes usarlo: trabajos, código o bocetos que se pueden
comparar con otros de manera local… Gemini, DeepSeek y otros; esto debería ser visual».

- `lanzar`: el MISMO encargo a varios ejecutores (web/chatgpt, web/gemini, web/deepseek por el Navegador de
  asesores; o cualquier modelo de la escalera de OpenCode). Cada uno es una tarea normal, en su propia copia, con su
  verificación. Diferencia: NO baja de escalón si falla; si ChatGPT no sirvió, eso es justo lo que hay que ver.
- `comparar`: una página local con una columna por propuesta: quién, si pasó su verificación, cuánto cambió, cuánto
  tardó y gastó, lo que dijo, y la captura de su página (si dejó un HTML) tomada con el Edge del equipo, sin red.

Lo que gana se trae como cualquier tarea (integrar_tarea); las demás se descartan. Todo queda en datos/propuestas/.
"""

import base64
import json
import re
import time
from datetime import datetime
from pathlib import Path

from . import registro
from .config import DATOS

CARPETA = DATOS / "propuestas"
_ID = re.compile(r"^p\d{8}-\d{6}$")
MAXIMO = 4


def _ruta(pid: str) -> Path:
    if not _ID.match(pid or ""):
        raise ValueError(f"«{pid}» no es una comparación (se ven como p20261203-221500).")
    return CARPETA / f"{pid}.json"


def leer(pid: str) -> dict:
    ruta = _ruta(pid)
    if not ruta.is_file():
        raise ValueError(f"No hay una comparación {pid}.")
    return json.loads(ruta.read_text(encoding="utf-8"))


def todas() -> list[dict]:
    if not CARPETA.is_dir():
        return []
    return [json.loads(r.read_text(encoding="utf-8")) for r in sorted(CARPETA.glob("p*.json"), reverse=True)]


def de_tarea(tid: int) -> str:
    """La comparación a la que pertenece una tarea ('' si no es una propuesta). La escalera la consulta."""
    for p in todas():
        if any(x["tarea"] == tid for x in p["propuestas"]):
            return p["id"]
    return ""


def ejecutores(texto: str) -> list[str]:
    """«web/chatgpt, web/gemini» → lista limpia, sin repetidos, con un máximo."""
    lista = []
    for e in re.split(r"[,\s]+", texto or ""):
        e = e.strip()
        if e and e not in lista:
            lista.append(e)
    if len(lista) < 2:
        raise ValueError("Para comparar hacen falta al menos dos ejecutores, p. ej. «web/chatgpt, web/gemini».")
    if len(lista) > MAXIMO:
        raise ValueError(f"Como mucho {MAXIMO} a la vez: cada propuesta ocupa la fila del proyecto y su cupo.")
    return lista


def etiqueta(modelo: str) -> str:
    """Cómo se dice en pantalla quién hizo la propuesta."""
    if modelo.startswith("web/"):
        from .asesores_web import PLATAFORMAS
        plataforma = modelo.split("/", 1)[1]
        return f"{PLATAFORMAS.get(plataforma, {}).get('nombre', plataforma)} (web)"
    return modelo


def lanzar(ruta_repo: str, especificacion: str, titulo: str, lista: list[str]) -> dict:
    """Encola el mismo encargo una vez por ejecutor y guarda la comparación. Devuelve {id, propuestas}."""
    from . import cola, laboratorio
    CARPETA.mkdir(parents=True, exist_ok=True)
    pid = "p" + datetime.now().strftime("%Y%m%d-%H%M%S")
    while _ruta(pid).exists():
        time.sleep(1)
        pid = "p" + datetime.now().strftime("%Y%m%d-%H%M%S")
    con = registro.conectar()
    hechas = []
    datos = {"id": pid, "titulo": titulo, "creada": registro.ahora(), "repo": str(ruta_repo), "propuestas": hechas}
    for modelo in lista:
        tid = laboratorio.delegar_inicio(ruta_repo, especificacion, f"⚖ {titulo} · {etiqueta(modelo)}", modelo)
        t = registro.tarea(con, tid) or {}
        hechas.append({"tarea": tid, "pedido": modelo, "modelo": t.get("modelo") or modelo})
        datos["proyecto"] = t.get("proyecto") or ""
        # Se guarda antes de encolar: así la escalera ya sabe que esta tarea no baja de escalón.
        _ruta(pid).write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        cambio = "" if t.get("modelo") == modelo else f" (pedido {modelo}; sin cupo, empieza en {t.get('modelo')})"
        registro.evento(con, tid, f"⚖ propuesta de la comparación {pid}: no baja de escalón si falla{cambio}")
        cola.encolar(tid, datos["proyecto"], con=con)
    return datos


def _diff_lineas(diff: str) -> tuple[int, int]:
    mas = menos = 0
    for linea in (diff or "").splitlines():
        if linea.startswith("+") and not linea.startswith("+++"):
            mas += 1
        elif linea.startswith("-") and not linea.startswith("---"):
            menos += 1
    return mas, menos


def _minutos(t: dict, eventos: list | None = None) -> str:
    """Lo que trabajó el ejecutor («terminó en N s» de la bitácora); si no lo dice, de creada a terminada (eso
    incluye la espera en la fila: con dos propuestas, la segunda espera a la primera)."""
    for e in reversed(eventos or []):
        m = re.search(r"terminó en (\d+) s", e["texto"])
        if m:
            segundos = int(m.group(1))
            return f"{segundos} s" if segundos < 120 else f"{segundos / 60:.1f} min"
    try:
        ini = datetime.fromisoformat(t["creada"])
        fin = datetime.fromisoformat(t["terminada"]) if t.get("terminada") else None
    except (KeyError, TypeError, ValueError):
        return ""
    return f"{(fin - ini).total_seconds() / 60:.1f} min" if fin else "sigue"


def _captura(t: dict, con, capturar: bool) -> tuple[str, str]:
    """(ruta del HTML que dejó, captura PNG en base64) del primer artefacto HTML; ('', '') si no hay. Usa la
    captura que Neutron ya tomó al revisar la página (<nombre>-dia.png o <nombre>.png); si no hay, la toma."""
    from . import artefactos
    lista = registro.artefactos(con, t["id"])
    for a in lista:
        if a["tipo"] != "html":
            continue
        try:
            html = artefactos.resolver(t, a["ruta"], a["base"] or "tarea")
        except (ValueError, OSError):
            continue
        if not html.is_file():
            continue
        if not capturar:
            return str(html), ""
        stem = Path(a["ruta"]).stem
        for nombre in (f"{stem}-dia.png", f"{stem}.png"):
            hecha = next((x for x in lista if x["tipo"] == "imagen" and Path(x["ruta"]).name == nombre), None)
            if hecha:
                try:
                    png = artefactos.resolver(t, hecha["ruta"], hecha["base"] or "tarea")
                except (ValueError, OSError):
                    continue
                if png.is_file():
                    return str(html), base64.b64encode(png.read_bytes()).decode()
        from . import revisor_web
        r = revisor_web.revisar(html, CARPETA / "capturas" / f"t{t['id']}", tiempo_max_s=30)
        png = Path(r.get("captura") or "")
        return str(html), base64.b64encode(png.read_bytes()).decode() if png.is_file() else ""
    return "", ""


def resumen_de(x: dict, con, capturar: bool = True) -> dict:
    """Lo que se compara de una propuesta."""
    t = registro.tarea(con, x["tarea"]) or {"id": x["tarea"], "estado": "desaparecida"}
    corridas = registro.corridas(con, x["tarea"]) if t.get("estado") != "desaparecida" else []
    ultima = corridas[-1] if corridas else {}
    mas, menos = _diff_lineas(t.get("diff") or "")
    try:
        archivos = json.loads(t.get("archivos") or "[]")
    except ValueError:
        archivos = []
    html, png = _captura(t, con, capturar) if t.get("estado") != "desaparecida" else ("", "")
    return {"tarea": x["tarea"], "quien": etiqueta(t.get("modelo") or x["pedido"]), "pedido": x["pedido"],
            "estado": t.get("estado", ""), "verificacion": ultima.get("estado", "sin correr"),
            "verif_segundos": ultima.get("segundos"), "archivos": archivos, "mas": mas, "menos": menos,
            "tiempo": _minutos(t, registro.eventos(con, x["tarea"]) if t.get("estado") != "desaparecida" else []), "costo": t.get("costo_usd") or 0,
            "tokens": (t.get("tokens_entrada") or 0) + (t.get("tokens_salida") or 0),
            "dijo": (t.get("resumen") or t.get("notas") or "").strip()[:700], "html": html, "captura": png}


def comparar(pid: str, capturar: bool = True) -> dict:
    """Arma la comparación y la deja en datos/propuestas/<id>.html. Devuelve {id, titulo, filas, html}."""
    p = leer(pid)
    con = registro.conectar()
    filas = [resumen_de(x, con, capturar) for x in p["propuestas"]]
    destino = CARPETA / f"{pid}.html"
    destino.write_text(html_comparacion(p, filas), encoding="utf-8")
    return {"id": pid, "titulo": p["titulo"], "filas": filas, "html": str(destino)}


def texto(c: dict) -> str:
    filas = [f"Comparación {c['id']} · {c['titulo']}"]
    for f in c["filas"]:
        filas.append(f"- {f['quien']} · tarea {f['tarea']} · {f['estado']} · verificación {f['verificacion']} · "
                     f"{len(f['archivos'])} archivo(s) +{f['mas']}/-{f['menos']} · {f['tiempo'] or '—'}"
                     + (f" · {f['costo']:.3f} USD" if f["costo"] else "")
                     + (" · con captura" if f["captura"] else " · HTML: " + f["html"] if f["html"] else ""))
    filas.append("Quedarte con una: integrar_tarea(N); las demás: descartar_tarea(N). La página: " + c["html"])
    return "\n".join(filas)


def html_comparacion(p: dict, filas: list[dict]) -> str:
    import html as h
    e = h.escape
    sigue = any(f["estado"] in ("en_curso", "en_fila", "pendiente") for f in filas)
    cols = []
    for f in filas:
        ok = f["verificacion"] == "paso"
        sello = ("pasó su verificación" if ok else "falló su verificación" if f["verificacion"] == "fallo"
                 else f"verificación: {f['verificacion']}")
        img = (f'<img alt="Captura de la página que dejó {e(f["quien"])}" src="data:image/png;base64,{f["captura"]}">'
               if f["captura"] else '<div class="sin">Sin página que mirar</div>')
        lista = "".join(f"<li><code>{e(a)}</code></li>" for a in f["archivos"][:10])
        cols.append(f"""<article class="col"><header><h2>{e(f["quien"])}</h2>
<p class="meta">tarea {f["tarea"]} · {e(f["estado"])}</p>
<p class="sello {'ok' if ok else 'mal' if f['verificacion'] == 'fallo' else ''}">{e(sello)}</p></header>
<figure>{img}</figure>
<dl><dt>Cambios</dt><dd>{len(f["archivos"])} archivo(s) · <span class="mas">+{f["mas"]}</span> <span class="menos">−{f["menos"]}</span></dd>
<dt>Tiempo</dt><dd>{e(f["tiempo"] or "—")}</dd>
<dt>Costo</dt><dd>{f"{f['costo']:.3f} USD" if f["costo"] else "sin costo"}{f" · {f['tokens']:,} tokens".replace(",", ".") if f["tokens"] else ""}</dd></dl>
<details><summary>Lo que dijo</summary><p class="dijo">{e(f["dijo"] or "No dejó resumen.")}</p></details>
<details><summary>Archivos</summary><ul>{lista or "<li>ninguno</li>"}</ul></details>
<p class="accion">Para quedarte con esta: <code>integrar_tarea({f["tarea"]})</code></p></article>""")
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Comparar propuestas · {e(p['titulo'])}</title>
<style>
:root{{--fondo:#f6f4ef;--superficie:#fff;--superficie-2:#efece4;--texto:#1f1d1a;--texto-suave:#5c574f;--borde:#d9d3c7;
--acento:#2f5d8a;--ok:#2e6b3f;--error:#a2322a}}
@media (prefers-color-scheme:dark){{:root{{--fondo:#17191c;--superficie:#202328;--superficie-2:#2a2e34;--texto:#ece9e3;
--texto-suave:#b3ada3;--borde:#3a3f46;--acento:#8db8e6;--ok:#7fc795;--error:#f08f86}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--fondo);color:var(--texto);
font:15px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif}}main{{max-width:1400px;margin:0 auto;padding:24px 16px}}
h1{{font-size:1.5rem;margin:0}}.sub{{color:var(--texto-suave);margin:4px 0 20px}}
.cols{{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px}}
.col{{background:var(--superficie);border:1px solid var(--borde);border-radius:12px;padding:16px;display:flex;flex-direction:column;gap:8px}}
h2{{font-size:1.15rem;margin:0}}.meta{{color:var(--texto-suave);margin:0;font-size:.85rem}}
.sello{{margin:0;font-weight:600}}.sello.ok{{color:var(--ok)}}.sello.mal{{color:var(--error)}}
figure{{margin:0;border:1px solid var(--borde);border-radius:8px;overflow:hidden;background:var(--superficie-2)}}
img{{display:block;width:100%;height:auto}}.sin{{padding:48px 8px;text-align:center;color:var(--texto-suave)}}
dl{{display:grid;grid-template-columns:auto 1fr;gap:2px 12px;margin:0}}dt{{color:var(--texto-suave)}}dd{{margin:0}}
.mas{{color:var(--ok)}}.menos{{color:var(--error)}}code{{font-family:"Cascadia Mono",Consolas,monospace;font-size:.85em}}
.dijo{{white-space:pre-wrap;margin:4px 0}}.accion{{margin-top:auto;color:var(--texto-suave);font-size:.85rem}}
summary{{cursor:pointer}}summary:focus-visible{{outline:2px solid var(--acento);outline-offset:2px}}
</style></head><body><main>
<h1>Comparar propuestas: {e(p['titulo'])}</h1>
<p class="sub">El mismo encargo a {len(filas)} IAs, cada una en su propia copia del proyecto. {"Alguna sigue trabajando: vuelve a armar la comparación cuando terminen." if sigue else "Todas terminaron."}</p>
<div class="cols">{''.join(cols)}</div>
</main></body></html>"""
