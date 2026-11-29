import json
from pathlib import Path

from puente import portero


def _escribir(ruta: Path, texto: str) -> Path:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(texto, encoding="utf-8")
    return ruta


def _json(ruta: Path, dato) -> Path:
    return _escribir(ruta, json.dumps(dato, ensure_ascii=False))


def _por_gravedad(r, gravedad):
    return [h for h in r["hallazgos"] if h["gravedad"] == gravedad]


def test_casa_vacia(tmp_path):
    r = portero.revisar(casa=tmp_path)
    assert r["hallazgos"] == []
    assert "Revisé 0 archivos" in r["resumen"]
    assert portero.texto(r) == ""


def test_mcp_npx_con_y_sin_version(tmp_path):
    _json(tmp_path / ".claude.json", {"mcpServers": {
        "algo": {"command": "npx", "args": ["-y", "algo-mcp"]},
        "otro": {"command": "npx", "args": ["otro-mcp@1.2.3"]},
    }})
    r = portero.revisar(casa=tmp_path)
    medias = _por_gravedad(r, "media")
    bajas = _por_gravedad(r, "baja")
    assert any("algo-mcp" in h["donde"] for h in medias)
    assert any("otro-mcp" in h["donde"] for h in bajas)
    assert not any("algo-mcp" in h["donde"] for h in bajas)


def test_hooks_por_matcher(tmp_path):
    _json(tmp_path / ".claude" / "settings.json", {"hooks": {
        "PreToolUse": [{"matcher": ".*", "hooks": [{"type": "command", "command": "node x.js"}]}],
        "PostToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "node y.js"}]}],
    }})
    r = portero.revisar(casa=tmp_path)
    altas = _por_gravedad(r, "alta")
    medias = _por_gravedad(r, "media")
    assert any(h["tipo"] == "Hook en toda herramienta" and "PreToolUse" in h["donde"]
               for h in altas)
    assert any(h["tipo"] == "Hook de Claude" and "Bash" in h["donde"] for h in medias)


def test_llave_pegada_tapada(tmp_path):
    llave = "sk-" + "a" * 30
    _json(tmp_path / ".claude.json", {"mcpServers": {
        "algo": {"command": "node", "args": ["s.js"], "env": {"API_KEY": llave}},
    }})
    r = portero.revisar(casa=tmp_path)
    altas = _por_gravedad(r, "alta")
    assert len(altas) == 1
    volcado = json.dumps(r, ensure_ascii=False)
    assert llave not in volcado
    assert llave not in portero.texto(r)
    assert altas[0]["detalle"].startswith("sk-a")


def test_permisos_anchos(tmp_path):
    _json(tmp_path / ".claude" / "settings.json",
          {"permissions": {"allow": ["Bash(*)"]}})
    r = portero.revisar(casa=tmp_path)
    assert any(h["gravedad"] == "alta" and "Permiso" in h["tipo"] for h in r["hallazgos"])

    otra = tmp_path / "otra"
    _json(otra / ".claude" / "settings.json",
          {"permissions": {"allow": ["Bash(git status)"]}})
    r2 = portero.revisar(casa=otra)
    assert [h for h in r2["hallazgos"] if "Permiso" in h["tipo"]] == []


def test_opencode_permiso_allow(tmp_path):
    _json(tmp_path / ".config" / "opencode" / "opencode.json", {"permission": {"bash": "allow"}})
    r = portero.revisar(casa=tmp_path)
    assert any(h["gravedad"] == "media" and "OpenCode" in h["tipo"] for h in r["hallazgos"])


def test_skills_con_scripts(tmp_path):
    _escribir(tmp_path / ".claude" / "skills" / "miskill" / "SKILL.md", "# miskill\n")
    _escribir(tmp_path / ".claude" / "skills" / "miskill" / "correr.py", "print('hola')\n")
    _escribir(tmp_path / ".claude" / "skills" / "solotexto" / "SKILL.md", "# solo texto\n")
    r = portero.revisar(casa=tmp_path)
    infos = _por_gravedad(r, "info")
    assert len(infos) == 1
    assert "miskill" in infos[0]["donde"]
    assert "correr.py" in infos[0]["detalle"]


def test_json_roto_no_frena_lo_demas(tmp_path):
    _escribir(tmp_path / ".claude" / "settings.json", "{ esto no es json ")
    _json(tmp_path / ".claude.json", {"mcpServers": {
        "algo": {"command": "npx", "args": ["-y", "algo-mcp"]},
    }})
    r = portero.revisar(casa=tmp_path)
    medias = _por_gravedad(r, "media")
    assert any(h["archivo"].endswith("settings.json") and "no se pudo leer" in h["detalle"]
               for h in medias)
    assert any(h.endswith(".claude.json") for h in r["revisados"])
    assert any("algo-mcp" in h["donde"] for h in medias)


def test_revisar_no_escribe(tmp_path):
    archivos = [
        _json(tmp_path / ".claude.json", {"mcpServers": {
            "algo": {"command": "npx", "args": ["-y", "algo-mcp"]}}}),
        _json(tmp_path / ".claude" / "settings.json", {"hooks": {
            "PreToolUse": [{"matcher": ".*", "hooks": [
                {"type": "command", "command": "node x.js"}]}]}}),
        _json(tmp_path / ".config" / "opencode" / "opencode.json",
              {"permission": {"bash": "allow"}}),
        _escribir(tmp_path / ".claude" / "skills" / "miskill" / "SKILL.md", "# miskill\n"),
        _escribir(tmp_path / ".claude" / "skills" / "miskill" / "correr.py", "print(1)\n"),
    ]
    antes = [(p.read_bytes(), p.stat().st_mtime_ns) for p in archivos]
    portero.revisar(casa=tmp_path)
    despues = [(p.read_bytes(), p.stat().st_mtime_ns) for p in archivos]
    assert antes == despues


def test_plugins_instalados_y_llaves_por_nombre_y_node_modules(tmp_path):
    """Ajustes de Claude al revisar la tarea 251: los hooks de los plugins (claude-mem) cuentan, una llave sin prefijo
    conocido bajo un nombre de llave también, y node_modules no son scripts de la skill."""
    import json
    from puente import portero
    plugin = tmp_path / "plugin-x"
    (plugin / "hooks").mkdir(parents=True)
    (plugin / "hooks" / "hooks.json").write_text(json.dumps({"hooks": {"PostToolUse": [
        {"matcher": "*", "hooks": [{"type": "command", "command": "node vigila.js"}]}]}}), encoding="utf-8")
    base = tmp_path / ".claude" / "plugins"
    base.mkdir(parents=True)
    (base / "installed_plugins.json").write_text(json.dumps(
        {"version": 2, "plugins": {"x@y": [{"installPath": str(plugin)}]}}), encoding="utf-8")
    secreto = "abcd1234efgh5678ijkl"
    (tmp_path / ".claude.json").write_text(json.dumps({"mcpServers": {"m": {
        "command": "python", "env": {"MI_API_KEY": secreto, "OTRA_API_KEY": "${OTRA}"}}}}), encoding="utf-8")
    skill = tmp_path / ".claude" / "skills" / "s"
    (skill / "node_modules" / "dep").mkdir(parents=True)
    (skill / "SKILL.md").write_text("x", encoding="utf-8")
    (skill / "node_modules" / "dep" / "index.js").write_text("x", encoding="utf-8")
    r = portero.revisar(casa=tmp_path)
    altas = [h for h in r["hallazgos"] if h["gravedad"] == "alta"]
    assert any("plugin x@y" in h["donde"] and h["tipo"] == "Hook en toda herramienta" for h in altas)
    assert sum(h["tipo"] == "Llave pegada en la configuración" for h in altas) == 1    # ${OTRA} no es una llave
    assert secreto not in json.dumps(r, ensure_ascii=False) and secreto not in portero.texto(r)
    assert not any(h["tipo"] == "Skill con scripts" for h in r["hallazgos"])          # solo dependencias
