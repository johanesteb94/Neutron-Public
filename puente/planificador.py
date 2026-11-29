"""El planificador de Neutron v2 sin Claude (DISENO_NEUTRON_V2.md, secciones 5.2 y 5.10).

Toma la idea de la persona y la carpeta de su proyecto (venida de una plantilla),
le pide a un modelo un plan con el esquema de puente/plan.py y lo verifica con el
verificador determinista. Si no pasa, se lo pide una vez más con los errores; si
vuelve a fallar, se detiene y lo dice.
"""

import json
from pathlib import Path

import httpx
import yaml

from . import plan
from .config import CONFIG

# Carpetas internas que nunca se listan como archivos del proyecto.
_EXCLUIDAS = {".git", ".venv", "salida", "__pycache__", ".pytest_cache"}
_MAX_ARCHIVOS = 200


def _modelo_por_defecto() -> str:
    """El modelo «proveedor/nombre» con el que se planifica si no se dice otro."""
    return (CONFIG.get("v2") or {}).get("modelo_plan") or "deepseek/deepseek-v4-pro"


def _partes(modelo: str) -> tuple[str, str]:
    """Separa «proveedor/nombre» en sus dos partes (el proveedor va en la URL)."""
    if "/" in modelo:
        proveedor, nombre = modelo.split("/", 1)
    else:
        proveedor, nombre = modelo, modelo
    return proveedor, nombre


def _archivos(carpeta: Path) -> list[str]:
    """Las rutas relativas (con «/») de los archivos del proyecto, sin las carpetas
    internas. Como máximo _MAX_ARCHIVOS, para no llenar el prompt."""
    rutas: list[str] = []
    for ruta in sorted(carpeta.rglob("*")):
        if not ruta.is_file():
            continue
        rel = ruta.relative_to(carpeta)
        if any(parte in _EXCLUIDAS for parte in rel.parts):
            continue
        rutas.append(rel.as_posix())
        if len(rutas) >= _MAX_ARCHIVOS:
            break
    return rutas


def contexto(carpeta) -> dict:
    """Lee neutron.yaml y checks.yaml de la carpeta del proyecto y devuelve lo que
    necesita el planificador: tipo, nombre, instrucciones, archivos, protegidos y
    criterios obligatorios. Sin neutron.yaml, ValueError en español."""
    carpeta = Path(carpeta).resolve()
    neutron = carpeta / "neutron.yaml"
    if not neutron.is_file():
        raise ValueError(
            "No se encontró neutron.yaml en la carpeta del proyecto: no parece una "
            "plantilla de Neutron."
        )
    datos = yaml.safe_load(neutron.read_text(encoding="utf-8")) or {}

    protegidos: list[str] = []
    obligatorios: list[str] = []
    checks = carpeta / "checks.yaml"
    if checks.is_file():
        leido = yaml.safe_load(checks.read_text(encoding="utf-8")) or {}
        protegidos = list(leido.get("protegidos") or [])
        obligatorios = [
            c.get("nombre")
            for c in (leido.get("checks") or [])
            if isinstance(c, dict) and c.get("critico")
        ]

    return {
        "tipo": datos.get("tipo", ""),
        "nombre": datos.get("nombre", ""),
        "instrucciones": datos.get("instrucciones", ""),
        "protegidos": protegidos,
        "obligatorios": obligatorios,
        "archivos": _archivos(carpeta),
    }


def prompt(idea, ctx, max_pasos: int = 5) -> str:
    """El prompt en español con el que un modelo pide el plan en JSON."""
    esquema = json.dumps(plan.esquema(), ensure_ascii=False, indent=2)
    archivos = "\n".join(f"- {a}" for a in ctx["archivos"]) or "(ninguno)"
    protegidos = "\n".join(f"- {p}" for p in ctx["protegidos"]) or "(ninguno)"
    obligatorios = "\n".join(f"- {o}" for o in ctx["obligatorios"]) or "(ninguno)"

    lineas = [
        "Eres el planificador de Neutron. Planificas cambios pequeños para una persona "
        "no técnica.",
        "",
        f"La persona quiere: {idea}",
        "",
        f"El proyecto es de tipo {ctx['tipo']} ({ctx['nombre']}). Sigue sus instrucciones:",
        "",
        ctx["instrucciones"],
        "",
        "Estos son los archivos que ya existen en el proyecto:",
        archivos,
        "",
        "Estos archivos están protegidos y no puedes tocarlos nunca:",
        protegidos,
        "",
        "Estos criterios son obligatorios y deben copiarse tal cual en los criterios de "
        "algún paso:",
        obligatorios,
        "",
        "Devuelve el plan en JSON con este esquema (draft 2020-12):",
        esquema,
        "",
        "Reglas:",
        f"- Entre 1 y {max_pasos} pasos, pequeños.",
        "- Un solo objetivo por paso: sin «y luego», «y después» ni «y también».",
        "- Las rutas de los archivos son relativas: deben existir en el proyecto o crearse "
        "dentro de su carpeta.",
        "- Nunca toques los archivos protegidos.",
        "- Los criterios obligatorios deben aparecer copiados tal cual en los criterios de "
        "algún paso.",
        "",
        "Responde solo con el JSON.",
    ]
    return "\n".join(lineas)


def _toca_protegido(ruta: str, protegido: str) -> bool:
    """True si la ruta cae dentro de un archivo o carpeta protegidos."""
    r = ruta.replace("\\", "/").strip("/")
    p = protegido.replace("\\", "/").strip("/")
    if not r or not p:
        return False
    return r == p or r.startswith(p + "/")


def _pasos_sobre_protegidos(plan_obj: dict, protegidos: list[str]) -> list[str]:
    """Errores por cada archivo de un paso que esté bajo un protegido."""
    errores: list[str] = []
    pasos = plan_obj.get("pasos")
    if not isinstance(pasos, list) or not protegidos:
        return errores
    for i, paso in enumerate(pasos, 1):
        if not isinstance(paso, dict):
            continue
        archivos = paso.get("archivos")
        if not isinstance(archivos, list):
            continue
        n = paso.get("id") if isinstance(paso.get("id"), int) else i
        for ruta in archivos:
            if not isinstance(ruta, str):
                continue
            for protegido in protegidos:
                if _toca_protegido(ruta, protegido):
                    errores.append(f"el paso {n} quiere tocar {ruta}, que está protegido.")
                    break
    return errores


def planificar(idea, carpeta, llamar=None, max_pasos: int = 5) -> dict:
    """Pide un plan a un modelo y lo valida. Reintenta una vez con los errores; si
    vuelve a fallar, se detiene y devuelve ok False."""
    modelo = _modelo_por_defecto()
    if len("".join(str(idea).split())) < 10:
        return {
            "ok": False,
            "plan": None,
            "errores": ["Cuéntale a Neutron un poco más de lo que quieres"],
            "intentos": 0,
            "modelo": modelo,
        }

    ctx = contexto(carpeta)
    base = prompt(idea, ctx, max_pasos)
    if llamar is None:
        llamar = llamar_modelo

    errores: list[str] = []
    texto_prompt = base
    for intento in (1, 2):
        respuesta = llamar(texto_prompt)
        try:
            plan_obj = plan.cargar(respuesta)
        except ValueError as e:
            errores = [str(e)]
        else:
            errores = plan.validar(
                plan_obj, str(carpeta), obligatorios=ctx["obligatorios"], max_pasos=max_pasos
            )
            errores += _pasos_sobre_protegidos(plan_obj, ctx["protegidos"])

        if not errores:
            return {"ok": True, "plan": plan_obj, "errores": [], "intentos": intento, "modelo": modelo}

        texto_prompt = (
            base
            + "\n\nTu plan anterior tenía estos problemas:\n"
            + "\n".join(f"- {e}" for e in errores)
            + "\nCorrígelos."
        )

    return {"ok": False, "plan": None, "errores": errores, "intentos": 2, "modelo": modelo}


def llamar_modelo(prompt: str, modelo=None) -> str:
    """Pide el plan al broker de Neutron (compatible con OpenAI, con la llave y el
    tope de gasto). Devuelve el texto del modelo. Si el broker no responde, un error
    en español pidiendo abrir Neutron."""
    from .laboratorio import preferido  # aquí: laboratorio es pesado y el planificador se importa solo
    modelo = preferido(modelo or _modelo_por_defecto())  # con el plan de OpenCode Go, go/… en vez de pagar
    proveedor, nombre = _partes(modelo)
    puerto = (CONFIG.get("broker") or {}).get("puerto", 8762)
    url = f"http://127.0.0.1:{puerto}/{proveedor}/v1/chat/completions"
    try:
        respuesta = httpx.post(
            url,
            headers={"Authorization": "Bearer neutron-broker"},
            json={
                "model": nombre,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
            },
            timeout=180,
        )
    except httpx.TransportError as e:
        raise RuntimeError(
            "No se pudo hablar con el broker de Neutron: abre Neutron (el panel) y "
            "vuelve a intentarlo."
        ) from e
    codigo = getattr(respuesta, "status_code", 200)
    if codigo == 429:
        # El broker responde 429 cuando se llegó al tope de gasto (2026-10-27: el primer uso real
        # del modo simple chocó con él y decía «abre Neutron», que no era).
        raise RuntimeError(f"{_detalle(respuesta) or 'Se llegó al tope de gasto de hoy.'} "
                           "Puedes subir el tope en Ajustes o seguir mañana.")
    if codigo >= 400:
        raise RuntimeError(f"El modelo no pudo hacer el plan ({codigo}): "
                           f"{_detalle(respuesta) or 'sin más detalle'}. Prueba otra vez en un rato.")
    return respuesta.json()["choices"][0]["message"]["content"]


def _detalle(respuesta) -> str:
    """El mensaje de error que trae la respuesta (el broker manda {"error": {"message": …}})."""
    try:
        error = respuesta.json().get("error")
    except ValueError:
        return respuesta.text[:200]
    return (error.get("message") if isinstance(error, dict) else str(error or ""))[:300]
