"""Las skills servidas por MCP: cualquier IA conectada las lee sin tenerlas instaladas (2026-12-03)."""

import anyio
import pytest

from puente import skills_tarea as st


def test_listado_trae_todas_con_descripcion():
    nombres = {s["nombre"]: s["descripcion"] for s in st.listado()}
    assert {"usar-neutron", "preparar-encargo", "desarrollo-seguro", "video", "diseno"} <= set(nombres)
    assert all(nombres.values())


def test_leer_el_skill_y_un_archivo_interno():
    assert "name: usar-neutron" in st.leer("usar-neutron")
    assert "# " in st.leer("estilos-visuales", "estilos/_plantilla.md")


def test_no_sale_de_la_carpeta_de_skills():
    with pytest.raises(ValueError, match="No hay una skill"):
        st.leer("../puente")
    with pytest.raises(ValueError, match="no está en la skill"):
        st.leer("video", "../usar-neutron/SKILL.md")
    with pytest.raises(ValueError, match="no está en la skill"):
        st.leer("video", "no-existe.md")


def test_la_herramienta_mcp_lista_y_lee(monkeypatch):
    import servidor_mcp
    monkeypatch.setattr(servidor_mcp, "dentro_de_tarea", lambda: False)
    lista = anyio.run(lambda: servidor_mcp.skill_leer())
    assert "usar-neutron" in lista and "empieza por usar-neutron" in lista
    assert "name: video" in anyio.run(lambda: servidor_mcp.skill_leer("video"))
    assert anyio.run(lambda: servidor_mcp.skill_leer("inventada")).startswith("RECHAZADO")
