"""El perfil corto del MCP y la CLI (2026-12-03): Codex, ChatGPT y OpenCode ven solo el circuito; la terminal llama
a las mismas funciones."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from puente import cli, perfil

RAIZ = Path(__file__).resolve().parent.parent


def _herramientas_con(perfil_env: str) -> list[str]:
    codigo = ("import anyio, json, servidor_mcp as s; "
              "print(json.dumps([t.name for t in anyio.run(s.servidor.list_tools)]))")
    env = {**os.environ, "NEUTRON_PERFIL": perfil_env}
    env.pop("NEUTRON_EJECUTOR", None)
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_el_perfil_corto_expone_solo_el_circuito_y_todas_existen():
    corto = _herramientas_con("corto")
    assert sorted(corto) == sorted(perfil.CORTO)
    completo = _herramientas_con("completo")
    assert set(perfil.CORTO) < set(completo) and len(completo) > 3 * len(corto)


def test_perfil_por_omision_es_completo(monkeypatch):
    monkeypatch.delenv("NEUTRON_PERFIL", raising=False)
    assert perfil.actual() == "completo" and perfil.incluye("portero")
    monkeypatch.setenv("NEUTRON_PERFIL", "inventado")
    assert perfil.actual() == "completo"
    assert not perfil.incluye("portero", "corto") and perfil.incluye("encolar_tarea", "corto")


def test_cli_convierte_segun_la_firma(tmp_path):
    async def ejemplo(proyecto: str, versiones: int = 30, explicar: bool = False) -> str:
        return ""
    encargo = tmp_path / "encargo.md"
    encargo.write_text("OBJETIVO: algo\\con barras", encoding="utf-8")
    assert cli.argumentos(ejemplo, ["demo", "versiones=5", "explicar=sí"]) == {
        "proyecto": "demo", "versiones": 5, "explicar": True}
    assert cli.argumentos(ejemplo, [f"proyecto=@{encargo}"])["proyecto"] == "OBJETIVO: algo\\con barras"
    with pytest.raises(cli.ErrorCli, match="Falta proyecto"):
        cli.argumentos(ejemplo, ["versiones=2"])
    with pytest.raises(cli.ErrorCli, match="no es un número"):
        cli.argumentos(ejemplo, ["demo", "versiones=muchas"])
    with pytest.raises(cli.ErrorCli, match="Sobra"):
        cli.argumentos(ejemplo, ["a", "1", "no", "otra"])


def test_cli_de_punta_a_punta_y_quien_llama():
    env = {**os.environ}
    env.pop("NEUTRON_EJECUTOR", None)
    env.pop("NEUTRON_CLIENTE", None)
    correr = [sys.executable, str(RAIZ / "scripts" / "mcp_neutron.py")]
    r = subprocess.run(correr + ["herramientas"], env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 0 and "encolar_tarea" in r.stdout and "portero" not in r.stdout
    r = subprocess.run(correr + ["ayuda", "linea_tiempo"], env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert r.returncode == 0 and "versiones (int" in r.stdout
    r = subprocess.run(correr + ["encolar_tarea", "solo-una-ruta"], env=env, capture_output=True, text=True,
                       encoding="utf-8", timeout=120)
    assert r.returncode == 2 and "Falta especificacion" in r.stderr
    r = subprocess.run(correr + ["inventada"], env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert r.returncode == 2 and "No hay una herramienta" in r.stderr
