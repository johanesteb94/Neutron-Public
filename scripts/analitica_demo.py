"""Demostración de punta a punta del centro de analítica con los datos de EJEMPLO y el modelo LOCAL de verdad.

ingesta → anonimizar → codificar (Ollama, sin «pensar») → muestra a ciegas → revisión simulada → kappa y F1 →
ponderar → modelo estrella para Power BI. Como los datos de ejemplo son sintéticos, se conoce el tema real de cada
respuesta abierta: las dos «personas» de la revisión salen de esa verdad (la segunda con un 8 % de ruido) y así se
mide cuánto acierta el modelo. Nada sale de la máquina.

Uso: .venv\\Scripts\\python.exe scripts\\analitica_demo.py [carpeta_salida] [--modelo bonsai-2:4b] [--tope 200]
"""

import argparse
import csv
import random
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "scripts"))

from puente import analitica  # noqa: E402
from puente.analitica import anonimizar, codigos, estrella, ingesta, ponderar, revision  # noqa: E402
import analitica_ejemplo  # noqa: E402

EJEMPLO = RAIZ / "plantillas" / "analitica" / "ejemplo"


def tema_real(texto: str) -> str:
    """El tema con que se generó la respuesta (los datos personales agregados no cambian el tema)."""
    for tema, frases in analitica_ejemplo.ABIERTAS.items():
        for frase in frases:
            if frase.rstrip(".") in texto:
                return analitica.OTRO if tema == "otro" else tema
    return analitica.AMBIGUO


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("salida", nargs="?", default=str(RAIZ / "datos" / "analitica" / "demo"))
    p.add_argument("--modelo", default="bonsai-2:4b")
    p.add_argument("--tope", type=int, default=200)
    a = p.parse_args()
    salida = Path(a.salida)
    salida.mkdir(parents=True, exist_ok=True)
    base = salida / "demo.duckdb"
    if base.exists():
        base.unlink()
    con = analitica.conectar(base)
    t0 = time.time()

    r = ingesta.cargar(con, EJEMPLO / "encuesta_servicio.csv", fuente="encuesta_servicio", periodo="2026-1")
    fid = r["fuente_id"]
    print(f"1. Ingesta: {r['filas']} filas, {r['columnas']} columnas ({time.time() - t0:.1f} s)")
    for d in r["diccionario"]:
        print(f"   {d['columna']}: {d['tipo']} / {d['rol']}")

    cant = anonimizar.anonimizar(con, fid, salida / "seudonimos.sqlite", nombres=analitica_ejemplo.NOMBRES)
    print(f"2. Anonimización: {cant}")

    libro = codigos.cargar_libro(EJEMPLO / "libro_que_mejorar.yaml")
    t = time.time()
    c = codigos.codificar(con, fid, "p4_que_mejorar", libro, modelo=a.modelo, tope=a.tope)
    seg = time.time() - t
    print(f"3. Codificación con {a.modelo}: {c} — {seg:.0f} s ({seg / max(1, c['codificadas']):.2f} s por respuesta)")

    # Verdad conocida contra lo que dijo el modelo, sobre TODO lo codificado.
    filas = con.execute("SELECT c.categoria, x.valor FROM codificacion c JOIN celdas x USING (fuente_id, fila, columna) "
                        "WHERE c.fuente_id = ? AND c.columna = 'p4_que_mejorar'", [fid]).fetchall()
    aciertos = sum(1 for cat, texto in filas if cat == tema_real(texto))
    print(f"   Acierto del modelo contra la verdad: {aciertos}/{len(filas)} = {aciertos / max(1, len(filas)):.0%}")

    m = revision.preparar_muestra(con, fid, "p4_que_mejorar", salida / "muestra.csv", n=120, semilla=7)
    rnd = random.Random(3)
    ids = [x["id"] for x in libro["categorias"]] + [analitica.OTRO, analitica.AMBIGUO]
    with open(salida / "muestra.csv", encoding="utf-8-sig", newline="") as f:
        lector = list(csv.DictReader(f))
    for fila in lector:   # dos «personas»: la verdad, y la verdad con un 8 % de ruido
        verdad = tema_real(fila["texto"])
        fila["persona_1"] = verdad
        fila["persona_2"] = verdad if rnd.random() > 0.08 else rnd.choice(ids)
    with open(salida / "muestra_revisada.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(lector[0]))
        w.writeheader()
        w.writerows(lector)
    revision.cargar_revision(con, m["muestra"], salida / "muestra_revisada.csv", ids)
    met = revision.metricas(con, m["muestra"], fid, "p4_que_mejorar")
    print(f"4. Revisión de {met['n']}: kappa {met['kappa']:.2f} ({met['tipo_kappa']}), F1 macro del modelo "
          f"{met['f1_macro']:.2f}")
    (salida / "revision.md").write_text(revision.informe_md(met), encoding="utf-8")

    pon = ponderar.ponderar(con, fid, ["unidad", "sede", "jornada"], EJEMPLO / "poblacion.csv")
    res = ponderar.resumen(con, fid, "p1_claridad")
    print(f"5. Ponderación: {len(pon['estratos'])} estratos, tasa de respuesta {pon['tasa_respuesta']}; "
          f"p1_claridad media simple {res['media_simple']:.2f} · ponderada {res['media_ponderada']:.2f} "
          f"(no aplica {res['n_no_aplica']}, no responde {res['n_no_responde']})")

    ex = estrella.exportar(con, fid, salida / "powerbi")
    print(f"6. Modelo estrella: {ex['tablas']}")
    for aviso in ex.get("avisos", []):
        print(f"   aviso: {aviso}")
    print(f"Listo en {time.time() - t0:.0f} s → {salida}")


if __name__ == "__main__":
    main()
