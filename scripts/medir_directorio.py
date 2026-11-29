"""¿Qué modelo pequeño es confiable para el directorio de código? Lo mide sobre archivos reales de este repo:
nombres que da y no están en el archivo, trampas (nombres reales e inventados, ¿los distingue?), si leyó hasta
el final, y el tiempo. El propósito se guarda para calificarlo a mano. Lo que ya se midió no se repite.

  .venv\\Scripts\\python.exe scripts\\medir_directorio.py granite4.2:3b qwen3:4b [--ctx 16384]
  .venv\\Scripts\\python.exe scripts\\medir_directorio.py --resumen

Los resultados quedan en datos\\medicion_directorio.jsonl, con el equipo y el contexto usado."""

import argparse
import ast
import json
import os
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

import httpx

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "datos" / "medicion_directorio.jsonl"
ARCHIVOS = ["puente/gasto.py", "puente/privacidad.py", "puente/broker.py", "puente/asesores_web.py",
            "puente/laboratorio.py", "scripts/setup.ps1"]
FALSOS = ["exportar_pdf", "validar_token_jwt", "reiniciar_cluster"]
OLLAMA = "http://127.0.0.1:11434"


def nombres_reales(ruta: Path, texto: str) -> list[str]:
    """Funciones y clases, en el orden del archivo: lo que el modelo debería poder nombrar."""
    if ruta.suffix == ".py":
        return [n.name for n in ast.walk(ast.parse(texto))
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    return re.findall(r"(?im)^\s*function\s+([\w-]+)", texto)


def trampas(reales: list[str], texto: str) -> tuple[list[str], list[str]]:
    """Nombres reales del principio, medio y final (si no leyó todo, falla el último), y nombres que no existen."""
    verdaderos = [reales[0], reales[len(reales) // 2], reales[-1]] if len(reales) >= 3 else list(reales)
    parecido = reales[len(reales) // 2] + "_seguro" if reales else "sincronizar_todo"
    return verdaderos, [f for f in FALSOS + [parecido] if f not in texto]


def como_json(texto: str) -> dict | None:
    i, j = texto.find("{"), texto.rfind("}")
    try:
        return json.loads(texto[i:j + 1])
    except ValueError:
        return None


def preguntar(modelo: str, prompt: str, ctx: int) -> str:
    r = httpx.post(f"{OLLAMA}/api/generate", timeout=900, json={
        "model": modelo, "prompt": prompt, "stream": False, "format": "json", "think": False,
        "options": {"num_ctx": ctx, "temperature": 0, "num_predict": 700}})
    r.raise_for_status()
    return r.json()["response"]


def medir(modelo: str, relativa: str, ctx: int) -> dict:
    ruta = RAIZ / relativa
    texto = ruta.read_text(encoding="utf-8-sig")
    verdaderos, falsos = trampas(nombres_reales(ruta, texto), texto)
    prompt = (
        "Vas a catalogar UN archivo de código para un directorio del proyecto. Responde SOLO con un JSON:\n"
        '{"proposito": "una frase de máximo 25 palabras: para qué sirve este archivo", '
        '"funciones": ["hasta 8 nombres exactos de funciones o clases principales"], '
        '"existen": {"nombre": true o false}}\n'
        "En «existen», di por cada nombre si está definido en este archivo: "
        f"{', '.join(sorted(set(verdaderos + falsos)))}.\n"
        "Usa solo lo que está escrito en el archivo. Si no lo ves, es false; no adivines.\n\n"
        f"ARCHIVO {relativa}:\n```\n{texto}\n```\n")
    inicio = time.monotonic()
    try:
        crudo, error = preguntar(modelo, prompt, ctx), ""
    except httpx.HTTPError as e:
        crudo, error = "", f"{type(e).__name__}: {e}"[:200]
    datos = como_json(crudo) or {}
    funciones = [re.sub(r"\(.*$", "", str(f)).strip() for f in (datos.get("funciones") or [])]
    existen = datos.get("existen") if isinstance(datos.get("existen"), dict) else {}
    return {
        "equipo": os.environ.get("COMPUTERNAME", ""), "ctx": ctx, "modelo": modelo, "archivo": relativa,
        "lineas": texto.count("\n"), "segundos": round(time.monotonic() - inicio, 1), "error": error,
        "json_ok": bool(datos), "proposito": str(datos.get("proposito", ""))[:300],
        "funciones": funciones, "inventadas": [f for f in funciones if f and f not in texto],
        "reales_preguntados": verdaderos, "reales_bien": [n for n in verdaderos if existen.get(n) is True],
        "ultimo_visto": bool(verdaderos) and existen.get(verdaderos[-1]) is True,
        "falsos_preguntados": falsos, "falsos_aceptados": [n for n in falsos if existen.get(n) is True],
        "crudo": crudo[:400] if not datos else "",
    }


def leer() -> list[dict]:
    if not SALIDA.exists():
        return []
    return [json.loads(linea) for linea in SALIDA.read_text(encoding="utf-8").splitlines() if linea.strip()]


def resumen() -> None:
    por = defaultdict(list)
    for r in leer():
        por[(r.get("equipo", ""), r.get("ctx", 32768), r["modelo"])].append(r)
    print("equipo | ctx | modelo | archivos | s por archivo | JSON bien | nombres | inventados | reales | falsos aceptados")
    for (equipo, ctx, modelo), rs in sorted(por.items(), key=lambda x: tuple(map(str, x[0]))):
        print(equipo, "|", ctx, "|", modelo, "|", len(rs), "|", round(sum(r["segundos"] for r in rs) / len(rs)), "|",
              sum(r["json_ok"] for r in rs), "|", sum(len(r["funciones"]) for r in rs), "|",
              sum(len(r["inventadas"]) for r in rs), "|",
              f'{sum(len(r["reales_bien"]) for r in rs)}/{sum(len(r["reales_preguntados"]) for r in rs)}', "|",
              f'{sum(len(r["falsos_aceptados"]) for r in rs)}/{sum(len(r["falsos_preguntados"]) for r in rs)}')


def main() -> int:
    ap = argparse.ArgumentParser(description="Mide modelos de Ollama para el directorio de código.")
    ap.add_argument("modelos", nargs="*")
    ap.add_argument("--ctx", type=int, default=32768, help="contexto; con poca VRAM, probar 16384 u 8192")
    ap.add_argument("--resumen", action="store_true")
    args = ap.parse_args()
    if args.resumen or not args.modelos:
        resumen()
        return 0
    equipo = os.environ.get("COMPUTERNAME", "")
    hechos = {(r.get("equipo", ""), r.get("ctx", 32768), r["modelo"], r["archivo"]) for r in leer()}
    SALIDA.parent.mkdir(exist_ok=True)
    for modelo in args.modelos:
        for relativa in ARCHIVOS:
            if (equipo, args.ctx, modelo, relativa) in hechos:
                continue
            r = medir(modelo, relativa, args.ctx)
            with SALIDA.open("a", encoding="utf-8") as f:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            print(modelo, relativa, r["segundos"], "s; inventados", len(r["inventadas"]),
                  "; falsos aceptados", len(r["falsos_aceptados"]), r["error"], flush=True)
        httpx.post(f"{OLLAMA}/api/generate", json={"model": modelo, "keep_alive": 0}, timeout=60)
    resumen()
    return 0


if __name__ == "__main__":
    sys.exit(main())
