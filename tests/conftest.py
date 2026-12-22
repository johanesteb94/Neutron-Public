import pytest

from puente import broker, encuentro, guia, instalar, opencode, semantica
from puente.config import CONFIG


@pytest.fixture(autouse=True)
def sin_tocar_la_configuracion_real(monkeypatch, tmp_path):
    """Ninguna prueba escribe en la configuración real de Claude Code ni de OpenCode. El 2026-10-28 una
    prueba que se hacía pasar por la app empaquetada registró en el ~/.claude.json de verdad un MCP que
    no existía (hubo que repararlo a mano)."""
    monkeypatch.setattr(instalar, "CLAUDE", tmp_path / "home" / ".claude")
    monkeypatch.setattr(instalar, "CONFIG_CLAUDE", tmp_path / "home" / ".claude.json")
    monkeypatch.setattr(instalar, "CONFIG_OPENCODE", tmp_path / "home" / ".config" / "opencode" / "opencode.json")
    monkeypatch.setattr(instalar, "CONFIG_CODEX", tmp_path / "home" / ".codex" / "config.toml")


@pytest.fixture(autouse=True)
def sin_las_llaves_reales(monkeypatch, tmp_path):
    """Las pruebas no leen el .env del equipo: con la llave de Go puesta, preferido() cambiaba deepseek/X por
    go/X y dos pruebas fallaban en main y pasaban en dev, que no tiene .env (2026-10-30)."""
    monkeypatch.setattr(broker, "RAIZ", tmp_path)


@pytest.fixture(autouse=True)
def opencode_2_presente(monkeypatch):
    """Las pruebas de la escalera no deben depender del equipo: en la oficina no está la app de
    OpenCode 2 y escalera() quitaba los modelos opencode/* (4 pruebas fallaban solo ahí, 2026-10-26).
    La prueba que mira justo eso lo cambia con su propio monkeypatch."""
    monkeypatch.setattr(opencode, "hay_v2", lambda: True)


@pytest.fixture(autouse=True)
def sin_ollama_real(monkeypatch, tmp_path):
    """Ninguna prueba usa el Ollama real ni la caché de vectores de datos/: con el paquete por significado
    encendido, las pruebas de pedidos vagos llamaban al Ollama del equipo (tarea 202). Las que lo prueban
    lo encienden ellas mismas con Ollama simulado."""
    monkeypatch.setitem(CONFIG["ollama"], "paquete_semantico", False)
    monkeypatch.setitem(CONFIG.setdefault("laboratorio", {}), "revisar_paginas", False)
    monkeypatch.setattr(semantica, "CACHE", tmp_path / "vectores")
    monkeypatch.setattr(guia, "CACHE", tmp_path / "guia")


@pytest.fixture(autouse=True)
def sin_las_herramientas_reales(monkeypatch, tmp_path):
    """El encuentro copia las herramientas (Colibri y su modelo: ~20 GB) entre el equipo y el disco: en una prueba
    sería copiarlas de verdad a una carpeta temporal (2026-11-07)."""
    monkeypatch.setattr(encuentro, "HERRAMIENTAS", tmp_path / "herramientas-del-equipo")
    # Y no escribe carpetas temporales en el safe.directory del git global de verdad.
    monkeypatch.setattr(encuentro, "_confiar", lambda bare: None)


@pytest.fixture(autouse=True)
def sin_osv_ni_criterios_reales(monkeypatch):
    """Tablero #94: integrar consulta OSV.dev y cada tarea que pasa revisa sus criterios con el Ollama real. En
    pruebas, ni red ni modelo: OSV falla como sin conexión y la revisión de criterios queda apagada (la prueba que
    la mira la enciende)."""
    from puente import dependencias_seguras

    class _SinRed:
        @staticmethod
        def post(*a, **k):
            raise ConnectionError("sin red en las pruebas")

    monkeypatch.setattr(dependencias_seguras, "httpx", _SinRed)
    monkeypatch.setitem(CONFIG.setdefault("terminado", {}), "activo", False)


@pytest.fixture(autouse=True)
def sin_agy_real(monkeypatch):
    """Antigravity CLI (puente/ejecutor_agy.py) consulta su cupo con el agy.exe del equipo: en las pruebas, «sin cupo
    conocido» (no entra en la escalera) salvo que la prueba lo encienda. Así ninguna prueba gasta la semana del dueño."""
    from puente import ejecutor_agy
    monkeypatch.setattr(ejecutor_agy, "cupo_restante", lambda forzar=False: None)


@pytest.fixture(autouse=True)
def bitacora_de_llamados_aparte(monkeypatch, tmp_path):
    """Tablero #113: cada llamado a una IA se anota en la base de tareas. En pruebas, en una base temporal: si no,
    las pruebas de vigilantes, lecciones o el investigador llenarían la bitácora real que mira la oficina."""
    from puente import llamados
    monkeypatch.setattr(llamados, "RUTA", tmp_path / "llamados.db")
    monkeypatch.setattr(llamados, "_origen", "neutron")


@pytest.fixture(autouse=True)
def sin_graphify_real(request, monkeypatch):
    """Graphify (puente/grafo.py) corre uvx y escribe en datos/grafos: en las pruebas no hay grafo salvo que la
    prueba lo inyecte (los encargos siguen igual sin él). test_grafo.py prueba el armar de verdad (con uvx falso)."""
    if request.node.path.name == "test_grafo.py":
        return
    from puente import grafo
    monkeypatch.setattr(grafo, "armar", lambda repo: None)


@pytest.fixture(autouse=True)
def skills_sin_ollama(request, monkeypatch):
    """Las tareas del laboratorio eligen skills con embeddings de Ollama: en las pruebas, sin red local (solo entran
    las que el encargo nombra), salvo en test_skills_tarea.py, que inyecta sus vectores."""
    if request.node.path.name == "test_skills_tarea.py":
        return
    from puente import skills_tarea

    def sin_ollama(textos, modelo):
        raise ConnectionError("sin Ollama en las pruebas")
    monkeypatch.setattr(skills_tarea, "_vectores_ollama", sin_ollama)


@pytest.fixture(autouse=True)
def kokoro_sin_instalar(request, monkeypatch):
    """Instalar la voz natural crea un entorno con uv y baja 350 MB: en las pruebas no, salvo en las suyas."""
    if request.node.name.startswith("test_kokoro"):
        return
    from puente import voz_local
    monkeypatch.setattr(voz_local, "instalar_kokoro", lambda *a, **k: {"ok": False, "error": "sin red en las pruebas"})


@pytest.fixture(autouse=True)
def sin_las_apis_agregadas_reales(monkeypatch, tmp_path):
    """Las pruebas no leen datos/apis.json del equipo: con AIHubMix agregada en el panel, entraba en la escalera y las
    pruebas de la escalera fallaban solo en este equipo (2026-11-24). Las que prueban las APIs agregadas ponen las suyas."""
    from puente import apis_extra
    monkeypatch.setattr(apis_extra, "ARCHIVO", tmp_path / "apis-prueba.json")
    monkeypatch.setattr(apis_extra, "CONFIG_OPENCODE", tmp_path / "opencode-prueba.json")


@pytest.fixture(autouse=True)
def voces_propias_aparte(monkeypatch, tmp_path):
    """Las voces que la persona clonó viven en datos/voz: ninguna prueba las ve ni las toca."""
    from puente import voz_referencia
    monkeypatch.setattr(voz_referencia, "CARPETA", tmp_path / "voces-propias")
