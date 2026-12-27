"""Llamadas directas a Ollama (local) y NVIDIA (nube), y el resumidor por trozos."""

import os

import httpx

from .config import CONFIG

SISTEMA_RESUMEN = (
    "Resumes material técnico para otra IA que debe tomar decisiones con él. "
    "Escribe en español, sin introducción ni cierre. Conserva cifras, nombres de "
    "archivos, funciones, errores y fechas exactas. Si algo no está en el texto, no lo inventes.")


ESCALONES_CTX = (4096, 8192, 16384, 32768)
RESERVA_SALIDA = 2048


def contexto_para(prompt: str, sistema: str = "", tope: int = 32768, imagenes: bool = False) -> int:
    """El contexto que de verdad hace falta, por escalones (cambiarlo recarga el modelo: así se recarga poco).
    Medido el 2026-11-18 con bonsai-2:4b: 32 768 tokens = 2,6 GB en la GPU; 4 096 = 1,6 GB, igual de rápido. Se estima
    holgado (2,5 caracteres por token + la salida): quedarse corto haría que Ollama recorte el prompt sin avisar."""
    if imagenes:
        return tope
    necesita = int((len(prompt) + len(sistema)) / 2.5) + RESERVA_SALIDA
    return min(tope, next((e for e in ESCALONES_CTX if e >= necesita), tope))


def ollama_chat(prompt: str, modelo: str = "", sistema: str = "", formato_json: bool = False,
                tiempo_max: float = 600, pensar: bool | None = None,
                imagenes: list[str] | None = None) -> str:
    if (modelo or "").startswith("colibri/"):   # 2026-11-07: el motor local de MoE grandes (puente/colibri.py)
        return colibri_chat(prompt, modelo.split("/", 1)[1], sistema, formato_json, tiempo_max)
    c = CONFIG["ollama"]
    mensajes = ([{"role": "system", "content": sistema}] if sistema else []) + [{"role": "user", "content": prompt}]
    if imagenes is not None:
        mensajes[-1]["images"] = imagenes
    cuerpo = {"model": modelo or c["modelo_resumen"], "messages": mensajes, "stream": False,
              "options": {"num_ctx": contexto_para(prompt, sistema, c["contexto_tokens"], imagenes is not None),
                          "temperature": 0.2}}
    if formato_json:
        cuerpo["format"] = "json"
    if pensar is not None:
        cuerpo["think"] = pensar
    r = httpx.post(f"{c['url']}/api/chat", json=cuerpo, timeout=tiempo_max)
    r.raise_for_status()
    return r.json()["message"]["content"].strip()


def colibri_chat(prompt: str, modelo: str, sistema: str = "", formato_json: bool = False,
                 tiempo_max: float = 600) -> str:
    """Colibri por su API compatible con OpenAI (127.0.0.1:8000). No acepta `response_format` (medido el
    2026-11-07): el JSON se pide en el mensaje del sistema y se le quitan las vallas ``` si las pone. El plazo
    es largo a propósito: sin RAM libre lee los expertos del disco (66 s por respuesta en el portátil)."""
    from . import colibri
    if formato_json:
        sistema = (sistema + "\n" if sistema else "") + "Responde SOLO un objeto JSON válido, sin texto fuera de él."
    mensajes = ([{"role": "system", "content": sistema}] if sistema else []) + [{"role": "user", "content": prompt}]
    r = httpx.post(f"http://127.0.0.1:{colibri.PUERTO}/v1/chat/completions", timeout=max(tiempo_max, 600),
                   json={"model": modelo, "messages": mensajes, "temperature": 0.2, "max_tokens": 1024})
    r.raise_for_status()
    texto = (r.json()["choices"][0]["message"].get("content") or "").strip()
    if formato_json and texto.startswith("```"):
        texto = texto.strip("`").removeprefix("json").strip()
    return texto


def ollama_vectores(textos: list[str], modelo: str = "", tiempo_max: float = 300) -> list[list[float]]:
    """Embeddings de Ollama en lotes de 32, en el mismo orden que «textos»."""
    if not textos:
        return []
    c = CONFIG["ollama"]
    nombre = modelo or c["modelo_vectores"]
    vectores = []
    for inicio in range(0, len(textos), 32):
        lote = textos[inicio:inicio + 32]
        r = httpx.post(f"{c['url']}/api/embed", timeout=tiempo_max,
                       json={"model": nombre, "input": lote, "truncate": True})
        r.raise_for_status()
        embeddings = r.json()["embeddings"]
        if len(embeddings) != len(lote):
            raise ValueError("Ollama devolvió una cantidad de vectores que no coincide con el lote")
        vectores.extend(embeddings)
    return vectores


def nvidia_chat(prompt: str, modelo: str = "", sistema: str = "", tiempo_max: float = 300,
                pensar: bool | None = None) -> str:
    """Una respuesta vacía nunca se devuelve como si fuera buena: medido el
    2026-10-21, gpt-oss-20b devolvió una vez content vacío tras 99 s. Se
    reintenta una vez con el modelo de consulta y, si sigue vacío, falla."""
    c = CONFIG["nvidia"]
    llave = os.environ.get("NVIDIA_API_KEY")
    if not llave:
        raise RuntimeError("Falta NVIDIA_API_KEY en .env")
    mensajes = ([{"role": "system", "content": sistema}] if sistema else []) + [{"role": "user", "content": prompt}]
    intentos = [modelo or c["modelo_consulta"]]
    if intentos[0] != c["modelo_consulta"]:
        intentos.append(c["modelo_consulta"])
    fallos = []
    for m in intentos:
        cuerpo = {"model": m, "messages": mensajes, "temperature": 0.2, "max_tokens": 6000}
        if m.startswith("openai/gpt-oss"):
            cuerpo["reasoning_effort"] = "low"  # medido: la mitad de tiempo, mismo resumen
        if pensar is not None:  # 2026-12-23: con un pedido largo, lightning gastó los 6000 tokens pensando y contestó vacío
            cuerpo["chat_template_kwargs"] = {"enable_thinking": pensar}
        try:
            r = httpx.post(f"{c['url']}/chat/completions", timeout=tiempo_max,
                           headers={"Authorization": f"Bearer {llave}"}, json=cuerpo)
            r.raise_for_status()
        except httpx.HTTPError as e:  # 2026-12-20: un modelo «DEGRADED» (400) cortaba sin probar el siguiente
            fallos.append(f"{m}: {type(e).__name__}")
            continue
        texto = (r.json()["choices"][0]["message"].get("content") or "").strip()
        if texto:
            return texto
        fallos.append(f"{m}: respuesta vacía")
    raise RuntimeError(f"NVIDIA no respondió ({'; '.join(fallos)}). Prueba con Ollama.")


def trocear(texto: str, max_caracteres: int) -> list[str]:
    """Parte por líneas sin pasar del máximo. Una línea más larga que el
    máximo se corta a la fuerza: mejor un corte feo que un trozo que no cabe."""
    trozos, actual, largo = [], [], 0
    for linea in texto.splitlines(keepends=True):
        while len(linea) > max_caracteres:
            if actual:
                trozos.append("".join(actual))
                actual, largo = [], 0
            trozos.append(linea[:max_caracteres])
            linea = linea[max_caracteres:]
        if largo + len(linea) > max_caracteres and actual:
            trozos.append("".join(actual))
            actual, largo = [], 0
        actual.append(linea)
        largo += len(linea)
    if actual:
        trozos.append("".join(actual))
    return trozos


def resumir(texto: str, objetivo: str, max_palabras: int, motor: str, al_avanzar=None) -> str:
    """Resume con 'ollama' o 'nvidia'. Si no cabe de una vez: un resumen por
    trozo y luego uno que los junta."""
    llamar = ollama_chat if motor == "ollama" else nvidia_chat
    modelo = CONFIG["ollama"]["modelo_resumen"] if motor == "ollama" else CONFIG["nvidia"]["modelo_resumen"]
    trozos = trocear(texto, CONFIG[motor]["trozo_caracteres"])
    if len(trozos) == 1:
        return llamar(f"Objetivo del resumen: {objetivo}\nMáximo {max_palabras} palabras.\n\n---\n{texto}",
                      modelo=modelo, sistema=SISTEMA_RESUMEN)
    parciales = []
    for i, trozo in enumerate(trozos, 1):
        if al_avanzar:
            al_avanzar(f"resumiendo trozo {i} de {len(trozos)}")
        parciales.append(llamar(
            f"Objetivo del resumen: {objetivo}\nEste es el trozo {i} de {len(trozos)} de un texto más largo. "
            f"Extrae solo lo relevante para el objetivo, máximo {max(80, max_palabras // 2)} palabras.\n\n---\n{trozo}",
            modelo=modelo, sistema=SISTEMA_RESUMEN))
    if al_avanzar:
        al_avanzar("juntando los resúmenes parciales")
    juntos = "\n\n".join(f"[Trozo {i}]\n{p}" for i, p in enumerate(parciales, 1))
    return llamar(f"Objetivo del resumen: {objetivo}\nUne estos resúmenes parciales en uno solo, "
                  f"sin repetir, máximo {max_palabras} palabras.\n\n{juntos}", modelo=modelo, sistema=SISTEMA_RESUMEN)
