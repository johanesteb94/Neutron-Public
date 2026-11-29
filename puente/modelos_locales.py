"""Qué modelos locales sirven a Neutron, dónde corren y cuáles sobran.

Con la RAM y la VRAM del equipo y la lista de modelos que Ollama tiene instalados,
este módulo recomienda qué modelos de su catálogo pueden usarse, si caben en la GPU,
en mixto (GPU + RAM) o no caben, y qué modelos instalados sobran.

Los datos del catálogo (tamaño en GB y la columna «medido») salen de mediciones de
Neutron; no se consultan aquí. Solo hay funciones puras: no se llama a Ollama, ni a
nvidia-smi, ni a la red. Quien conecta los datos reales lo hace fuera de este módulo.
"""

CATALOGO = (
    {
        "rol": "lector",
        "modelo": "bonsai-2:4b",
        "gb": 1.6,
        "para": "clasificar, guía, directorio y extraer con cita",
        "medido": "22/24 al clasificar en 1.9 s; 3/3 al extraer con cita (2026-11-14)",
    },
    {
        "rol": "embeddings",
        "modelo": "embeddinggemma-2",
        "gb": 1.3,
        "para": "buscar por significado",
        "medido": "lo usa semantica.py",
    },
    {
        "rol": "revisor",
        "modelo": "gemma4:e4b",
        "gb": 6.6,
        "para": "lecciones y criterios de terminado",
        "medido": "~6 s por criterio",
    },
    {
        "rol": "codigo",
        "modelo": "qwen3.5:9b",
        "gb": 6.6,
        "para": "código pequeño con verificación",
        "medido": "sin medir",
    },
)


def _base(nombre: str) -> str:
    """El nombre del modelo sin la etiqueta «:latest», en minúsculas."""
    limpio = nombre.strip().lower()
    if limpio.endswith(":latest"):
        limpio = limpio[: -len(":latest")]
    return limpio


def donde_corre(gb: float, ram_gb: float, vram_gb: float) -> str:
    """«gpu» si cabe holgado en la VRAM, «mixto» si usa también la RAM, «no_cabe» si no."""
    if gb <= vram_gb * 0.9:
        return "gpu"
    if gb <= vram_gb * 0.9 + ram_gb * 0.5:
        return "mixto"
    return "no_cabe"


def recomendar(ram_gb: float, vram_gb: float, instalados: list[dict]) -> dict:
    """Cruza el catálogo con los modelos instalados y dice qué sirve, dónde y qué sobra.

    ``instalados`` es una lista de ``{"nombre": str, "gb": float}``.
    """
    bases = {_base(item["nombre"]): item for item in instalados}

    recomendados = []
    for fila in CATALOGO:
        recomendados.append(
            {
                "rol": fila["rol"],
                "modelo": fila["modelo"],
                "gb": fila["gb"],
                "para": fila["para"],
                "medido": fila["medido"],
                "donde": donde_corre(fila["gb"], ram_gb, vram_gb),
                "instalado": _base(fila["modelo"]) in bases,
            }
        )

    catalogo = {_base(fila["modelo"]) for fila in CATALOGO}
    sobran = [
        {"nombre": item["nombre"], "gb": item["gb"]}
        for item in instalados
        if _base(item["nombre"]) not in catalogo
    ]
    sobran.sort(key=lambda x: x["gb"], reverse=True)

    return {
        "recomendados": recomendados,
        "sobran": sobran,
        "liberar_gb": round(sum(item["gb"] for item in sobran), 1),
    }


def texto(r: dict) -> str:
    """Una línea por recomendado (✓ instalado, ↓ falta) y, si hay, lo que sobra."""
    lineas = []
    for fila in r["recomendados"]:
        marca = "✓" if fila["instalado"] else "↓"
        lineas.append(
            f"{marca} {fila['rol']}: {fila['modelo']} "
            f"({fila['gb']} GB, {fila['donde']}) — {fila['para']}"
        )
    if r.get("en_config"):
        lineas.append("Los usa la configuración: " + ", ".join(f"{i['nombre']} ({i['gb']} GB)" for i in r["en_config"]))
    if r.get("faltan_config"):
        lineas.append("La configuración los pide y no están: " + ", ".join(r["faltan_config"]))
    if r["sobran"]:
        detalle = ", ".join(f"{item['nombre']} ({item['gb']} GB)" for item in r["sobran"])
        lineas.append(f"Sobran (liberan {r['liberar_gb']} GB): {detalle}")
    return "\n".join(lineas)


def usados_por_config(conf: dict) -> list[str]:
    """Los modelos de Ollama que nombra la configuración (resumen, lector, lecciones, auditoría…): esos no sobran
    aunque no estén en el CATALOGO (2026-11-14: la auditoría usa abliterate; los resúmenes, qwen2.5-coder)."""
    o, aud = conf.get("ollama") or {}, conf.get("auditoria") or {}
    nombres = [o.get(k) for k in ("modelo_resumen", "modelo_vectores", "modelo_lector", "modelo_vision")]
    nombres += [(conf.get(s) or {}).get("modelo") for s in ("lecciones", "terminado", "investigar", "encargos")]
    nombres += list(aud.get("modelos") or []) + [aud.get("modelo_libre")]
    nombres += list((conf.get("consejo") or {}).get("modelos_locales") or [])
    # Ollama es de todo el equipo: los modelos de otros programas (p. ej. un asistente que usa gemma3) se declaran en
    # modelos_locales.conservar de equipo.yaml para que nunca se propongan para borrar.
    nombres += list((conf.get("modelos_locales") or {}).get("conservar") or [])
    vistos, salida = set(), []
    for n in nombres:
        if n and not str(n).startswith("colibri/") and _base(n) not in vistos:
            vistos.add(_base(n))
            salida.append(str(n))
    return salida


def con_config(r: dict, usados: list[str], instalados: list[dict]) -> dict:
    """Saca de «sobran» lo que la configuración usa y anota lo que la configuración pide y no está instalado."""
    usa = {_base(u) for u in usados}
    hay = {_base(i["nombre"]) for i in instalados}
    del_catalogo = {_base(f["modelo"]) for f in CATALOGO}
    r = dict(r)
    r["en_config"] = [s for s in r["sobran"] if _base(s["nombre"]) in usa]
    r["sobran"] = [s for s in r["sobran"] if _base(s["nombre"]) not in usa]
    r["liberar_gb"] = round(sum(s["gb"] for s in r["sobran"]), 1)
    r["faltan_config"] = [u for u in usados if _base(u) not in hay and _base(u) not in del_catalogo]
    return r


def de_este_equipo() -> dict:
    """recomendar() con los datos reales de este equipo: RAM (psutil), VRAM de la NVIDIA (nvidia-smi, vía
    colibri.tarjeta) y los modelos que tiene Ollama. Sin Ollama, la lista de instalados queda vacía y se dice."""
    import httpx
    import psutil

    from . import colibri
    from .config import CONFIG

    ram_gb = round(psutil.virtual_memory().total / 2**30, 1)
    t = colibri.tarjeta()
    vram_gb = round((t.get("vram_mb") or 0) / 1024, 1)
    aviso = ""
    try:
        r = httpx.get(f"{CONFIG['ollama']['url']}/api/tags", timeout=10)
        r.raise_for_status()
        instalados = [{"nombre": m["name"], "gb": round(m.get("size", 0) / 1e9, 1)} for m in r.json().get("models", [])]
    except Exception as e:  # noqa: BLE001 — sin Ollama se recomienda igual, sin saber qué hay
        instalados, aviso = [], f"Ollama no respondió ({type(e).__name__}): no se sabe qué modelos tiene"
    res = con_config(recomendar(ram_gb, vram_gb, instalados), usados_por_config(CONFIG), instalados)
    res.update(ram_gb=ram_gb, vram_gb=vram_gb, tarjeta=t.get("nombre", ""), aviso=aviso)
    return res
