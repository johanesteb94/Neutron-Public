"""La línea de tiempo de un proyecto (2026-12-03): cada versión, quién la pidió, qué partes tocó y qué se deshizo.

Pedido del dueño: «línea de tiempo (IA pequeña local, con posibilidad de pasar a más robustas), visual; Graphify
puede servir mucho». Se arma SIN modelo con tres fuentes que ya existen:
- git: cada commit del proyecto es un paso (fecha, mensaje, archivos);
- el registro de Neutron: qué tarea trajo ese commit, quién la pidió (Claude, ChatGPT, tú…) y si se deshizo; las
  vueltas atrás de puente/deshacer.py traen «Qué falló en la nueva»;
- el grafo (puente/grafo.py, Graphify + AST): de qué parte es cada archivo (entrada, núcleo, resto) y cuántos
  archivos dependen de él. Así cada paso dice su alcance: tocar un archivo del que dependen 12 es más delicado.

Opcional (`explicar=True`): un modelo local resume cada paso en una frase para quien no lee código, con caché por
commit en datos/linea_tiempo/. El modelo sale de `linea_tiempo.modelo` (si no, `ollama.modelo_lector`): cambiarlo
por uno más robusto es una línea de configuración. Local también para solo_local.

Deja <repo>/.neutron/mapa/LINEA.html (carpeta que git ignora), junto al ARBOL.html del mapa.
"""

import html
import json
import re
from pathlib import Path

from . import procesos, registro
from .config import CONFIG, DATOS

CACHE = DATOS / "linea_tiempo"
SEP = "\x1e"
VUELTA = "Neutron: vuelve a la versión anterior"
_FALLO = re.compile(r"Qué falló en la nueva:\s*(.+)")
_DESHACE = re.compile(r"deshace ([0-9a-f]{7,40})")


def _git(repo, *args) -> str:
    r = procesos.correr(["git", "-C", str(repo), *args], capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"git {args[0]}: {(r.stderr or r.stdout).strip()[:200]}")
    return r.stdout


def commits(repo, maximo: int = 40) -> list[dict]:
    """Los últimos commits, del más viejo al más nuevo: sha, fecha, autor, titulo, cuerpo, archivos."""
    crudo = _git(repo, "log", f"-n{int(maximo)}", "--name-only", f"--format={SEP}%H%x1f%cI%x1f%an%x1f%s%x1f%b%x1f")
    salida = []
    for bloque in crudo.split(SEP)[1:]:
        partes = bloque.split("\x1f")
        if len(partes) < 6:
            continue
        sha, fecha, autor, titulo, cuerpo, resto = partes[:6]
        archivos = [a.strip() for a in resto.splitlines() if a.strip()]
        salida.append({"sha": sha, "fecha": fecha[:16].replace("T", " "), "autor": autor, "titulo": titulo,
                       "cuerpo": cuerpo.strip(), "archivos": archivos})
    return salida[::-1]


def _tareas_por_commit(proyecto: str) -> dict:
    """commit_proyecto → {tareas, titulo, quien, deshecha, que_fallo} según el registro de Neutron."""
    from . import deshacer, llamados
    con = registro.conectar()
    mapa = {}
    for t in registro.tareas(con, limite=2000):
        commit = (t.get("commit_proyecto") or "").strip()
        if not commit or (proyecto and t.get("proyecto") != proyecto):
            continue
        d = mapa.setdefault(commit, {"tareas": [], "titulo": t.get("titulo") or "", "quien": "",
                                     "deshecha": False, "que_fallo": ""})
        d["tareas"].append(t["id"])
        d["quien"] = d["quien"] or llamados.quien_de_tarea(t)
        for e in registro.eventos(con, t["id"]):
            if e["texto"].startswith(deshacer.DESHECHA):
                d["deshecha"] = True
                d["que_fallo"] = d["que_fallo"] or e["texto"].partition("qué falló: ")[2]
    return mapa


def _areas(repo) -> dict:
    """ruta → {area, dependen} desde el mapa del grafo (solo .py); {} si no se puede armar."""
    from . import grafo
    try:
        m = grafo.mapa(repo)
    except Exception:  # noqa: BLE001 — sin Graphify la línea sigue, solo sin áreas
        m = None
    if not m:
        return {}
    entradas, nucleo = set(m["entradas"]), set(m["nucleo"])

    def area(r):
        if es_prueba(r):
            return "prueba"
        return "núcleo" if r in nucleo else "entrada" if r in entradas else "resto"
    return {r: {"area": area(r), "dependen": len(m["usado_por"].get(r, []))} for r in m["archivos"]}


def es_prueba(ruta: str) -> bool:
    partes = Path(ruta).parts
    nombre = Path(ruta).name
    return bool(partes) and (partes[0] in ("tests", "test") or nombre.startswith("test_") or nombre.endswith("_test.py"))


def _modelo() -> str:
    return (CONFIG.get("linea_tiempo", {}) or {}).get("modelo") or CONFIG["ollama"].get("modelo_lector", "")


def explicar_paso(repo, paso: dict, modelo: str = "") -> str:
    """Una frase para quien no lee código: qué cambió para la persona. Caché por commit; '' si no hay modelo."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cache = CACHE / f"{paso['sha']}.txt"
    if cache.is_file():
        return cache.read_text(encoding="utf-8").strip()
    from . import modelos
    try:
        diff = _git(repo, "show", "--stat", "--patch", "--format=%s%n%b", paso["sha"])[:3500]
        texto = modelos.ollama_chat(
            "Este es un cambio de un programa. Explícale a una persona que NO programa, en UNA frase de máximo 25 "
            "palabras y en español, qué cambió para quien usa el programa. Sin nombres de archivos ni jerga.\n\n"
            + diff, modelo or _modelo(), pensar=False, tiempo_max=90)
    except Exception:  # noqa: BLE001 — sin Ollama o sin el modelo: el paso queda con su mensaje de commit
        return ""
    frase = " ".join(texto.split())[:240]
    if frase:
        cache.write_text(frase, encoding="utf-8")
    return frase


def armar(repo, proyecto: str = "", maximo: int = 40, explicar: bool = False, max_explicar: int = 8) -> dict:
    """La línea de tiempo: {proyecto, pasos, areas, explicados}. Cada paso: commit + tarea + alcance en el grafo."""
    repo = Path(repo)
    pasos = commits(repo, maximo)
    por_commit = _tareas_por_commit(proyecto)
    areas = _areas(repo)
    explicados = 0
    for p in pasos:
        t = por_commit.get(p["sha"], {})
        p["tareas"] = t.get("tareas", [])
        p["quien"] = t.get("quien", "")
        p["deshecha"] = t.get("deshecha", False)
        p["que_fallo"] = t.get("que_fallo", "")
        p["tipo"] = "vuelta" if p["titulo"].startswith(VUELTA) else "neutron" if p["tareas"] else "cambio"
        if p["tipo"] == "vuelta":
            fallo = _FALLO.search(p["cuerpo"])
            p["que_fallo"] = fallo.group(1).strip() if fallo else ""
            deshace = _DESHACE.search(p["titulo"])
            p["deshace"] = deshace.group(1) if deshace else ""
        tocados = [a for a in p["archivos"] if a in areas]
        p["dependen"] = max((areas[a]["dependen"] for a in tocados), default=0)
        p["nucleo"] = sorted(a for a in tocados if areas[a]["area"] == "núcleo")
        p["alcance"] = ("alto" if p["dependen"] >= 8 or len(p["nucleo"]) >= 2 else
                        "medio" if p["dependen"] >= 3 or p["nucleo"] else "bajo")
        p["explicacion"] = ""
    if explicar:
        for p in reversed(pasos):   # primero los más nuevos: son los que la persona quiere entender
            if explicados >= max_explicar:
                break
            p["explicacion"] = explicar_paso(repo, p)
            explicados += bool(p["explicacion"])
    for p in pasos:  # deshecho por una vuelta atrás aunque el registro no lo sepa (vuelta hecha a mano)
        if p["tipo"] == "vuelta" and p.get("deshace"):
            for q in pasos:
                if q["sha"].startswith(p["deshace"]):
                    q["deshecha"] = True
                    q["que_fallo"] = q["que_fallo"] or p["que_fallo"]
    return {"proyecto": proyecto or repo.name, "pasos": pasos, "areas": areas, "explicados": explicados,
            "con_grafo": bool(areas)}


def texto(lt: dict, ultimos: int = 12) -> str:
    """Para el que pregunta por MCP o CLI: un renglón por paso, del más nuevo al más viejo."""
    from . import clientes
    filas = [f"Línea de tiempo de {lt['proyecto']}: {len(lt['pasos'])} versiones"
             + ("" if lt["con_grafo"] else " (sin grafo: alcance no calculado)")]
    for p in list(reversed(lt["pasos"]))[:ultimos]:
        marca = "↩" if p["tipo"] == "vuelta" else "✗" if p["deshecha"] else "•"
        quien = f" · pidió {clientes.etiqueta(p['quien'])}" if p["quien"] else ""
        tareas = f" · tarea {', '.join(map(str, p['tareas']))}" if p["tareas"] else ""
        filas.append(f"{marca} {p['fecha']} {p['sha'][:7]} {p['titulo'][:80]}{quien}{tareas}"
                     f" · {len(p['archivos'])} archivo(s), alcance {p['alcance']}")
        if p["explicacion"]:
            filas.append(f"    {p['explicacion']}")
        if p["que_fallo"]:
            filas.append(f"    qué falló: {p['que_fallo']}")
    return "\n".join(filas)


def _matriz(lt: dict, filas: int = 24) -> list[str]:
    """Archivos (ordenados por su parte en el grafo) × versiones: dónde se tocó cada uno."""
    areas = lt["areas"]
    orden = {"núcleo": 0, "entrada": 1, "resto": 2, "prueba": 4}
    veces = {}
    for p in lt["pasos"]:
        for a in p["archivos"]:
            veces[a] = veces.get(a, 0) + 1
    elegidos = sorted(veces, key=lambda a: (orden.get(areas.get(a, {}).get("area"), 4 if es_prueba(a) else 3),
                                            -areas.get(a, {}).get("dependen", 0), -veces[a], a))[:filas]
    return elegidos


def html_linea(lt: dict) -> str:
    """La página: arriba la matriz archivo × versión (el grafo de un vistazo), abajo cada versión como tarjeta."""
    from . import clientes
    e = html.escape
    areas, pasos = lt["areas"], lt["pasos"]
    filas = _matriz(lt)
    cab = "".join(f'<th title="{e(p["fecha"])} · {e(p["titulo"])}"><span class="v v-{p["tipo"]}'
                  f'{" deshecha" if p["deshecha"] else ""}">{i + 1}</span></th>' for i, p in enumerate(pasos))
    cuerpo = []
    for a in filas:
        info = areas.get(a, {"area": "otro", "dependen": 0})
        celdas = "".join(f'<td>{"<i class=\"punto " + p["tipo"] + (" deshecha" if p["deshecha"] else "") + "\"></i>" if a in p["archivos"] else ""}</td>'
                         for p in pasos)
        dep = f' · lo usan {info["dependen"]}' if info["dependen"] else ""
        cuerpo.append(f'<tr><th class="archivo" title="{e(a)}"><span class="area a-{e(info["area"])}">'
                      f'{e(info["area"])}</span> {e(Path(a).name)}<small>{e(dep)}</small></th>{celdas}</tr>')
    tarjetas = []
    for i, p in reversed(list(enumerate(pasos))):
        icono = {"vuelta": "↩", "neutron": "🧩", "cambio": "•"}[p["tipo"]]
        quien = f'<span class="quien">pidió {e(clientes.etiqueta(p["quien"]))}</span>' if p["quien"] else ""
        tarea = f'<span class="quien">tarea {", ".join(map(str, p["tareas"]))}</span>' if p["tareas"] else ""
        expl = f'<p class="expl">{e(p["explicacion"])}</p>' if p["explicacion"] else ""
        fallo = f'<p class="fallo"><b>Qué falló:</b> {e(p["que_fallo"])}</p>' if p["que_fallo"] else ""
        chips = "".join(f'<span class="chip a-{e(areas.get(a, {}).get("area", "otro"))}" title="{e(a)}">{e(Path(a).name)}</span>'
                        for a in p["archivos"][:14])
        mas = f'<span class="chip">+{len(p["archivos"]) - 14}</span>' if len(p["archivos"]) > 14 else ""
        nucleo = (f' · toca el núcleo ({", ".join(e(Path(a).name) for a in p["nucleo"][:3])})' if p["nucleo"] else "")
        tarjetas.append(
            f'<li class="paso t-{p["tipo"]}{" deshecha" if p["deshecha"] else ""}"><div class="marca">{icono}</div>'
            f'<div class="caja"><div class="meta"><b>v{i + 1}</b> · {e(p["fecha"])} · <code>{p["sha"][:7]}</code>'
            f' {quien}{tarea}<span class="alc al-{p["alcance"]}">alcance {p["alcance"]}</span></div>'
            f'<h3>{e(p["titulo"])}</h3>{expl}{fallo}<div class="chips">{chips}{mas}</div>'
            f'<p class="dep">{len(p["archivos"])} archivo(s){f" · de él dependen hasta {p["dependen"]}" if p["dependen"] else ""}{nucleo}</p>'
            f'{"<p class=\"fallo\">Esta versión se deshizo.</p>" if p["deshecha"] and not p["que_fallo"] else ""}</div></li>')
    sin_grafo = "" if lt["con_grafo"] else '<p class="aviso">Sin grafo: no se pudo saber de qué parte es cada archivo.</p>'
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Línea de tiempo · {e(lt['proyecto'])}</title><style>
:root{{--fondo:#f6f4ef;--superficie:#fff;--superficie-2:#efece4;--texto:#1f1d1a;--texto-suave:#5c574f;--borde:#d9d3c7;
--acento:#2f5d8a;--ok:#2e6b3f;--aviso:#8a5a00;--error:#a2322a;--foco:#2f5d8a}}
@media (prefers-color-scheme:dark){{:root{{--fondo:#17191c;--superficie:#202328;--superficie-2:#2a2e34;--texto:#ece9e3;
--texto-suave:#b3ada3;--borde:#3a3f46;--acento:#8db8e6;--ok:#7fc795;--aviso:#e2b65c;--error:#f08f86;--foco:#8db8e6}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--fondo);color:var(--texto);
font:15px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,sans-serif}}
main{{max-width:1100px;margin:0 auto;padding:24px 16px 48px}}h1{{font-size:1.5rem;margin:0 0 4px}}
.sub{{color:var(--texto-suave);margin:0 0 24px}}h2{{font-size:1.1rem;margin:32px 0 8px}}
code{{font-family:"Cascadia Mono",Consolas,monospace;font-size:.85em}}
.marco{{overflow-x:auto;border:1px solid var(--borde);border-radius:12px;background:var(--superficie)}}
table{{border-collapse:collapse;font-size:.85rem}}td,th{{padding:4px 6px;text-align:center;border-bottom:1px solid var(--superficie-2)}}
th.archivo{{text-align:left;white-space:nowrap;position:sticky;left:0;background:var(--superficie);font-weight:500}}
th.archivo small{{color:var(--texto-suave);margin-left:4px}}
.v{{display:inline-block;min-width:22px;border-radius:4px;background:var(--superficie-2)}}
.v-vuelta{{outline:2px solid var(--aviso)}}.v.deshecha{{text-decoration:line-through;color:var(--error)}}
.punto{{display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--acento)}}
.punto.vuelta{{background:var(--aviso);border-radius:2px}}.punto.deshecha{{background:transparent;border:2px solid var(--error)}}
.area{{font-size:.72rem;padding:0 5px;border-radius:4px;border:1px solid var(--borde);color:var(--texto-suave)}}
.a-núcleo{{border-color:var(--error);color:var(--error)}}.a-entrada{{border-color:var(--acento);color:var(--acento)}}
ol{{list-style:none;padding:0;margin:0}}.paso{{display:flex;gap:12px}}
.marca{{flex:0 0 32px;text-align:center;font-size:1.1rem;padding-top:14px;border-right:2px solid var(--borde);margin-right:4px}}
.caja{{flex:1;background:var(--superficie);border:1px solid var(--borde);border-radius:12px;padding:12px 16px;margin:8px 0}}
.t-vuelta .caja{{border-left:4px solid var(--aviso)}}.deshecha .caja{{opacity:.8;border-left:4px solid var(--error)}}
.deshecha h3{{text-decoration:line-through}}h3{{margin:4px 0;font-size:1rem}}
.meta{{color:var(--texto-suave);font-size:.85rem;display:flex;flex-wrap:wrap;gap:6px;align-items:center}}
.quien{{background:var(--superficie-2);border-radius:999px;padding:0 8px}}
.alc{{margin-left:auto;border-radius:999px;padding:0 8px;border:1px solid var(--borde)}}
.al-alto{{color:var(--error);border-color:var(--error)}}.al-medio{{color:var(--aviso);border-color:var(--aviso)}}
.al-bajo{{color:var(--ok);border-color:var(--ok)}}.expl{{margin:4px 0}}.fallo{{margin:4px 0;color:var(--error)}}
.chips{{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}}.chip{{font-size:.75rem;border:1px solid var(--borde);
border-radius:6px;padding:0 6px;background:var(--superficie-2)}}.chip.a-núcleo{{border-color:var(--error)}}
.chip.a-entrada{{border-color:var(--acento)}}.dep{{color:var(--texto-suave);font-size:.8rem;margin:6px 0 0}}
.aviso{{color:var(--aviso)}}.ley{{color:var(--texto-suave);font-size:.85rem}}
@media (max-width:520px){{.marca{{display:none}}.alc{{margin-left:0}}}}
</style></head><body><main>
<h1>Línea de tiempo de {e(lt['proyecto'])}</h1>
<p class="sub">{len(pasos)} versiones, de la más nueva a la más vieja. Cada una dice quién la pidió, qué partes tocó y si se deshizo.</p>
{sin_grafo}
<h2>Qué partes cambió cada versión</h2>
<p class="ley">Filas: archivos, primero el núcleo (lo que muchos usan) y las entradas (por donde arranca); las pruebas al final. Columnas: versiones.
● cambio · ■ vuelta atrás · ○ versión que se deshizo.</p>
<div class="marco"><table><thead><tr><th class="archivo">archivo</th>{cab}</tr></thead><tbody>{''.join(cuerpo)}</tbody></table></div>
<h2>Versiones</h2><ol>{''.join(tarjetas)}</ol>
</main></body></html>"""


def escribir(repo, proyecto: str = "", maximo: int = 40, explicar: bool = False) -> dict:
    """Arma la línea y la deja en <repo>/.neutron/mapa/LINEA.html; devuelve la línea con 'html'."""
    repo = Path(repo)
    lt = armar(repo, proyecto, maximo, explicar)
    carpeta = repo / ".neutron" / "mapa"
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / "LINEA.html"
    destino.write_text(html_linea(lt), encoding="utf-8")
    (carpeta / "LINEA.json").write_text(json.dumps({k: v for k, v in lt.items() if k != "areas"},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
    lt["html"] = str(destino)
    return lt
