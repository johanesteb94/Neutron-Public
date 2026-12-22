"""#161: quién usa Neutron por MCP (Claude, Codex, la app de ChatGPT…) y cuánto se usa cada herramienta."""

import asyncio
import json

from puente import clientes, llamados


def test_reconocer_por_saludo_variable_o_claude():
    assert clientes.reconocer("ChatGPT Desktop 1.2", "codex") == "chatgpt"   # el saludo gana a la variable
    assert clientes.reconocer("codex-mcp-client 0.50", "codex") == "codex"
    assert clientes.reconocer("claude-code 2.1", "") == "claude"
    assert clientes.reconocer("gemini-cli-mcp-client", "") == "gemini"
    assert clientes.reconocer("", "opencode") == "opencode"
    assert clientes.reconocer("", "") == "claude"                 # el MCP de siempre, sin saludo
    assert clientes.reconocer("un-harness-raro 0.1", "") == "otro"
    assert clientes.reconocer("", "inventado") == "otro"
    assert clientes.etiqueta("chatgpt") == "🟩 ChatGPT" and "Otra IA" in clientes.etiqueta("otro")


def test_llamados_acepta_los_clientes_y_la_tarea_dice_quien_la_pidio():
    with llamados.como("chatgpt"):
        assert llamados.quien_llama() == "chatgpt"
    assert llamados.quien_de_tarea({"origen": "codex"}) == "codex"
    assert llamados.quien_de_tarea({"origen": "dueno"}) == "panel"
    assert llamados.quien_de_tarea({"origen": "cualquier-cosa"}) == "neutron"


def test_anotar_uso_y_resumen_por_herramienta():
    llamados.anotar_uso("buscar_codigo", "chatgpt", "ChatGPT 1.0", 0.4, "ok", "mi-proyecto")
    llamados.anotar_uso("buscar_codigo", "claude", "claude-code 2", 0.2, "rechazado")
    llamados.anotar_uso("version", "claude", "claude-code 2", 0.1, "ok")
    [buscar, version] = llamados.usos(7)
    assert (buscar["herramienta"], buscar["veces"], buscar["fallas"]) == ("buscar_codigo", 2, 1)
    assert set(buscar["quienes"].split(",")) == {"chatgpt", "claude"} and buscar["maximo_s"] == 0.4
    assert version["veces"] == 1
    vistos = {(c["quien"], c["cliente"]) for c in llamados.clientes_vistos(7)}
    assert ("chatgpt", "ChatGPT 1.0") in vistos
    assert "buscar_codigo: 2" in llamados.texto_usos(7)


def test_el_contexto_mcp_no_entra_en_los_esquemas_y_cada_llamada_se_anota():
    import servidor_mcp

    async def correr():
        herramientas = await servidor_mcp.servidor.list_tools()
        assert "ctx_neutron" not in json.dumps([h.input_schema for h in herramientas])
        return await servidor_mcp.servidor.call_tool("llamados_recientes", {"uso_dias": 1})
    asyncio.run(correr())
    assert any(u["herramienta"] == "llamados_recientes" for u in llamados.usos(1))


def test_muchas_busquedas_seguidas_traen_el_aviso_de_rumbo():
    """2026-12-04: Codex buscó 6 veces y nunca encoló. A la 4.ª búsqueda seguida la respuesta trae el empujón."""
    import servidor_mcp
    from puente import rumbo
    rumbo.reiniciar()

    async def correr():
        salidas = []
        for _ in range(4):
            r = await servidor_mcp.servidor.call_tool("skill_leer", {})
            salidas.append(json.dumps(r, ensure_ascii=False, default=str))
        return salidas
    salidas = asyncio.run(correr())
    assert not any("Rumbo" in s for s in salidas[:3])
    assert "4 búsquedas seguidas" in salidas[3]
    rumbo.reiniciar()


def test_una_ia_conectada_que_no_ha_llamado_nada_se_ve(monkeypatch):
    """2026-12-22: Codex tenía el MCP abierto y el panel no lo mostraba: solo se anotaban las herramientas usadas."""
    llamados.anotar_uso("version", "claude", "claude-code 2", 0.1, "ok")
    llamados.anotar_conexion("codex", "codex-mcp-client 0.173")
    codex, claude = llamados.quienes_usan(30)
    assert (codex["quien"], codex["conectadas"], codex["veces"]) == ("codex", 1, 0)
    assert (claude["quien"], claude["conectadas"], claude["veces"]) == ("claude", 0, 1)
    # El mismo pid con otra hora de creación es otro programa (Windows reutiliza los pid): no está conectada
    con = llamados._conectar()
    con.execute("UPDATE conexiones_mcp SET proceso = proceso - 100")
    con.commit()
    assert not llamados.conexiones(30)[0]["viva"]


def test_el_saludo_mcp_anota_la_conexion_una_sola_vez(monkeypatch):
    import threading
    from types import SimpleNamespace as N

    import servidor_mcp
    anotadas, hecho = [], threading.Event()
    monkeypatch.setattr(servidor_mcp, "_conexion_anotada", False)
    monkeypatch.setattr(llamados, "anotar_conexion", lambda q, c: (anotadas.append((q, c)), hecho.set()))
    ctx = N(session=N(client_params=N(client_info=N(name="codex-mcp-client", version="1"))))

    async def seguir(_):
        return "respuesta"

    async def correr():
        return [await servidor_mcp._anotar_conexion(ctx, seguir) for _ in range(3)]
    assert asyncio.run(correr()) == ["respuesta"] * 3
    assert hecho.wait(5) and anotadas == [("codex", "codex-mcp-client 1")]
    assert servidor_mcp._anotar_conexion in servidor_mcp.servidor.middleware
