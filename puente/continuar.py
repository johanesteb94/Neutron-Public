"""continuar.py — un solo punto de partida para seguir donde otra IA (u otra sesión) lo dejó, sin releer todo.

Antes, quien llegaba tenía que saber de unas diez herramientas (pendientes, relevos, memorias, decisiones, lecciones,
la guía, el mapa…) y llamarlas una por una; en la práctica leía el repositorio entero. Esto las junta POR NIVELES y
con un tope de letras (la idea de recuperar primero lo general y luego el detalle, de OpenViking, sin su código):

  1. Dónde quedó: lo último que se hizo y lo que espera (tareas, relevo, tablero) y el índice de memorias.
  2. Lo que toca el tema: memorias, decisiones y lecciones que lo nombran, y el CÓDIGO conectado — qué funciones,
     dónde, quién las llama, a quién llaman y qué pruebas las cubren (sin modelo, por el árbol de Python), más lo que
     la guía encuentra por significado.
  3. Para profundizar: rutas exactas y qué herramienta usar. Leer completo solo si hace falta.

Sin red. Cada parte va aparte: si una falla (sin git, sin guía, sin Ollama), las demás salen igual.
"""

from __future__ import annotations

import re
from pathlib import Path

TOPE = 6000
_ABIERTOS = ("por_revisar", "pausada", "pregunta", "en_curso", "en_cola")
# Neutron se registra con varios nombres (la app instalada «orquestador», la copia de desarrollo «neutron-dev»).
_MISMO = {"neutron", "neutron-dev", "orquestador"}


def _nombres(proyecto: str) -> list[str]:
    return sorted(_MISMO) if proyecto.lower() in _MISMO else [proyecto]


def _palabras(texto: str) -> set[str]:
    from . import paquete
    return paquete._palabras(texto or "") - paquete.IGNORADAS


def _corto(texto: str, n: int) -> str:
    texto = " ".join((texto or "").split())
    return texto if len(texto) <= n else texto[: n - 1].rstrip() + "…"


def _parte(nombre: str, funcion, *args) -> str:
    try:
        return funcion(*args) or ""
    except Exception as e:  # noqa: BLE001 — una parte que falla no tumba a las demás
        return f"({nombre}: no disponible, {type(e).__name__})"


# ── 1. Dónde quedó ──

def _tareas(proyecto: str) -> str:
    from . import registro
    con = registro.conectar()
    nombres = _nombres(proyecto)
    filas = [dict(f) for f in con.execute(
        "SELECT id, tipo, estado, titulo, modelo, terminada, creada, notas, resumen FROM tareas WHERE proyecto IN "
        f"({','.join('?' * len(nombres))}) ORDER BY id DESC LIMIT 40", nombres)]
    if not filas:
        return ""
    abiertas = [f for f in filas if f["estado"] in _ABIERTOS]
    detenidas = [f for f in filas[:15] if (f.get("notas") or "").startswith("⏹")]
    recientes = [f for f in filas[:6] if f not in abiertas]
    lineas = []
    for f in abiertas[:6]:
        lineas.append(f"- ESPERA #{f['id']} «{_corto(f['titulo'], 70)}» · {f['estado']} · {f['modelo'] or f['tipo']}")
    for f in detenidas[:2]:
        lineas.append(f"- DETENIDA #{f['id']}: {_corto(f['notas'], 220)}")
    for f in recientes[:4]:
        lineas.append(f"- #{f['id']} «{_corto(f['titulo'], 70)}» · {f['estado']} · {(f['terminada'] or f['creada'] or '')[:10]}")
    relevo = next((f for f in filas if f["tipo"] == "relevo"), None)
    if relevo and relevo.get("resumen"):
        lineas.append(f"- ÚLTIMO RELEVO #{relevo['id']} ({(relevo['creada'] or '')[:10]}): {_corto(relevo['resumen'], 400)}")
    return "\n".join(lineas)


def _tablero(proyecto: str) -> str:
    from . import tablero
    abiertos = [i for i in tablero.listar(proyecto=proyecto) if i.get("estado") in ("pendiente", "tomada")
                and (i.get("cajon") or "") != "ideas"]
    semana = [i for i in abiertos if i.get("cajon") == "semana"]
    if not abiertos:
        return ""
    lineas = [f"- ESTA SEMANA #{i['id']} {_corto(i['titulo'], 90)}" for i in semana[:5]]
    lineas.append(f"- y {max(0, len(abiertos) - len(semana))} pendiente(s) más en la lista (tablero_listar)")
    return "\n".join(lineas)


def _memorias(proyecto: str) -> list[dict]:
    from . import memoria
    return sorted((i for i in memoria.listar() if i["grupo"].lower() == proyecto.lower()),
                  key=lambda i: i.get("modificado") or "", reverse=True)


def _indice_memorias(items: list[dict]) -> str:
    return "\n".join(f"- {(i.get('modificado') or '')[:10]} · {i['nombre']}: {_corto(i.get('descripcion'), 110)}"
                     for i in items[:8])


def _resumen_proyecto(repo: Path) -> str:
    for ruta in (repo / "directorio" / "PROYECTO.md", repo / ".neutron" / "PROYECTO.md"):
        if ruta.is_file():
            linea = next((l for l in ruta.read_text(encoding="utf-8", errors="replace").splitlines()
                          if l.startswith(">")), "")
            return f"{_corto(linea.lstrip('> '), 300)} (completo: {ruta.relative_to(repo).as_posix()})"
    return ""


# ── 2. Lo que toca el tema ──

def _memorias_del_tema(items: list[dict], tema: str, n: int = 3) -> str:
    buscadas = _palabras(tema)
    puntos = []
    for i in items:
        try:
            texto = Path(i["id"]).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lineas = [(sum(p in _palabras(l) for p in buscadas), l.strip(" -*#")) for l in texto.splitlines() if l.strip()]
        mejores = sorted((x for x in lineas if x[0] >= max(1, min(2, len(buscadas)))), key=lambda x: -x[0])[:2]
        if mejores:
            puntos.append((sum(x[0] for x in mejores), i, " … ".join(_corto(l, 190) for _, l in mejores)))
    puntos.sort(key=lambda x: -x[0])
    return "\n".join(f"- {i['nombre']} ({(i.get('modificado') or '')[:10]}): {extracto}"
                     for _, i, extracto in puntos[:n])


def _decisiones(repo: Path, tema: str) -> str:
    from . import decisiones
    return "\n".join(f"- ADR-{a['numero']:04d} {a.get('titulo', '')}: {_corto(a.get('decision', ''), 200)}"
                     for a in decisiones.buscar(repo, tema, 3))


def _lecciones(proyecto: str, tema: str) -> str:
    from . import lecciones
    buscadas = _palabras(tema)
    todas = [l for lista in lecciones.listar(proyecto).values() for l in lista]
    utiles = [l for l in todas if buscadas & _palabras(l.get("texto", ""))]
    return "\n".join(f"- {_corto(l.get('texto', ''), 200)}" for l in utiles[:3])


_RE_GUIA = re.compile(r"^- (\S+) — .*? — (\S+?)(?::(\d+))?\s*$")


def _guia(repo: Path, tema: str) -> list[tuple[str, str]]:
    """(nombre, ruta) de lo que la guía encuentra por significado (con vectores locales si hay; si no, por palabras)."""
    from . import guia
    salida = []
    for linea in guia.buscar(repo, tema, limite=8).splitlines():
        if m := _RE_GUIA.match(linea.strip()):
            salida.append((m.group(1), m.group(2)))
    return salida


def _codigo(repo: Path, tema: str, tope: int) -> str:
    """Las funciones del tema con quién las llama, a quién llaman y sus pruebas (por el árbol de Python, sin modelo).
    Mandan las que la guía encuentra por significado; las que nombran el tema completan hasta seis."""
    from . import directorio, paquete
    indice = paquete._indice(repo, directorio.archivos(repo))
    if not indice:
        return ""
    paquete._enlazar(indice)
    codigo = [s for s in indice if not s["ruta"].startswith("tests/")]
    elegidos = []
    for nombre, ruta in _parte("guía", _guia, repo, tema) or []:
        s = next((s for s in codigo if s["ruta"] == ruta and nombre in (s["corto"], s["nombre"])), None)
        if s and s not in elegidos:
            elegidos.append(s)
    buscadas = _palabras(tema)
    minimo = 3 * min(2, len(buscadas))  # al menos dos palabras del tema en el nombre: «parar» solo es ruido
    for p, s in sorted(((paquete._puntaje(s, tema, buscadas), s) for s in codigo), key=lambda x: -x[0]):
        if len(elegidos) >= 6 or p < minimo:
            break
        if s not in elegidos:
            elegidos.append(s)
    return paquete._formatear(elegidos, indice, tope, "") if elegidos else ""


# ── el paquete ──

def paquete(proyecto: str, repo, tema: str = "", tope: int = TOPE) -> str:
    """El punto de partida de `proyecto` (y del `tema`, si se da), en `tope` letras como mucho."""
    repo = Path(repo)
    items = _parte("memorias", _memorias, proyecto) or []
    general = [
        ("DÓNDE QUEDÓ (tareas y relevo)", _parte("tareas", _tareas, proyecto)),
        ("TABLERO", _parte("tablero", _tablero, proyecto)),
        ("MEMORIAS (de la más nueva; léelas enteras solo si hace falta)", _indice_memorias(items) if items else ""),
    ]
    del_tema = []
    if tema.strip():
        del_tema = [
            (f"LO QUE TOCA «{_corto(tema, 60)}»: memorias", _parte("memorias", _memorias_del_tema, items, tema)),
            ("decisiones", _parte("decisiones", _decisiones, repo, tema)),
            ("lecciones de fallos anteriores", _parte("lecciones", _lecciones, proyecto, tema)),
            ("código (archivo:línea; quién llama y a quién; las pruebas que lo cubren)",
             _parte("código", _codigo, repo, tema, 1800)),
        ]
    # Con tema, lo del tema va primero: lo general llena lo que sobre del tope.
    bloques = [("QUÉ ES", _parte("resumen", _resumen_proyecto, repo))] + del_tema + general
    pie = ("PARA PROFUNDIZAR: estado_tarea(n) para una tarea; memoria_contexto(proyecto) para las memorias completas; "
           "guia_buscar / directorio_buscar para más código; impacto(objetivo) antes de cambiar algo; "
           "PROGRESO.md y directorio/PROYECTO.md del proyecto. Al terminar, deja tu relevo (entregar_a_claude o "
           "memoria_guardar) para que el siguiente siga desde aquí.")
    titulo = f"CONTINUAR · {proyecto}" + (f" · tema: {_corto(tema, 60)}" if tema.strip() else "")
    salida, usado = [titulo], len(titulo) + len(pie) + 2
    for nombre, cuerpo in bloques:
        cuerpo = cuerpo.strip()
        if not cuerpo:
            continue
        bloque = f"\n{nombre}:\n{cuerpo}"
        if usado + len(bloque) > tope:
            libre = tope - usado - len(nombre) - 4
            if libre < 200:
                continue
            bloque = f"\n{nombre}:\n{cuerpo[:libre].rsplit(chr(10), 1)[0]}"
        salida.append(bloque)
        usado += len(bloque)
    return "\n".join(salida + ["", pie])
