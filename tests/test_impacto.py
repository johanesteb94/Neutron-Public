"""Pruebas de puente/impacto.py: qué pasa si cambio X, sin modelo y sin red.

Cada prueba arma un repo pequeño en tmp_path y lo analiza; nada toca la máquina real.
"""

import textwrap

from puente import impacto


def _poner(ruta, texto):
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(textwrap.dedent(texto), encoding="utf-8")


def _armar_repo(base):
    repo = base / "repo"
    _poner(repo / "puente" / "__init__.py", "")
    _poner(repo / "puente" / "base.py", """
        def hacer():
            return 1

        SQL = "CREATE TABLE IF NOT EXISTS cosas (id INTEGER)"
    """)
    _poner(repo / "puente" / "usa.py", """
        from . import base

        def usa():
            return base.hacer()
    """)
    _poner(repo / "puente" / "rutas" / "__init__.py", "")
    _poner(repo / "puente" / "rutas" / "r.py", """
        from fastapi import APIRouter
        from .. import base

        router = APIRouter(prefix="/api/cosas")

        @router.get("")
        async def lista():
            return base.hacer()
    """)
    _poner(repo / "servidor_mcp.py", """
        from puente import base

        async def herramienta(fn):
            return fn

        @herramienta
        async def cosas():
            return base.hacer()
    """)
    _poner(repo / "tests" / "test_base.py", """
        from puente.base import hacer

        def test_hacer():
            assert hacer() == 1
    """)
    _poner(repo / ".venv" / "ignorado.py", """
        from puente import base

        def x():
            return base.hacer()
    """)
    _poner(repo / "decisiones" / "ADR-0001-x.md", """
        # ADR-0001: X

        - Estado: aceptada
        - Fecha: 2026-11-17
        - Archivos: puente/base.py
    """)
    return repo


def test_importan_y_venv_ignorado(tmp_path):
    repo = _armar_repo(tmp_path)
    r = impacto.analizar(str(repo), "puente/base.py:hacer", lecciones_por_proyecto={})
    archivos = {x["archivo"] for x in r["importan"]}
    assert {"puente/usa.py", "puente/rutas/r.py", "servidor_mcp.py", "tests/test_base.py"} <= archivos
    assert all(".venv" not in x for x in archivos)


def test_llaman(tmp_path):
    repo = _armar_repo(tmp_path)
    r = impacto.analizar(str(repo), "puente/base.py:hacer", lecciones_por_proyecto={})
    por_archivo = {}
    for x in r["llaman"]:
        por_archivo.setdefault(x["archivo"], []).append(x["codigo"])
    assert "puente/usa.py" in por_archivo
    assert any("base.hacer()" in c for c in por_archivo["puente/usa.py"])
    assert "servidor_mcp.py" in por_archivo


def test_pruebas_rutas_mcp_tablas(tmp_path):
    repo = _armar_repo(tmp_path)
    r = impacto.analizar(str(repo), "puente/base.py:hacer", lecciones_por_proyecto={})
    assert r["pruebas"] == ["tests/test_base.py"]
    assert any(x["metodo"] == "GET" and x["ruta"] == "/api/cosas" for x in r["rutas_panel"])
    assert any(x["nombre"] == "cosas" for x in r["herramientas_mcp"])
    assert r["tablas"] == ["cosas"]


def test_decisiones_y_lecciones(tmp_path):
    repo = _armar_repo(tmp_path)
    lecciones = {"p": [{"texto": "Al cambiar puente/base.py corre las pruebas"}]}
    r = impacto.analizar(str(repo), "puente/base.py", lecciones_por_proyecto=lecciones)
    assert any(d["numero"] == 1 for d in r["decisiones"])
    assert "Al cambiar puente/base.py corre las pruebas" in r["lecciones"]


def test_sintaxis_y_dinamico_en_sin_verificar(tmp_path):
    repo = _armar_repo(tmp_path)
    (repo / "puente" / "roto.py").write_text("def roto(:\n    pass\n", encoding="utf-8")
    _poner(repo / "puente" / "dinamico.py", """
        import importlib

        nombre = "puente.base"
        importlib.import_module(nombre)
    """)
    r = impacto.analizar(str(repo), "puente/base.py", lecciones_por_proyecto={})
    assert any("roto.py" in m for m in r["sin_verificar"])
    assert any("dinamico.py" in m for m in r["sin_verificar"])


def test_comparar(tmp_path):
    repo = _armar_repo(tmp_path)
    plan = impacto.analizar(str(repo), "puente/base.py:hacer", lecciones_por_proyecto={})
    c = impacto.comparar(plan, ["puente/base.py", "puente/otro.py"])
    assert c["fuera_del_plan"] == ["puente/otro.py"]
    assert c["pruebas_sin_tocar"] == ["tests/test_base.py"]


def test_texto(tmp_path):
    repo = _armar_repo(tmp_path)
    r = impacto.analizar(str(repo), "puente/base.py:hacer", lecciones_por_proyecto={})
    t = impacto.texto(r)
    assert "Riesgo:" in t
    assert "puente/usa.py" in t
