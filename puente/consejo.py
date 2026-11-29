"""Consejo de IAs por API: pide crítica a varios modelos en paralelo y registra en Asesores."""

import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import httpx

from .broker import sesion_opencode_go
from .config import BANDEJA, CONFIG, RAIZ
from .modelos import nvidia_chat, ollama_chat
from .privacidad import exigir_para_cliente, privacidad
from .registro import conectar, registrar_consulta


# Asesores que hablan el dialecto de OpenAI: prefijo del modelo → (endpoint, variable del .env, por defecto).
# La llave se lee aquí del .env (el Consejo corre dentro de Neutron); el broker existe para que OpenCode no las vea.
ASESORES_API = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
               "GEMINI_API_KEY", "gemini-3.8-flash"),
    "mistral": ("https://api.mistral.ai/v1/chat/completions",
                 "MISTRAL_API_KEY", "mistral-small-latest"),
    "go": ("https://opencode.ai/inference/go/openai/v1/chat/completions",
            "OPENCODE_GO_API_KEY", "kimi-k3.1-pro"),
}

SISTEMA_CONSEJO = (
    "Eres un asesor técnico senior. Das una crítica concreta, accionable y en español. "
    "Sin introducción ni cierre. Máximo {max_palabras} palabras.")


def _chat_compatible(proveedor: str, url: str, variable: str, modelo: str, prompt: str, sistema: str,
                     tiempo_max: float = 300) -> str:
    """Una respuesta de Gemini o Mistral, con su llave del .env. Falla con un aviso claro:
    el Consejo lo apunta en esa respuesta y sigue con las demás IAs."""
    llave = (os.environ.get(variable) or "").strip()
    if not llave:
        raise RuntimeError(f"falta {variable} en .env: ponla en el panel (Doctor → Tus llaves)")
    mensajes = ([{"role": "system", "content": sistema}] if sistema else []) + \
               [{"role": "user", "content": prompt}]
    cabeceras = {"Authorization": f"Bearer {llave}"}
    if proveedor == "go":
        cabeceras["User-Agent"] = "Neutron"
        cabeceras["x-opencode-session"] = sesion_opencode_go()
    cuerpo = {"model": modelo, "messages": mensajes, "temperature": 0.2, "max_tokens": 6000}
    r = httpx.post(url, timeout=tiempo_max, headers=cabeceras, json=cuerpo)
    if r.status_code == 400 and "temperature" in (r.text or ""):
        # Kimi por OpenCode Go solo acepta temperature=1: se repite una vez sin ese campo.
        r = httpx.post(url, timeout=tiempo_max, headers=cabeceras,
                       json={k: v for k, v in cuerpo.items() if k != "temperature"})
    try:
        r.raise_for_status()
    except httpx.HTTPStatusError as e:
        # El 429 del plan gratuito es el fallo más probable: se dice qué pasa, no «Client error».
        if e.response.status_code == 429:
            raise RuntimeError(f"{proveedor.capitalize()} está al límite de su plan gratuito (429): "
                               "espera un poco, o pide el consejo sin ese asesor") from e
        raise RuntimeError(f"{proveedor.capitalize()} respondió {e.response.status_code}: "
                           f"{(e.response.text or '').strip()[:200]}") from e
    texto = ((r.json().get("choices") or [{}])[0].get("message", {}).get("content") or "").strip()
    if not texto:
        raise RuntimeError(f"{modelo} devolvió una respuesta vacía")
    return texto


def _nube_chat(modelo: str, prompt: str, sistema: str) -> str:
    """Enruta por el prefijo: gemini/… y mistral/… van directos; el resto es NVIDIA."""
    proveedor, _, nombre = modelo.partition("/")
    if proveedor in ASESORES_API:
        url, variable, por_defecto = ASESORES_API[proveedor]
        return _chat_compatible(proveedor, url, variable, nombre or por_defecto, prompt, sistema)
    return nvidia_chat(prompt, modelo=modelo, sistema=sistema)


def _llamar_modelo(modelo: str, prompt: str, sistema: str, es_local: bool) -> dict:
    """Llama a un modelo y devuelve dict con modelo, texto, segundos, error."""
    inicio = time.perf_counter()
    try:
        if es_local:
            texto = ollama_chat(prompt, modelo=modelo, sistema=sistema)
        else:
            texto = _nube_chat(modelo, prompt, sistema)
        return {"modelo": modelo, "texto": texto, "segundos": round(time.perf_counter() - inicio, 2), "error": ""}
    except Exception as e:
        return {"modelo": modelo, "texto": "", "segundos": round(time.perf_counter() - inicio, 2), "error": str(e)}


def consultar(pregunta: str, proyecto: str, modelos: list[str] | None = None) -> dict:
    """
    Pide crítica a varios modelos en paralelo.
    
    Args:
        pregunta: La pregunta/crítica a hacer.
        proyecto: Nombre del proyecto (para privacidad).
        modelos: Lista opcional de modelos a usar. Si None, usa config.
    
    Returns:
        dict con 'proyecto', 'respuestas' (lista de dicts), 'archivo' (ruta relativa del .md).
    
    Raises:
        RuntimeError: si TODOS los modelos fallan.
        ErrorPrivacidad: si cliente nube y proyecto solo_local.
    """
    # Privacidad: primero exigir_para_cliente (lanza ErrorPrivacidad si cliente=nube y solo_local)
    nombre_proyecto = exigir_para_cliente(proyecto)
    
    # Determinar si es solo_local y qué modelos usar
    _, priv = privacidad(proyecto)
    es_solo_local = (priv == "solo_local")
    
    if es_solo_local:
        # Solo modelos locales de Ollama, ignorar 'modelos' pasado
        modelos_usar = CONFIG["consejo"]["modelos_locales"]
        es_local = True
    else:
        modelos_usar = modelos or CONFIG["consejo"]["modelos"]
        es_local = False
    
    if not modelos_usar:
        raise ValueError("No hay modelos para el consejo: revisa la sección 'consejo' de config/orquestador.yaml.")
    max_palabras = CONFIG["consejo"]["max_palabras"]
    sistema = SISTEMA_CONSEJO.format(max_palabras=max_palabras)

    # En paralelo, pero las respuestas en el orden de la configuración (revisión de Claude:
    # con as_completed el orden cambiaba de una vez a otra).
    with ThreadPoolExecutor(max_workers=len(modelos_usar)) as executor:
        futuros = [executor.submit(_llamar_modelo, m, pregunta, sistema, es_local) for m in modelos_usar]
        respuestas = [f.result() for f in futuros]
    
    # Verificar si todos fallaron
    if all(r["error"] for r in respuestas):
        errores = "; ".join(f"{r['modelo']}: {r['error']}" for r in respuestas)
        raise RuntimeError(f"Todos los modelos fallaron: {errores}")
    
    # Crear archivo .md en BANDEJA
    BANDEJA.mkdir(exist_ok=True)
    tema_corto = re.sub(r"[^a-z0-9]+", "-", pregunta[:80].lower()).strip("-")
    nombre_archivo = f"{date.today()}-{nombre_proyecto}-{tema_corto}.md"
    archivo = BANDEJA / nombre_archivo
    
    # Construir contenido del markdown
    lineas = [
        f"# {pregunta[:80]}",
        "",
        f"Proyecto: {nombre_proyecto} · Asesor: Consejo: {', '.join(m['modelo'] for m in respuestas)} · {date.today()}",
        "",
        "## Pregunta",
        "",
        pregunta,
        "",
    ]
    
    for r in respuestas:
        lineas.append(f"## Respuesta de {r['modelo']} ({r['segundos']} s)")
        lineas.append("")
        if r["error"]:
            lineas.append(f"**Error:** {r['error']}")
        else:
            lineas.append(r["texto"])
        lineas.append("")
    
    lineas.append("## Decisión de Claude")
    lineas.append("")
    lineas.append("pendiente de Claude")
    
    archivo.write_text("\n".join(lineas), encoding="utf-8")
    
    # Registrar en base de datos
    con = conectar()
    asesor_nombre = "Consejo: " + ", ".join(r["modelo"] for r in respuestas)
    registrar_consulta(
        con,
        proyecto=nombre_proyecto,
        asesor=asesor_nombre,
        tema=pregunta[:80],
        archivo=str(archivo.relative_to(RAIZ)),
        decision="pendiente de Claude"
    )
    
    return {
        "proyecto": nombre_proyecto,
        "respuestas": respuestas,
        "archivo": str(archivo.relative_to(RAIZ))
    }
